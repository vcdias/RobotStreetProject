"""Preços "como negociados" para o motor, lidos do cache, e a sincronização que a rotina diária faz antes.

- B3: barras do COTAHIST oficial (já vêm sem ajuste).
- EUA: barras do Yahoo, que vêm ajustadas por desdobramento (não por provento). O motor precisa do preço
  como negociado no dia, então desfazemos os desdobramentos posteriores à data da barra.
- Proventos e desdobramentos dos dois mercados vêm dos eventos do Yahoo (também ajustados por desdobramentos
  posteriores, desfeitos do mesmo jeito).
"""
from __future__ import annotations

from datetime import date, timedelta

from . import b3_official, calendars, cdi, yahoo
from .engine import Bar
from .store import connect

US_HISTORY_START = date(2020, 1, 1)
MIN_B3_ROWS = 50   # um pregão do COTAHIST tem milhares de linhas; menos que isso = arquivo ainda não saiu


class CacheFeed:
    def __init__(self):
        self._splits: dict[str, list[tuple[str, float]]] = {}

    def _later_splits(self, symbol: str, d: date) -> float:
        if symbol not in self._splits:
            with connect() as con:
                self._splits[symbol] = [(r["date"], r["value"]) for r in con.execute(
                    "SELECT date, value FROM events WHERE source='yahoo' AND symbol=? AND kind='split'", (symbol,))]
        k = 1.0
        for sd, r in self._splits[symbol]:
            if sd > d.isoformat():
                k *= r
        return k

    def bar(self, market: str, symbol: str, d: date) -> Bar | None:
        src = "b3" if market == "BR" else "yahoo"
        with connect() as con:
            r = con.execute("SELECT open, high, low, close FROM bars WHERE source=? AND symbol=? AND date=?",
                            (src, symbol, d.isoformat())).fetchone()
        if r is None or any(r[k] is None for k in ("open", "high", "low", "close")):
            return None
        k = self._later_splits(symbol, d) if market == "US" else 1.0
        return Bar(r["open"] * k, r["high"] * k, r["low"] * k, r["close"] * k)

    def dividend(self, market: str, symbol: str, d: date) -> float:
        with connect() as con:
            r = con.execute("SELECT value FROM events WHERE source='yahoo' AND symbol=? AND date=? AND kind='dividend'",
                            (symbol, d.isoformat())).fetchone()
        return r["value"] * self._later_splits(symbol, d) if r else 0.0

    def dividends_between(self, market: str, symbol: str, start: date, end: date) -> list[tuple[str, float]]:
        with connect() as con:
            rows = con.execute("SELECT date, value FROM events WHERE source='yahoo' AND symbol=? AND kind='dividend' "
                               "AND date>=? AND date<? ORDER BY date", (symbol, start.isoformat(), end.isoformat())).fetchall()
        return [(r["date"], r["value"] * self._later_splits(symbol, date.fromisoformat(r["date"]))) for r in rows]

    def split(self, market: str, symbol: str, d: date) -> float | None:
        with connect() as con:
            r = con.execute("SELECT value FROM events WHERE source='yahoo' AND symbol=? AND date=? AND kind='split'",
                            (symbol, d.isoformat())).fetchone()
        return r["value"] if r else None

    def cdi_rates(self, start: date, end: date) -> list[tuple[str, float]]:
        """Taxas com start ≤ data < end: inclui dias úteis bancários em que a B3 fecha (24/12, 31/12)."""
        with connect() as con:
            rows = con.execute("SELECT date, rate_pct_day FROM cdi WHERE date>=? AND date<? ORDER BY date",
                               (start.isoformat(), end.isoformat())).fetchall()
        return [(r["date"], r["rate_pct_day"]) for r in rows]

    def has_session_data(self, market: str, d: date) -> bool:
        with connect() as con:
            if market == "BR":
                n = con.execute("SELECT COUNT(*) FROM bars WHERE source='b3' AND date=?", (d.isoformat(),)).fetchone()[0]
                return n >= MIN_B3_ROWS
            return con.execute("SELECT 1 FROM bars WHERE source='yahoo' AND symbol='SPY' AND date=?",
                               (d.isoformat(),)).fetchone() is not None


def sync_events_many(symbols: set[str], market: str, start: date, end: date, workers: int = 6) -> dict[str, str]:
    """Só proventos e desdobramentos do Yahoo (busca em paralelo, grava em série). Devolve os erros."""
    from concurrent.futures import ThreadPoolExecutor

    def job(s):
        try:
            return s, yahoo.fetch(s, market, start, end)["events"]
        except Exception as e:
            return s, e

    errors = {}
    with ThreadPoolExecutor(workers) as ex:
        for s, res in ex.map(job, sorted(symbols)):
            if isinstance(res, Exception):
                errors[s] = str(res)[:120]
            else:
                yahoo.save_events(res)
    return errors


def sync_for(market: str, start: date, upto: date, symbols: set[str]) -> dict:
    """Baixa o que o motor vai ler entre `start` e `upto`: pregões da B3, barras/eventos do Yahoo e CDI.

    `symbols`: ativos com posição aberta, ordem pendente ou posição fechada há menos de LATE_DIV_DAYS
    (proventos atrasados). Eventos sempre com janela de LATE_DIV_DAYS.
    """
    from .engine import LATE_DIV_DAYS
    log = {"b3_days": [], "yahoo": [], "cdi": None, "errors": []}
    ev_window = min(start, upto - timedelta(days=LATE_DIV_DAYS)) - timedelta(days=5)
    if market == "BR":
        with connect() as con:
            have = {r[0] for r in con.execute("SELECT date FROM bars WHERE source='b3' AND date>=? AND date<=? "
                                              "GROUP BY date HAVING COUNT(*)>=?",
                                              (start.isoformat(), upto.isoformat(), MIN_B3_ROWS))}
        for d in calendars.sessions("BR", start, upto):
            if d.isoformat() not in have:
                try:
                    log["b3_days"].append(b3_official.sync("D", d)["last_date"])
                except Exception as e:  # arquivo do dia ainda não publicado, por exemplo
                    log["errors"].append(f"COTAHIST {d}: {e}")
        try:
            log["cdi"] = cdi.sync(start - timedelta(days=10), upto)["last_date"]
        except Exception as e:
            log["errors"].append(f"CDI: {e}")
        # BR: do Yahoo só interessam os eventos (proventos/desdobramentos); preço vem do COTAHIST
        errs = sync_events_many(set(symbols), "BR", ev_window, upto + timedelta(days=1))
    else:
        # Incremental com folga de LATE_DIV_DAYS (proventos atrasados); rebaixa o histórico inteiro quando aparece
        # desdobramento novo, para o cache usado pelo base_rates e pelo universo não misturar escalas.
        from .universe import _sync_yahoo_many
        errs = _sync_yahoo_many(sorted(set(symbols) | {"SPY"}), US_HISTORY_START, upto + timedelta(days=1),
                                lookback_days=LATE_DIV_DAYS)
    syms = sorted(set(symbols) | ({"SPY"} if market == "US" else set()))
    log["yahoo"] = [s for s in syms if s not in errs]
    log["errors"] += [f"Yahoo {s}: {e}" for s, e in errs.items()]
    return log
