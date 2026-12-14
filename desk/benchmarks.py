"""Benchmarks e Random Book Monte Carlo (Rulebook v1.2, Seções 3.1, 9 e 12).

Tudo aqui é derivado do ledger e do cache: nada é gravado no ledger, e o relatório pode ser refeito
a qualquer momento com o mesmo resultado (sementes fixas). Red team da Carren aplicado
(`brainstorm/02i_gemini_redteam_benchmarks.md`).

- Benchmarks passivos por cota: CDI e BOVA11 nos books BR; SGOV e SPY nos books US. A cota começa em 1,00
  na abertura do pregão de início do book (como a do desk) e segue o retorno total (preço + proventos).
  O patrimônio com os mesmos aportes compra cotas como o desk: CDI pela cota após o pernoite; ETFs na abertura.
- Random Book: o próprio motor (`engine._Session`) roda books sorteados com as mesmas regras, custos,
  limites, aportes, CDI e proventos do desk. Só a escolha dos ativos é aleatória, sorteada do universo
  elegível da semana, com stop e alvo nas distâncias medianas do desk (em ATR).
  Variantes:
    * pareado_datas: mesmas datas e mesmo número de ENTRADAS executadas que o desk, ativos de todo o universo;
    * pareado_tier: idem, cada sorteio do mesmo tier de liquidez da entrada do desk;
    * sempre_ativo: toda semana preenche as vagas livres (mede o custo do FAZER NADA).
  Um sorteio que pularia na abertura (gap fora da banda, veto por custo, sem barra) é trocado por outro, para
  o Random Book ter a mesma atividade do desk: compara seleção, não exposição.
  Diferenças conscientes: sem p (o recheck de EV sempre passa), sem blackout de resultado (não há calendário
  de resultados ainda), sem kill switch (no desk ele é uma pausa para revisão humana) e sem a trava de
  desdobramento suspeito (não há humano para o unfreeze; os desdobramentos vêm do cache).
- Consenso × separados (Seção 3.1): cota de CONS-XX contra a cota combinada de WB-XX + CM-XX.
"""
from __future__ import annotations

import csv
import json
import random
import statistics
from bisect import bisect_left
from collections import defaultdict
from datetime import date, timedelta

import numpy as np

from . import calendars
from .base_rates import TIER_CUT, atr, cost_per_side
from .books import Book, State, apply, book_open_events
from .config import REPO_ROOT
from .engine import COST_VETO, LATE_DIV_DAYS, Bar, _Session, load
from .ledger import Ledger
from .store import connect
from .universe import UNIVERSE_DIR

REPORT_DIR = REPO_ROOT / "reports"
PASSIVE = {"BR": (("CDI", None), ("BOVA11", "BOVA11")), "US": (("SGOV", "SGOV"), ("SPY", "SPY"))}
DEFAULT_M, DEFAULT_RR = 2.0, 2.0
MIN_ENTRIES_FOR_MEDIANS = 5
ATR_N = 14
MAX_REDRAWS = 50


# ============================================================================ feed em memória

class MemoryFeed:
    """Mesma interface do `feed.CacheFeed`, com tudo carregado de uma vez (o Monte Carlo lê milhões de barras)."""

    def __init__(self, market: str, symbols: set[str], start: date, end: date):
        self.market, self.symbols = market, set(symbols)
        src = "b3" if market == "BR" else "yahoo"
        self.bars: dict[str, dict[str, Bar]] = defaultdict(dict)
        self.div: dict[tuple[str, str], float] = {}
        self.spl: dict[tuple[str, str], float] = {}
        self.splits: dict[str, list[tuple[str, float]]] = defaultdict(list)
        self.cdi: list[tuple[str, float]] = []
        with connect() as con:
            rows = con.execute("SELECT symbol, date, kind, value FROM events WHERE source='yahoo'").fetchall()
            for r in rows:
                if r["symbol"] in symbols and r["kind"] == "split":
                    self.splits[r["symbol"]].append((r["date"], r["value"]))
                    self.spl[(r["symbol"], r["date"])] = r["value"]
            for r in rows:
                if r["symbol"] in symbols and r["kind"] == "dividend":
                    self.div[(r["symbol"], r["date"])] = r["value"] * self._later(self.splits[r["symbol"]], r["date"])
            for r in con.execute("SELECT symbol, date, open, high, low, close FROM bars WHERE source=? AND date>=? AND date<=?",
                                 (src, start.isoformat(), end.isoformat())):
                if r["symbol"] not in symbols or None in (r["open"], r["high"], r["low"], r["close"]):
                    continue
                k = self._later(self.splits[r["symbol"]], r["date"]) if market == "US" else 1.0
                self.bars[r["symbol"]][r["date"]] = Bar(r["open"] * k, r["high"] * k, r["low"] * k, r["close"] * k)
            if market == "BR":
                self.cdi = [(r["date"], r["rate_pct_day"]) for r in con.execute(
                    "SELECT date, rate_pct_day FROM cdi WHERE date>=? AND date<=? ORDER BY date",
                    ((start - timedelta(days=10)).isoformat(), end.isoformat()))]
        self._cdi_dates = [d for d, _ in self.cdi]
        self._dates = {s: sorted(b) for s, b in self.bars.items()}
        self._divs: dict[str, list[tuple[str, float]]] = defaultdict(list)
        for (sym, dx), v in sorted(self.div.items()):
            self._divs[sym].append((dx, v))

    @staticmethod
    def _later(splits: list[tuple[str, float]], d: str, upto: str | None = None) -> float:
        k = 1.0
        for sd, r in splits:
            if sd > d and (upto is None or sd < upto):
                k *= r
        return k

    def bar(self, market, symbol, d):
        return self.bars.get(symbol, {}).get(d.isoformat())

    def dividend(self, market, symbol, d):
        return self.div.get((symbol, d.isoformat()), 0.0)

    def dividends_between(self, market, symbol, start, end):
        lst = self._divs.get(symbol, [])
        keys = [x for x, _ in lst]
        return lst[bisect_left(keys, start.isoformat()):bisect_left(keys, end.isoformat())]

    def split(self, market, symbol, d):
        return self.spl.get((symbol, d.isoformat()))

    def cdi_rates(self, start, end):
        i = bisect_left(self._cdi_dates, start.isoformat())
        j = bisect_left(self._cdi_dates, end.isoformat())
        return self.cdi[i:j]

    def has_session_data(self, market, d):
        return True

    def prior(self, symbol: str, d: date, n: int) -> list[Bar]:
        """As n barras anteriores a d, todas na escala de preço da véspera de d (desdobramentos no meio desfeitos)."""
        ds = self._dates.get(symbol, [])
        j = bisect_left(ds, d.isoformat())
        out = []
        for x in ds[max(0, j - n):j]:
            b = self.bars[symbol][x]
            k = self._later(self.splits.get(symbol, []), x, d.isoformat())
            out.append(Bar(b.o / k, b.h / k, b.l / k, b.c / k) if k != 1.0 else b)
        return out


def sync_data(market: str, start: date, upto: date, symbols: set[str]) -> dict:
    """Atualiza o cache para o Random Book e os benchmarks: proventos/desdobramentos do universo inteiro (não só
    dos ativos do desk), barras dos EUA até `upto` e os ETFs de benchmark."""
    from .feed import sync_events_many
    from .universe import _sync_yahoo_many
    syms = set(symbols) | {s for _, s in PASSIVE[market] if s}
    if market == "BR":
        errs = sync_events_many(syms, "BR", start - timedelta(days=LATE_DIV_DAYS), upto + timedelta(days=1))
    else:
        errs = _sync_yahoo_many(sorted(syms), start - timedelta(days=60), upto + timedelta(days=1),
                                lookback_days=LATE_DIV_DAYS)
    return {"market": market, "symbols": len(syms), "errors": len(errs), "error_sample": dict(list(errs.items())[:5])}


# ============================================================================ benchmarks passivos

def tr_index(feed, market: str, symbol: str, sessions: list[date]) -> tuple[list[float | None], list[float | None]]:
    """Cota de retorno total (1 unidade comprada na abertura do primeiro pregão, proventos reinvestidos).

    Devolve (cota no fechamento, cota na abertura) de cada pregão; a da abertura é a que os aportes compram.
    """
    close, opn, idx, prev_c = [], [], None, None
    for d in sessions:
        b = feed.bar(market, symbol, d)
        if idx is None:
            if b is not None:
                idx, prev_c = b.c / b.o, b.c
                opn.append(1.0)
            else:
                opn.append(None)
            close.append(idx)
            continue
        if b is not None:
            r = feed.split(market, symbol, d) or 1.0
            dv = feed.dividend(market, symbol, d)
            opn.append(idx * r * (b.o + dv) / prev_c)
            idx *= r * (b.c + dv) / prev_c
            prev_c = b.c
        else:
            opn.append(idx)
        close.append(idx)
    return close, opn


def cdi_index(feed, sessions: list[date]) -> list[float]:
    """Caixa a 100% do CDI com a mesma convenção do motor: cada pregão credita as taxas desde o anterior."""
    out, idx = [1.0], 1.0
    for prev, d in zip(sessions, sessions[1:]):
        for _, r in feed.cdi_rates(prev, d):
            idx *= 1 + r / 100
        out.append(idx)
    return out


def money_path(close: list[float | None], buy: list[float | None], sessions: list[date], book: Book) -> float | None:
    """Patrimônio final com os mesmos aportes do book, nas mesmas datas. `buy` = cota pela qual o aporte compra
    (CDI: após o pernoite, como no motor; ETFs: na abertura do pregão)."""
    if not close or close[0] is None:
        return None
    units = book.capital
    start = date.fromisoformat(book.start)
    for i, d in enumerate(sessions):
        if i and d > start and d == calendars.first_session_of_month(book.market, d.year, d.month) and buy[i]:
            units += book.monthly / buy[i]
    return units * close[-1]


# ============================================================================ séries do desk

def desk_series(events: list[dict], book: str, upto: str | None = None) -> dict:
    ok = lambda e: e.get("book") == book and (upto is None or e["date"] <= upto)  # noqa: E731
    marks = [e for e in events if e["type"] == "mark" and ok(e)]
    contrib = {e["date"]: e["amount"] for e in events if e["type"] == "contribution" and ok(e)}
    cdi = defaultdict(float)
    for e in events:
        if e["type"] == "cdi" and ok(e):
            cdi[e["date"]] += e["amount"]
    return {"dates": [e["date"] for e in marks], "nav_unit": [e["nav_unit"] for e in marks],
            "nav": [e["nav"] for e in marks], "cash": [e["cash"] for e in marks], "contrib": contrib, "cdi": dict(cdi),
            "entries": sum(1 for e in events if e["type"] == "entry" and ok(e))}


def invested_fraction(cash: list[float], nav: list[float]) -> float | None:
    fr = [1 - c / n for c, n in zip(cash, nav) if n > 0]
    return float(np.mean(fr)) if fr else None


def combined_unit(a: dict, b: dict) -> list[float]:
    """Cota de um fundo que soma dois books, com a mecânica do motor: o aporte entra na abertura, depois do CDI do
    pernoite, e compra cotas por (patrimônio anterior + CDI) / cotas. Retorno do dia =
    ((prev + cdi) / prev) × (nav / (prev + cdi + aporte))."""
    sb = set(b["dates"])
    common = [d for d in a["dates"] if d in sb]
    ia, ib = {d: i for i, d in enumerate(a["dates"])}, {d: i for i, d in enumerate(b["dates"])}
    out = []
    for k, d in enumerate(common):
        nav = a["nav"][ia[d]] + b["nav"][ib[d]]
        if k == 0:
            first = (a["nav"][ia[d]] / a["nav_unit"][ia[d]]) + (b["nav"][ib[d]] / b["nav_unit"][ib[d]])
            out.append(nav / first)     # cotas iniciais 1,00: patrimônio inicial = soma das cotas emitidas
            continue
        p = common[k - 1]
        prev = a["nav"][ia[p]] + b["nav"][ib[p]]
        cdi = a["cdi"].get(d, 0.0) + b["cdi"].get(d, 0.0)
        flow = a["contrib"].get(d, 0.0) + b["contrib"].get(d, 0.0)
        out.append(out[-1] * ((prev + cdi) / prev) * (nav / (prev + cdi + flow)))
    return out


def max_drawdown(series: list[float]) -> float:
    peak, mdd = -1e18, 0.0
    for x in series:
        peak = max(peak, x)
        mdd = min(mdd, x / peak - 1)
    return mdd


def midrank_percentile(sims: np.ndarray, x: float) -> float:
    """% das trajetórias abaixo do desk, com empates contados pela metade (não joga o empate contra o desk)."""
    return float(((sims < x).mean() + 0.5 * (sims == x).mean()) * 100)


# ============================================================================ Random Book

def universe_for(market: str, d: date, allow_future: bool = False) -> tuple[list[dict], str, bool]:
    """Universo elegível mais recente com data < d. `allow_future` só para ensaio (marca lookahead)."""
    dated = sorted((f.stem.split("_")[1], f) for f in UNIVERSE_DIR.glob(f"{market}_*.csv"))
    past = [x for x in dated if x[0] < d.isoformat()]
    lookahead = False
    if past:
        asof, f = past[-1]
    elif allow_future and dated:
        asof, f = dated[0]
        lookahead = True
    else:
        raise LookupError(f"nenhum universo {market} anterior a {d}: rode `desk.py universe` todo domingo")
    with open(f, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    return rows, asof, lookahead


def desk_medians(entries: list[dict], orders: dict[str, dict]) -> dict:
    """Medianas de m (ATR do stop) e R:R das ENTRADAS do desk; o R:R é o da abertura real (não depende da banda)."""
    if len(entries) < MIN_ENTRIES_FOR_MEDIANS:
        return {"m": DEFAULT_M, "rr": DEFAULT_RR,
                "source": f"padrão (desk com {len(entries)} entradas < {MIN_ENTRIES_FOR_MEDIANS})"}
    ms = [orders[e["order_id"]]["m"] for e in entries if e["order_id"] in orders]
    rrs = [e["rr"] for e in entries]
    return {"m": statistics.median(ms), "rr": statistics.median(rrs), "source": f"mediana de {len(entries)} entradas do desk"}


def _random_order(feed: MemoryFeed, row: dict, d: date, m: float, rr: float, seq: int, book: str,
                  market: str) -> dict | None:
    """Ordem escrita como no domingo, a partir do fechamento anterior. None se o sorteio pularia na abertura
    (sem histórico, sem barra, gap fora da banda ou veto por custo): aí o plano sorteia outro ativo."""
    hist = feed.prior(row["symbol"], d, ATR_N + 1)
    if len(hist) < ATR_N + 1:
        return None
    h = np.array([b.h for b in hist]); lo = np.array([b.l for b in hist]); c = np.array([b.c for b in hist])
    a = float(atr(h, lo, c, ATR_N)[-1])
    if not a > 0:
        return None
    C = hist[-1].c
    stop, target, band = C - m * a, C + rr * m * a, [C - 0.5 * a, C + 0.5 * a]
    adtv = float(row["adtv20"])
    bar = feed.bar(market, row["symbol"], d)
    k = feed.split(market, row["symbol"], d) or 1.0
    if stop <= 0 or bar is None:
        return None
    op = bar.o * k     # na escala da ordem (o motor ajusta a ordem por desdobramento no próprio dia)
    if not (band[0] <= op <= band[1]) or 2 * cost_per_side(market, adtv) * op / (op - stop) > COST_VETO:
        return None
    sector = "Imobiliário" if row["class"] == "FII" else (None if row["class"] == "ETF" else row.get("sector") or None)
    return {"type": "order", "book": book, "date": d.isoformat(), "seq": seq, "order_id": f"R{seq}-{row['symbol']}",
            "ticket_id": None, "symbol": row["symbol"], "cls": row["class"], "sector": sector, "issuer": None,
            "etf_cap": False, "setup": "W", "p": 0.5, "m": m, "adtv": adtv, "entry_date": d.isoformat(),
            "band": band, "stop": stop, "target": target}


def _tier(market: str, adtv: float) -> str:
    return "alto" if adtv >= TIER_CUT[market] else "baixo"


def simulate(book_spec: dict, sessions: list[date], feed: MemoryFeed, plan, rng: random.Random) -> dict:
    """Roda um book sintético com o motor. `plan(st, b, d, rng)` devolve as ordens a lançar antes do pregão d."""
    st = State()
    apply(st, dict(book_spec))
    b = st.books[book_spec["book"]]
    path, inv, entries = [], [], 0
    for d in sessions:
        for o in plan(st, b, d, rng):
            apply(st, o)
        evs = _Session(st, b, d, feed, lambda *a: 1.0, check_suspect_split=False).run()
        entries += sum(1 for e in evs if e["type"] == "entry")
        path.append(b.nav_unit)
        inv.append(1 - b.cash / b.nav if b.nav > 0 else 0.0)
    return {"path": path, "invested": float(np.mean(inv)) if inv else 0.0, "entries": entries}


def random_book(ledger_events: list[dict], st_desk: State, book: str, upto: date, sims: int = 1000,
                seed: int = 20261202, allow_future_universe: bool = False, variants=None,
                feeds: dict | None = None) -> dict:
    b = st_desk.books[book]
    market, up = b.market, upto.isoformat()
    start = date.fromisoformat(b.start)
    sessions = calendars.sessions(market, start, upto)
    orders = {e["order_id"]: e for e in ledger_events if e["type"] == "order" and e["book"] == book}
    entries = [e for e in ledger_events if e["type"] == "entry" and e["book"] == book and e["date"] <= up]
    med = desk_medians(entries, orders)
    by_date = defaultdict(list)
    for e in entries:
        by_date[e["date"]].append(e)

    weeks = [d for d in sessions if d == calendars.next_session(market, d - timedelta(days=d.weekday() + 1))]
    entry_days = sorted(set(weeks) | {date.fromisoformat(x) for x in by_date})
    unis, lookahead = {}, False
    for d in entry_days:
        rows, asof, la = universe_for(market, d, allow_future_universe)
        unis[d] = rows
        lookahead |= la
    symbols = {r["symbol"] for rows in unis.values() for r in rows}
    key = (market, start, upto)
    feed = (feeds or {}).get(key)
    if feed is None or not symbols <= feed.symbols:
        feed = MemoryFeed(market, symbols, start - timedelta(days=45), upto)
        if feeds is not None:
            feeds[key] = feed

    spec = next(e for e in book_open_events(start) if e["book"] == book)
    params = dict(b.params, kill_dd=1.0)   # sem kill switch no Random Book (no desk é pausa para revisão humana)
    spec = dict(spec, date=b.start, capital=b.capital, monthly=b.monthly, params=params, kind="trader",
                trader=f"R-{book}")
    week_set = set(weeks)

    def make_plan(kind):
        state = {"seq": 0}

        def pick(pool, n, rng, taken, d, bk):
            """Sorteia até n ordens válidas, trocando sorteios que pulariam na abertura."""
            cand = [r for r in pool if r["symbol"] not in taken]
            rng.shuffle(cand)
            out = []
            for r in cand[:n + MAX_REDRAWS]:
                if len(out) >= n:
                    break
                state["seq"] += 1
                o = _random_order(feed, r, d, med["m"], med["rr"], state["seq"], bk.book, market)
                if o:
                    out.append(o)
                    taken.add(r["symbol"])
            return out

        def plan(st, bk, d, rng):
            ds = d.isoformat()
            taken = {p.symbol for p in bk.positions.values()} | {o["symbol"] for o in bk.pending.values()}
            if kind == "sempre_ativo":
                if d in week_set:
                    return pick(unis[d], bk.params["max_positions"] - len(bk.positions), rng, taken, d, bk)
                return []
            if ds not in by_date:
                return []
            rows = unis[d]
            if kind == "pareado_datas":
                return pick(rows, len(by_date[ds]), rng, taken, d, bk)
            out = []
            for e in by_date[ds]:
                t = _tier(market, orders[e["order_id"]]["adtv"]) if e["order_id"] in orders else None
                pool = [r for r in rows if t is None or _tier(market, float(r["adtv20"])) == t]
                out += pick(pool, 1, rng, taken, d, bk)
            return out
        return plan

    desk = desk_series(ledger_events, book, up)
    desk_final = desk["nav_unit"][-1] if desk["nav_unit"] else None
    res = {"book": book, "sessions": len(sessions), "sims": sims, "medians": med, "universe_lookahead": lookahead,
           "desk_final": desk_final, "desk_entries": desk["entries"],
           "desk_invested": invested_fraction(desk["cash"], desk["nav"]), "variants": {}}
    for kind in (variants or ("pareado_datas", "pareado_tier", "sempre_ativo")):
        if kind != "sempre_ativo" and not entries:
            res["variants"][kind] = {"note": "desk sem entradas no período: nada a parear"}
            continue
        rng = random.Random(f"{seed}-{book}-{kind}")
        finals, mdds, invs, ents = [], [], [], []
        for _ in range(sims):
            r = simulate(spec, sessions, feed, make_plan(kind), rng)
            finals.append(r["path"][-1])
            mdds.append(max_drawdown(r["path"]))
            invs.append(r["invested"])
            ents.append(r["entries"])
        f = np.array(finals)
        v = {"p05": float(np.percentile(f, 5)), "p25": float(np.percentile(f, 25)), "median": float(np.median(f)),
             "p75": float(np.percentile(f, 75)), "p95": float(np.percentile(f, 95)),
             "median_max_drawdown": float(np.median(mdds)), "median_invested": float(np.median(invs)),
             "median_entries": float(np.median(ents))}
        if desk_final is not None:
            v["desk_percentile"] = midrank_percentile(f, desk_final)
            v["p_random_beats_desk"] = float((f > desk_final).mean() + 0.5 * (f == desk_final).mean())
        res["variants"][kind] = {k: round(x, 6) if isinstance(x, float) else x for k, x in v.items()}
    return res


# ============================================================================ relatório

def run(ledger: Ledger | None = None, upto: date | None = None, sims: int = 1000,
        allow_future_universe: bool = False, write: bool = True, sync: bool = True) -> dict:
    ledger = ledger or Ledger()
    evs = ledger.read()
    st = load(ledger)
    if not st.books:
        raise LookupError("ledger sem books: rode ledger-init")
    report = {"generated": date.today().isoformat(), "books": {}, "consensus": {}, "mechanical": {}, "warnings": [], "sync": []}
    feeds: dict = {}   # um carregamento de preços por mercado e período, compartilhado entre os books
    for market in ("BR", "US"):
        bks = [b for b in st.books.values() if b.market == market and b.last_date]
        if not bks:
            continue
        end = min(upto, date.fromisoformat(min(b.last_date for b in bks))) if upto else \
            date.fromisoformat(min(b.last_date for b in bks))
        start = min(date.fromisoformat(b.start) for b in bks)
        sessions = calendars.sessions(market, start, end)
        if sync:
            weeks = [d for d in sessions if d.weekday() == 0 or d == sessions[0]]
            syms = set()
            for d in weeks:
                try:
                    syms |= {r["symbol"] for r in universe_for(market, d, allow_future_universe)[0]}
                except LookupError:
                    pass
            report["sync"].append(sync_data(market, start, end, syms))
        feed = MemoryFeed(market, {s for _, s in PASSIVE[market] if s}, start - timedelta(days=10), end)
        for name, sym in PASSIVE[market]:
            if sym and feed.bar(market, sym, end) is None:
                report["warnings"].append(f"{sym} sem barra em {end}: benchmark carregou a última cota")
        series = {}
        for b in bks:
            ds = desk_series(evs, b.book, end.isoformat())
            row = {"book": b.book, "start": b.start, "end": end.isoformat(),
                   "desk": {"nav_unit": ds["nav_unit"][-1] if ds["nav_unit"] else None,
                            "nav": ds["nav"][-1] if ds["nav"] else None,
                            "max_drawdown": round(max_drawdown(ds["nav_unit"]), 6) if ds["nav_unit"] else None,
                            "entries": ds["entries"], "invested": invested_fraction(ds["cash"], ds["nav"])},
                   "passive": {}}
            if b.kind == "mechanical":   # benchmark do próprio trader: sem Random Book nem passivos
                series[b.book] = ds
                report["mechanical"].setdefault(market, {})[b.book] = row["desk"] | {"start": b.start}
                continue
            bsess = [d for d in sessions if d.isoformat() >= b.start]
            for name, sym in PASSIVE[market]:
                if sym is None:
                    close = cdi_index(feed, bsess)
                    buy = close
                else:
                    close, buy = tr_index(feed, market, sym, bsess)
                row["passive"][name] = {"nav_unit": round(close[-1], 6) if close and close[-1] else None,
                                        "nav_same_contributions": round(money_path(close, buy, bsess, b) or 0, 2) or None,
                                        "max_drawdown": round(max_drawdown([x for x in close if x]), 6) if close else None}
            row["random_book"] = random_book(evs, st, b.book, end, sims, allow_future_universe=allow_future_universe,
                                             feeds=feeds)
            report["books"][b.book] = row
            series[b.book] = ds
        wb, cm, cons = (f"WB-{market}", f"CM-{market}", f"CONS-{market}")
        if all(k in series for k in (wb, cm, cons)) and series[cons]["nav_unit"]:
            comb = combined_unit(series[wb], series[cm])
            report["consensus"][market] = {"end": end.isoformat(), "cons_nav_unit": series[cons]["nav_unit"][-1],
                                           "separate_combined_nav_unit": round(comb[-1], 6) if comb else None,
                                           "cons_max_drawdown": round(max_drawdown(series[cons]["nav_unit"]), 6),
                                           "separate_max_drawdown": round(max_drawdown(comb), 6) if comb else None}
        def closed_r(book):
            rs = [c["r_trade"] for c in st.books[book].closed if c["date"] <= end.isoformat()] if book in st.books else []
            return len(rs), (round(float(np.mean(rs)), 4) if rs else None)

        def overlap(trader, mec):
            ent = lambda bk: {e["symbol"] for e in evs if e["type"] == "entry" and e.get("book") == bk  # noqa: E731
                              and e["date"] <= end.isoformat()}
            t = ent(trader)
            return round(len(t & ent(mec)) / len(t), 4) if t else None

        for trader, mec in ((f"WB-{market}", f"MEC-W-{market}"), (f"CM-{market}", f"MEC-C-{market}")):
            if trader in series and mec in series and series[mec]["nav_unit"] and series[trader]["nav_unit"]:
                (tn, tr), (mn, mr) = closed_r(trader), closed_r(mec)
                report["mechanical"].setdefault(market, {})[f"{trader} × {mec}"] = {
                    "trader_invested": invested_fraction(series[trader]["cash"], series[trader]["nav"]),
                    "mechanical_invested": invested_fraction(series[mec]["cash"], series[mec]["nav"]),
                    "trader_closed": tn, "mechanical_closed": mn, "trader_expectancy_r": tr, "mechanical_expectancy_r": mr,
                    "overlap": overlap(trader, mec),
                    "end": end.isoformat(), "trader_nav_unit": series[trader]["nav_unit"][-1],
                    "mechanical_nav_unit": series[mec]["nav_unit"][-1],
                    "trader_entries": series[trader]["entries"], "mechanical_entries": series[mec]["entries"],
                    "trader_max_drawdown": round(max_drawdown(series[trader]["nav_unit"]), 6),
                    "mechanical_max_drawdown": round(max_drawdown(series[mec]["nav_unit"]), 6)}
    if write:
        report["files"] = write_report(report)
    return report


def _pct(x: float | None) -> str:
    return "—" if x is None else f"{(x - 1) * 100:+.2f}%"


def _p(x: float | None) -> str:
    return "—" if x is None else f"{x * 100:.0f}%"


def write_report(rep: dict) -> dict:
    REPORT_DIR.mkdir(exist_ok=True)
    tag = rep["generated"]
    jpath, mpath = REPORT_DIR / f"benchmarks_{tag}.json", REPORT_DIR / f"benchmarks_{tag}.md"
    jpath.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    L = [f"# Benchmarks e Random Book — {tag}", "",
         "Retornos pela cota (TWR, antes de impostos), do início de cada book até o último pregão comum do mercado. "
         "Random Book: o motor do desk rodando books com ativos sorteados do universo elegível (mesmas regras, custos, "
         "aportes, CDI e proventos), com o mesmo número de entradas do desk nas mesmas datas. "
         "*Percentil do desk* = % das trajetórias aleatórias que terminaram abaixo do desk (empates contam metade).", ""]
    L += ["| Book | Período | Desk | Sem risco | Mercado | Random (mediana) | Random p05–p95 | Percentil do desk | Variante | Max DD desk |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for bk, r in rep["books"].items():
        (n1, a), (n2, m) = list(r["passive"].items())
        vname = "pareado_datas"
        rv = r["random_book"]["variants"].get(vname) or {}
        if "median" not in rv:
            vname = "sempre_ativo"
            rv = r["random_book"]["variants"].get(vname, {})
        pc = rv.get("desk_percentile")
        L.append(f"| {bk} | {r['start']} → {r['end']} | {_pct(r['desk']['nav_unit'])} | {n1} {_pct(a['nav_unit'])} | "
                 f"{n2} {_pct(m['nav_unit'])} | {_pct(rv.get('median'))} | {_pct(rv.get('p05'))} a {_pct(rv.get('p95'))} | "
                 f"{'—' if pc is None else f'{pc:.0f}'} | {vname} | {(r['desk']['max_drawdown'] or 0) * 100:.1f}% |")
    L += ["", "## Random Book por variante", "",
          "| Book | Variante | Mediana | p05 | p95 | Percentil do desk | Max DD mediano | Entradas (desk / random) | % investido médio (desk / random) |",
          "|---|---|---|---|---|---|---|---|---|"]
    for bk, r in rep["books"].items():
        rb = r["random_book"]
        for k, v in rb["variants"].items():
            if "median" not in v:
                L.append(f"| {bk} | {k} | {v.get('note', '')} | | | | | | |")
                continue
            pc = v.get("desk_percentile")
            L.append(f"| {bk} | {k} | {_pct(v['median'])} | {_pct(v['p05'])} | {_pct(v['p95'])} | "
                     f"{'—' if pc is None else f'{pc:.0f}'} | {v['median_max_drawdown'] * 100:.1f}% | "
                     f"{rb['desk_entries']} / {v['median_entries']:.0f} | {_p(rb['desk_invested'])} / {_p(v['median_invested'])} |")
    notes = {bk: r["random_book"]["medians"]["source"] for bk, r in rep["books"].items()}
    L += ["", f"Stops e alvos do Random Book: {DEFAULT_M} ATR e R:R {DEFAULT_RR} até o desk ter {MIN_ENTRIES_FOR_MEDIANS} "
          "entradas; depois, as medianas do próprio book (" + "; ".join(f"{k}: {v}" for k, v in notes.items()) + ").",
          "", "O Random Book não tem p (o recheck de EV sempre passa), nem blackout de resultado, nem kill switch, nem a "
          "trava de desdobramento suspeito. Sorteios que pulariam na abertura são trocados por outros.",
          "", "Proventos vêm do Yahoo, que os publica com alguns dias de atraso: o retorno dos últimos pregões pode estar "
          "sem o provento mais recente (no desk e nos benchmarks), e se corrige quando o relatório é refeito."]
    la = [bk for bk, r in rep["books"].items() if r["random_book"]["universe_lookahead"]]
    if la:
        L += ["", f"⚠ **Ensaio com lookahead:** {', '.join(la)} usaram um universo posterior às datas simuladas."]
    for w in rep.get("warnings", []):
        L += ["", f"⚠ {w}"]
    if rep["consensus"]:
        L += ["", "## Consenso × books separados (Seção 3.1)", "",
              "| Mercado | Até | CONS | WB + CM combinados | Max DD CONS | Max DD separados |", "|---|---|---|---|---|---|"]
        for mk, c in rep["consensus"].items():
            L.append(f"| {mk} | {c['end']} | {_pct(c['cons_nav_unit'])} | {_pct(c['separate_combined_nav_unit'])} | "
                     f"{c['cons_max_drawdown'] * 100:.1f}% | {(c['separate_max_drawdown'] or 0) * 100:.1f}% |")
    pairs = [(mk, k, v) for mk, d in rep.get("mechanical", {}).items() for k, v in d.items() if "×" in k]
    if pairs:
        L += ["", "## Trader × Baseline Mecânico (Seção 9: a IA tem edge sobre o próprio sinal?)", "",
              "Cada célula: trader / mecânico. Cota e DD sozinhos misturam exposição (CDI, beta) com seleção: olhe "
              "também o % investido e a expectativa por trade fechado.", "",
              "| Mercado | Par | Até | Cota | Max DD | % investido | Entradas | Fechados | R médio por trade | Sobreposição |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        r_ = lambda x: "—" if x is None else f"{x:+.2f}R"  # noqa: E731
        for mk, k, c in pairs:
            L.append(f"| {mk} | {k} | {c['end']} | {_pct(c['trader_nav_unit'])} / {_pct(c['mechanical_nav_unit'])} | "
                     f"{c['trader_max_drawdown'] * 100:.1f}% / {c['mechanical_max_drawdown'] * 100:.1f}% | "
                     f"{_p(c['trader_invested'])} / {_p(c['mechanical_invested'])} | "
                     f"{c['trader_entries']} / {c['mechanical_entries']} | {c['trader_closed']} / {c['mechanical_closed']} | "
                     f"{r_(c['trader_expectancy_r'])} / {r_(c['mechanical_expectancy_r'])} | {_p(c['overlap'])} |")
    L += ["", "Poucos meses de retorno são quase só ruído (Seção 1): o percentil do Random Book é o número a olhar, "
          "e só vale como evidência com dezenas de trades."]
    mpath.write_text("\n".join(L) + "\n", encoding="utf-8")
    return {"json": str(jpath), "md": str(mpath)}
