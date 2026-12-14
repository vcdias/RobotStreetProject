"""Motor de execução (Rulebook v1.2, Seções 3, 5 e 8). Fills simulados com barras diárias.

Ordem dos acontecimentos num pregão, para cada book do mercado:
  1. CDI sobre o caixa (só BR): todas as taxas desde o pregão anterior, inclusive, até a véspera, para não
     perder dias úteis bancários em que a B3 fecha (24/12, por exemplo). Todas já publicadas às 20h.
  2. Aporte no primeiro pregão do mês (a partir do mês seguinte ao início), pela cota do fechamento anterior
     acrescida do CDI do pernoite.
  3. Eventos da data-ex: desdobramento e provento ajustam posições, stops pendentes e ordens do dia;
     provento entra no caixa.
  4. Stops elevados no domingo passam a valer (nunca retroativos).
  5. Na abertura: VENDER discricionário, stop furado no gap, alvo furado no gap.
  6. Na abertura: entradas, das de maior EV para as de menor (banda, gap, recheck de EV, custo, limites, tamanho).
  7. No pregão: mínima ≤ stop → stop; máxima ≥ alvo → alvo; os dois no mesmo dia → stop.
  8. No fechamento: time stop no 25º pregão (o pregão de entrada é o 1º).
  9. Marcação a mercado, cota, pico e kill switch.

As regras de saída são as mesmas do simulador de `base_rates._simulate`, para que as taxas históricas
e os trades reais sejam comparáveis. Banda, stop e alvo das ordens são sempre em preço com provento
(o de domingo): o ajuste da data-ex é do motor, nunca do trader.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Callable, Protocol

from . import calendars
from .base_rates import _SPLIT_RATIOS, TIME_STOP, cost_per_side
from .books import Book, State, StateError, apply, book_open_events, open_risk, replay
from .ledger import Ledger, LedgerError

EV_MIN = 0.2
COST_VETO = 0.20            # custo de ida e volta > 20% do risco por ação → veto
SPLIT_RATIOS = _SPLIT_RATIOS
SPLIT_TOL = 0.05
LATE_DIV_DAYS = 45          # janela para recuperar proventos que o Yahoo publica com atraso


@dataclass
class Bar:
    o: float
    h: float
    l: float
    c: float


class Feed(Protocol):
    def bar(self, market: str, symbol: str, d: date) -> Bar | None: ...
    def dividend(self, market: str, symbol: str, d: date) -> float: ...
    def split(self, market: str, symbol: str, d: date) -> float | None: ...
    def cdi_rates(self, start: date, end: date) -> list[tuple[str, float]]: ...   # start ≤ data < end
    def dividends_between(self, market: str, symbol: str, start: date, end: date) -> list[tuple[str, float]]: ...  # start ≤ data < end
    def has_session_data(self, market: str, d: date) -> bool: ...


EvFn = Callable[[str, str, float, float, float], float]


def admission_ev(market: str, setup: str, p: float, rr: float, m: float) -> float:
    from .admission import evaluate
    out = evaluate(market, setup, p, rr, m)
    if "error" in out:
        raise LookupError(out["error"])
    return out["ev_empirical"]


def _round_qty(market: str, q: float) -> float:
    if market == "BR":
        return float(math.floor(q + 1e-9))               # fracionário da B3: 1 ação
    return math.floor(q * 1e4 + 1e-9) / 1e4               # ações fracionárias nos EUA


def _r6(x: float) -> float:
    return round(x, 6)


INDEX_PROXY = {"BR": "BOVA11", "US": "SPY"}
CRASH_THRESHOLD = 0.08   # movimento sistêmico do índice >= 8%: não congelar posição como split suspeito (2026-12-08)


def _suspect_split(prev_close: float | None, open_: float) -> float | None:
    """Abertura ≈ fechamento anterior / r (ou × r) para uma razão comum de desdobramento → suspeito."""
    if not prev_close or open_ <= 0:
        return None
    x = prev_close / open_
    for r in SPLIT_RATIOS:
        for cand in (r, 1 / r):
            if abs(x / cand - 1) < SPLIT_TOL:
                return cand
    return None


# ============================================================================ pregão de um book

class _Session:
    def __init__(self, st: State, b: Book, d: date, feed: Feed, ev_fn: EvFn, check_suspect_split: bool = True):
        self.st, self.b, self.d, self.ds, self.feed, self.ev_fn = st, b, d, d.isoformat(), feed, ev_fn
        self.check_suspect_split = check_suspect_split   # o Random Book não tem humano para fazer unfreeze
        self.events: list[dict] = []
        self.no_bar: set[str] = set()
        self.bars: dict[str, Bar | None] = {}
        self.cdi_amount = 0.0
        self._index_open_move: float | None = None

    def _index_move_at_open(self) -> float:
        """|retorno de abertura do índice| neste pregão (sem lookahead do fechamento; 0 se indisponível ou split)."""
        if self._index_open_move is not None:
            return self._index_open_move
        idx = INDEX_PROXY.get(self.b.market)
        cur = self.bar(idx) if idx else None
        if cur is None:
            self._index_open_move = 0.0
            return 0.0
        prev_d = self.d - timedelta(days=1)
        while not calendars.is_session(self.b.market, prev_d):
            prev_d -= timedelta(days=1)
        prev = self.feed.bar(self.b.market, idx, prev_d)
        if prev is None or prev.c <= 0:
            self._index_open_move = 0.0
            return 0.0
        xo = cur.o / prev.c
        self._index_open_move = abs(xo - 1.0) if (0.6 <= xo <= 1.6) else 0.0
        return self._index_open_move

    def emit(self, e: dict) -> dict:
        e = {"type": e.pop("type"), "date": self.ds, "book": self.b.book, **e}
        apply(self.st, e)
        self.events.append(e)
        return e

    def bar(self, sym: str) -> Bar | None:
        if sym not in self.bars:
            self.bars[sym] = self.feed.bar(self.b.market, sym, self.d)
        return self.bars[sym]

    def held(self, pid: str) -> bool:
        """Posição sem preço confiável hoje: sem barra ou congelada por desdobramento suspeito."""
        return pid in self.no_bar or self.b.positions[pid].frozen

    # ------------------------------------------------------------------ saídas
    def exit(self, pid: str, kind: str, price: float) -> None:
        p = self.b.positions[pid]
        cost = p.qty * price * p.cost_rate
        pnl = p.qty * (price - p.entry) - p.entry_cost - cost + p.dividends
        self.emit({"type": "exit", "pos_id": pid, "symbol": p.symbol, "kind": kind, "price": _r6(price),
                   "qty": p.qty, "cost": _r6(cost), "pnl": _r6(pnl),
                   "r_trade": _r6(pnl / p.risk_money) if p.risk_money else None,
                   "r_nominal": _r6(pnl / p.r_money) if p.r_money else None})

    # ------------------------------------------------------------------ etapas
    def cdi(self) -> None:
        b = self.b
        if b.market != "BR" or b.last_date is None or b.cash <= 0:
            return
        rates = self.feed.cdi_rates(date.fromisoformat(b.last_date), self.d)
        if not rates or rates[0][0] != b.last_date:
            raise LookupError(f"CDI de {b.last_date} ausente no cache")
        f = 1.0
        for _, r in rates:
            f *= 1 + r / 100
        self.cdi_amount = b.cash * (f - 1)
        self.emit({"type": "cdi", "rates": rates, "base": _r6(b.cash), "amount": _r6(self.cdi_amount)})

    def contribution(self) -> None:
        b, d = self.b, self.d
        if b.last_date is None or self.ds <= b.start:
            return
        if d != calendars.first_session_of_month(b.market, d.year, d.month):
            return
        # Cota do fechamento anterior mais o CDI do pernoite (que já pertence a quem estava no book):
        # sem olhar nada do pregão de hoje, e sem diluir os cotistas antigos.
        nav_unit = (b.nav + self.cdi_amount) / b.units
        self.emit({"type": "contribution", "amount": b.monthly, "nav_unit": nav_unit, "units": b.monthly / nav_unit})

    def late_dividends(self) -> None:
        """O Yahoo publica proventos dias depois da data-ex. Credita o que apareceu desde a última rodada.

        Posição aberta: crédito e ajuste de alvo (e do stop, se escrito antes da data-ex) agora. Posição fechada
        depois da data-ex: só o crédito em caixa (quem tinha o papel na data-ex recebe). O valor vem do feed na
        escala da data-ex; um desdobramento depois dela já multiplicou a quantidade, então o valor por ação é
        dividido pela mesma razão (o total em dinheiro não muda).
        """
        b, m = self.b, self.b.market

        def after(splits, dx):
            k = 1.0
            for sd, r in splits:
                if sd > dx:
                    k *= r
            return k

        for p in list(b.positions.values()):
            start = date.fromisoformat(p.entry_date) + timedelta(days=1)
            for dx, dv in self.feed.dividends_between(m, p.symbol, start, self.d):
                if dx not in p.div_dates:
                    ps = dv / after(p.splits, dx)
                    self.emit({"type": "dividend", "pos_id": p.pos_id, "symbol": p.symbol, "per_share": _r6(ps),
                               "qty": p.qty, "amount": _r6(ps * p.qty), "ex_date": dx, "late": True})
        horizon = (self.d - timedelta(days=LATE_DIV_DAYS)).isoformat()
        for c in b.closed:
            if c["date"] < horizon:
                continue
            start = date.fromisoformat(c["entry_date"]) + timedelta(days=1)
            end = date.fromisoformat(c["date"]) + timedelta(days=1)   # data-ex no dia da saída: vendeu ex, recebe
            for dx, dv in self.feed.dividends_between(m, c["symbol"], start, min(end, self.d)):
                if dx not in c["div_dates"]:
                    ps = dv / after(c.get("splits", []), dx)
                    self.emit({"type": "dividend_closed", "pos_id": c["pos_id"], "symbol": c["symbol"],
                               "per_share": _r6(ps), "qty": c["qty"], "amount": _r6(ps * c["qty"]), "ex_date": dx})

    def corporate_events(self) -> None:
        b = self.b
        self.late_dividends()
        for p in list(b.positions.values()):
            r = self.feed.split(b.market, p.symbol, self.d)
            if r and r != 1:
                self.emit({"type": "split", "pos_id": p.pos_id, "symbol": p.symbol, "ratio": r})
            dv = self.feed.dividend(b.market, p.symbol, self.d)
            if dv:
                self.emit({"type": "dividend", "pos_id": p.pos_id, "symbol": p.symbol, "per_share": _r6(dv),
                           "qty": p.qty, "amount": _r6(dv * p.qty)})
        for o in list(b.pending.values()):
            if o["entry_date"] != self.ds:
                continue
            r = self.feed.split(b.market, o["symbol"], self.d)
            if r and r != 1:
                self.emit({"type": "order_adjust", "order_id": o["order_id"], "kind": "split", "value": r})
            dv = self.feed.dividend(b.market, o["symbol"], self.d)
            if dv:
                self.emit({"type": "order_adjust", "order_id": o["order_id"], "kind": "dividend", "value": _r6(dv)})

    def pending_stops(self) -> None:
        for p in list(self.b.positions.values()):
            if p.pending_stop and p.pending_stop[0] <= self.ds:
                if p.pending_stop[1] > p.stop:
                    self.emit({"type": "stop_apply", "pos_id": p.pos_id, "old_stop": _r6(p.stop),
                               "new_stop": _r6(p.pending_stop[1])})
                else:   # um desdobramento/provento no meio pode ter deixado o pedido sem efeito
                    self.emit({"type": "stop_apply", "pos_id": p.pos_id, "old_stop": _r6(p.stop),
                               "new_stop": _r6(p.stop), "note": "pedido não sobe o stop após ajustes; ignorado"})

    def open_exits(self) -> None:
        b = self.b
        for p in list(b.positions.values()):
            if p.entry_date == self.ds:
                continue
            bar = self.bar(p.symbol)
            if p.frozen:
                self.emit({"type": "data_alert", "kind": "frozen", "pos_id": p.pos_id, "symbol": p.symbol,
                           "open": bar.o if bar else None,
                           "note": "posição congelada por desdobramento suspeito: aguarda hotfix (unfreeze ou split)"})
                continue
            if bar is None:
                self.no_bar.add(p.pos_id)
                self.emit({"type": "data_alert", "kind": "no_bar", "pos_id": p.pos_id, "symbol": p.symbol,
                           "note": "sem barra no pregão: posição mantida, sem checar stop/alvo"})
                continue
            r = _suspect_split(p.last_close, bar.o) if self.check_suspect_split else None
            if r is not None and not self.feed.split(b.market, p.symbol, self.d):
                idx_mv = self._index_move_at_open()
                stk_mv = abs(bar.o / p.last_close - 1.0) if p.last_close else 0.0
                if idx_mv >= CRASH_THRESHOLD and stk_mv <= 4.0 * idx_mv:
                    self.emit({"type": "data_alert", "kind": "crash_day_move", "pos_id": p.pos_id, "symbol": p.symbol,
                               "prev_close": p.last_close, "open": bar.o, "ratio_guess": r,
                               "note": "movimento forte em dia de crash sistêmico do índice (≥ 8% na abertura): aviso sem congelar"})
                else:
                    self.emit({"type": "data_alert", "kind": "suspect_split", "pos_id": p.pos_id, "symbol": p.symbol,
                               "prev_close": p.last_close, "open": bar.o, "ratio_guess": r,
                               "note": "salto de preço compatível com desdobramento sem evento: posição congelada até hotfix"})
                    continue
            if p.sell_on and p.sell_on <= self.ds:
                self.exit(p.pos_id, "sell", bar.o)
            elif bar.o <= p.stop:
                self.exit(p.pos_id, "stop", bar.o)
            elif bar.o >= p.target:
                self.exit(p.pos_id, "target", bar.o)

    def equity_at_open(self) -> float:
        b = self.b
        val = 0.0
        for p in b.positions.values():
            bar = self.bar(p.symbol)
            px = p.last_close if (bar is None or self.held(p.pos_id)) else bar.o
            val += p.qty * (px or 0.0)
        return b.cash + val

    def entries(self) -> None:
        b, prm = self.b, self.b.params
        eq = self.equity_at_open()
        cands = []
        # 1º passo: o que não depende das outras ordens (barra, banda, kill switch, EV, custo).
        for o in sorted(b.pending.values(), key=lambda x: x.get("seq", 0)):
            if o["entry_date"] > self.ds:
                continue

            def skip(kind: str, reason: str, o=o, **extra):
                self.emit({"type": "skip", "order_id": o["order_id"], "symbol": o["symbol"], "kind": kind,
                           "reason": reason, **extra})

            if o["entry_date"] < self.ds:
                skip("open", "pregão de entrada não processado a tempo")
                continue
            bar = self.bar(o["symbol"])
            if bar is None:
                skip("open", "sem barra no pregão de entrada")
                continue
            op, (lo, hi), stop, target = bar.o, o["band"], o["stop"], o["target"]
            if b.killed:
                skip("open", "kill switch ativo", open=op)
                continue
            if op < lo or op > hi or op <= stop or op >= target:
                skip("gap", "abertura fora da banda ou além do stop/alvo", open=op)
                continue
            risk_ps = op - stop
            c = cost_per_side(b.market, o["adtv"])
            rr = (target - op) / risk_ps
            # m também é refeito na abertura quando a ordem traz o ATR (o gap muda a distância até o stop)
            m_open = risk_ps / o["atr14"] if o.get("atr14") else o["m"]
            if o.get("l_rule") == "conservative":   # fora do sinal da semana ou FII: não-alvo = −1R
                ev = o["p"] * rr - (1 - o["p"])
            else:
                ev = self.ev_fn(b.market, o["setup"], o["p"], rr, m_open)
            ctx = {"open": op, "rr": _r6(rr), "ev": _r6(ev)}
            if prm.get("admission", True) and ev < EV_MIN:   # o Baseline Mecânico não filtra por EV
                skip("open", f"EV na abertura {ev:+.3f}R < +{EV_MIN}R", **ctx)
                continue
            cost_ratio = 2 * c * op / risk_ps
            if cost_ratio > COST_VETO:
                skip("open", f"custo de ida e volta = {cost_ratio:.0%} do risco > {COST_VETO:.0%}", **ctx)
                continue
            cands.append((ev, o.get("seq", 0), o, op, risk_ps, c, ctx, skip))
        # 2º passo: vagas, setor, emissor, caixa e risco, das ordens de maior EV para as de menor (Seção 3.1).
        r_money = prm["r_pct"] * eq
        # O Baseline Mecânico mantém a ordem do sorteio do plano (seq), sem reordenar pelo EV da abertura.
        order_key = (lambda x: (-x[0], x[1])) if prm.get("admission", True) else (lambda x: x[1])
        for ev, _, o, op, risk_ps, c, ctx, skip in sorted(cands, key=order_key):
            if any(p.symbol == o["symbol"] for p in b.positions.values()):
                skip("open", f"já há posição aberta em {o['symbol']} neste book", **ctx)
                continue
            if len(b.positions) >= prm["max_positions"]:
                skip("open", f"máximo de {prm['max_positions']} posições", **ctx)
                continue
            sec = o.get("sector")
            if sec and sum(1 for p in b.positions.values() if p.sector == sec) >= prm["max_sector"]:
                skip("open", f"máximo de {prm['max_sector']} posições no setor {sec}", **ctx)
                continue
            iss = o.get("issuer")
            if iss and b.kind == "trader":
                same = [x for x in self.st.books.values() if x.trader == b.trader]
                if any(p.issuer == iss for x in same for p in x.positions.values()):
                    skip("open", f"já há posição no emissor {iss} em um book do mesmo trader", **ctx)
                    continue
            cap = prm["pos_cap_etf"] if o.get("etf_cap") else prm["pos_cap"]
            q_risk = r_money / risk_ps
            q_cap = cap * eq / op
            q_cash = b.cash / (op * (1 + c))
            qty = _round_qty(b.market, min(q_risk, q_cap, q_cash))
            if qty <= 0:
                skip("open", "quantidade zero após teto, caixa e arredondamento", **ctx)
                continue
            risk_money = qty * risk_ps
            if open_risk(b) + risk_money > prm["open_risk_cap"] * eq + 1e-9:
                skip("open", f"risco aberto passaria de {prm['open_risk_cap']:.0%} do patrimônio", **ctx)
                continue
            binding = min((("risco", q_risk), ("teto", q_cap), ("caixa", q_cash)), key=lambda t: t[1])[0]
            self.emit({"type": "entry", "order_id": o["order_id"], "pos_id": o["order_id"], "symbol": o["symbol"],
                       "price": op, "qty": qty, "cost_rate": c, "cost": _r6(qty * op * c), "equity": _r6(eq),
                       "r_money": _r6(r_money), "risk_money": _r6(risk_money), "r_eff": _r6(risk_money / r_money),
                       "size_limit": binding, "rr": ctx["rr"], "ev": ctx["ev"],
                       "time_stop_date": calendars.add_sessions(b.market, self.d, TIME_STOP).isoformat()})

    def intraday_and_close(self) -> None:
        b = self.b
        for p in list(b.positions.values()):
            if self.held(p.pos_id):
                continue
            bar = self.bar(p.symbol)
            if bar is None:
                continue
            if bar.l <= p.stop:
                self.exit(p.pos_id, "stop", p.stop)
            elif bar.h >= p.target:
                self.exit(p.pos_id, "target", p.target)
            elif self.ds >= p.time_stop_date:
                self.exit(p.pos_id, "time", bar.c)

    def mark(self) -> None:
        b = self.b
        closes = {}
        for p in b.positions.values():
            bar = self.bar(p.symbol)
            closes[p.pos_id] = p.last_close if (bar is None or self.held(p.pos_id)) else bar.c
        nav = b.cash + sum(b.positions[pid].qty * c for pid, c in closes.items())
        nav_unit = nav / b.units
        peak = max(b.peak_nav_unit, nav_unit)
        kpeak = max(b.kill_peak, nav_unit)
        self.emit({"type": "mark", "cash": _r6(b.cash), "nav": _r6(nav), "units": _r6(b.units),
                   "nav_unit": _r6(nav_unit), "peak_nav_unit": _r6(peak), "kill_peak_nav_unit": _r6(kpeak),
                   "drawdown": _r6(nav_unit / peak - 1), "open_risk": _r6(open_risk(b)),
                   "positions": len(b.positions), "closes": closes})
        if not b.killed and nav_unit <= (1 - b.params["kill_dd"]) * kpeak:
            self.emit({"type": "kill_switch", "nav_unit": _r6(nav_unit), "kill_peak_nav_unit": _r6(kpeak),
                       "note": f"cota caiu {b.params['kill_dd']:.0%} do pico: sem novos trades até revisão com o Vitor"})

    def run(self) -> list[dict]:
        self.cdi()
        self.contribution()
        self.corporate_events()
        self.pending_stops()
        self.open_exits()
        self.entries()
        self.intraday_and_close()
        self.mark()
        return self.events


# ============================================================================ API

def load(ledger: Ledger) -> State:
    return replay(ledger.read())


def init_books(ledger: Ledger, start: date) -> dict:
    if ledger.read():
        raise LedgerError("o ledger já tem eventos; o início do desk só pode ser gravado uma vez")
    evs = []
    for e in book_open_events(start):
        e["date"] = calendars.next_session(e["market"], start, include_today=True).isoformat()
        evs.append(e)
    out = ledger.append_batch(evs, expect_last_seq=0)
    return {"books": [e["book"] for e in out], "start": {e["book"]: e["date"] for e in out}}


def _book(st: State, book: str) -> Book:
    if book not in st.books:
        raise StateError(f"book desconhecido: {book}")
    return st.books[book]


def _open_pos(st: State, book: str, pos_id: str, discretionary: bool = True):
    b = _book(st, book)
    if discretionary and not b.params["discretionary"]:
        raise ValueError(f"{book} ({b.kind}): só saídas mecânicas")
    if pos_id not in b.positions:
        raise ValueError(f"posição {pos_id} não está aberta em {book}")
    return b, b.positions[pos_id]


def _exec_date(b: Book, asof: date) -> date:
    """Próximo pregão após `asof`; recusa se o motor já processou esse pregão (seria retroativo)."""
    d = calendars.next_session(b.market, asof)
    if b.last_date and d.isoformat() <= b.last_date:
        raise ValueError(f"o pregão {d} já foi processado em {b.book}: a decisão seria retroativa")
    return d


REQUIRED = ("book", "symbol", "cls", "setup", "p", "m", "adtv", "entry_date", "band", "stop", "target")


def order_event(st: State, order: dict) -> dict:
    """Valida a ordem contra o estado e devolve o evento (sem gravar). Usado também pelo final do domingo."""
    missing = [k for k in REQUIRED if order.get(k) in (None, "")]
    if missing:
        raise ValueError(f"ordem sem campos obrigatórios: {missing}")
    b = _book(st, order["book"])
    d = date.fromisoformat(order["entry_date"])
    if not calendars.is_session(b.market, d):
        raise ValueError(f"{d} não é pregão em {b.market}")
    if d.isoformat() < b.start or (b.last_date and d.isoformat() <= b.last_date):
        raise ValueError(f"pregão de entrada {d} já passou para o book {b.book}")
    lo, hi = map(float, order["band"])
    stop, target, p = float(order["stop"]), float(order["target"]), float(order["p"])
    if not (0 < stop < lo <= hi < target):
        raise ValueError("níveis inválidos: precisa stop < banda_mín ≤ banda_máx < alvo")
    if not 0 < p < 1:
        raise ValueError("p fora de (0, 1)")
    if order["setup"] not in ("W", "C"):
        raise ValueError("setup deve ser W ou C")
    oid = order.get("order_id") or f"{b.book}-{d.isoformat()}-{order['symbol']}"
    if oid in st.order_ids:
        raise ValueError(f"order_id repetido: {oid}")
    ev = {"type": "order", "book": b.book, "date": d.isoformat(), "order_id": oid,
          "ticket_id": order.get("ticket_id"), "symbol": order["symbol"], "cls": order["cls"],
          "sector": order.get("sector"), "issuer": order.get("issuer"), "etf_cap": bool(order.get("etf_cap", False)),
          "setup": order["setup"], "p": p, "m": float(order["m"]), "adtv": float(order["adtv"]),
          "entry_date": d.isoformat(), "band": [lo, hi], "stop": stop, "target": target}
    for k in ("atr14", "l_rule"):
        if order.get(k) is not None:
            ev[k] = order[k]
    st.order_ids.add(oid)
    return ev


def submit_order(ledger: Ledger, order: dict) -> dict:
    st = load(ledger)
    return ledger.append_batch([order_event(st, order)], expect_last_seq=st.last_seq)[0]


def p_equilibrium(price: float, stop: float, target: float) -> float:
    """Seção 7, passo 2: p de indiferença entre vender agora e segurar até stop ou alvo.

    O custo de saída é proporcional e é pago nos dois caminhos (vender agora, stop ou alvo), então cancela:
    p_eq = (preço − stop) / (alvo − stop). Correção do red team da Carren (2026-12-02).
    """
    return (price - stop) / (target - stop)


def sell_event(st: State, book: str, pos_id: str, p_updated: float, reason: str, asof: date) -> dict:
    b, p = _open_pos(st, book, pos_id)
    if p.sell_on:
        raise ValueError(f"posição {pos_id} já tem venda marcada para {p.sell_on}")
    if not 0 < p_updated < 1:
        raise ValueError("p atualizado fora de (0, 1)")
    px = p.last_close
    peq = p_equilibrium(px, p.stop, p.target)
    if not p_updated < peq:
        raise ValueError(f"VENDER exige p atualizado < p_eq ({p_updated:.3f} ≥ {peq:.3f}); a decisão é MANTER")
    exec_d = _exec_date(b, asof)
    ev = {"type": "sell_order", "book": book, "date": asof.isoformat(), "pos_id": pos_id, "exec_date": exec_d.isoformat(),
          "p_updated": p_updated, "p_eq": round(peq, 4), "ref_price": px, "reason": reason}
    return ev


def submit_sell(ledger: Ledger, book: str, pos_id: str, p_updated: float, reason: str, asof: date) -> dict:
    st = load(ledger)
    ev = sell_event(st, book, pos_id, p_updated, reason, asof)
    return ledger.append_batch([ev], expect_last_seq=st.last_seq)[0]


def stop_raise_event(st: State, book: str, pos_id: str, new_stop: float, reason: str, asof: date) -> dict:
    b, p = _open_pos(st, book, pos_id)
    current = p.pending_stop[1] if p.pending_stop else p.stop
    if not new_stop > current:
        raise ValueError(f"stops só sobem: {new_stop} ≤ stop atual {current}")
    if p.last_close and new_stop >= p.last_close:
        raise ValueError(f"novo stop {new_stop} ≥ último fechamento {p.last_close}")
    exec_d = _exec_date(b, asof)
    ev = {"type": "stop_raise", "book": book, "date": asof.isoformat(), "pos_id": pos_id, "exec_date": exec_d.isoformat(),
          "old_stop": p.stop, "new_stop": new_stop, "reason": reason}
    return ev


def submit_stop_raise(ledger: Ledger, book: str, pos_id: str, new_stop: float, reason: str, asof: date) -> dict:
    st = load(ledger)
    ev = stop_raise_event(st, book, pos_id, new_stop, reason, asof)
    return ledger.append_batch([ev], expect_last_seq=st.last_seq)[0]


def unfreeze(ledger: Ledger, book: str, pos_id: str, note: str, asof: date) -> dict:
    """Hotfix: libera uma posição congelada por desdobramento suspeito que era movimento real de preço."""
    st = load(ledger)
    b, p = _open_pos(st, book, pos_id, discretionary=False)
    if not p.frozen:
        raise ValueError(f"posição {pos_id} não está congelada")
    ev = {"type": "unfreeze", "book": book, "date": asof.isoformat(), "pos_id": pos_id, "by": "Vitor", "note": note}
    return ledger.append_batch([ev], expect_last_seq=st.last_seq)[0]


def kill_reset(ledger: Ledger, book: str, note: str, asof: date) -> dict:
    st = load(ledger)
    b = _book(st, book)
    if not b.killed:
        raise ValueError(f"kill switch de {book} não está ativo")
    ev = {"type": "kill_reset", "book": book, "date": asof.isoformat(), "by": "Vitor", "note": note}
    return ledger.append_batch([ev], expect_last_seq=st.last_seq)[0]


def process(ledger: Ledger, market: str, upto: date, feed: Feed, ev_fn: EvFn = admission_ev) -> dict:
    """Processa, em ordem, todos os pregões ainda não marcados de cada book do mercado até `upto`.

    Cada pregão é gravado inteiro (todos os books) ou não é gravado: se faltar dado no meio, nada entra.
    """
    st = load(ledger)
    books = [b for b in st.books.values() if b.market == market]
    if not books:
        return {"market": market, "processed": [], "note": "nenhum book aberto"}
    first = min(date.fromisoformat(b.last_date or b.start) for b in books)
    done, waiting = [], None
    for d in calendars.sessions(market, first, upto):
        ds = d.isoformat()
        todo = [b for b in books if b.start <= ds and (b.last_date is None or b.last_date < ds)]
        if not todo:
            continue
        if not feed.has_session_data(market, d):
            waiting = {"date": ds, "reason": "dados do pregão ainda não disponíveis"}
            break
        try:
            batch = []
            for b in todo:
                batch += _Session(st, b, d, feed, ev_fn).run()
        except LookupError as e:
            waiting = {"date": ds, "reason": str(e)}
            break   # o estado em memória ficou parcial, mas nada foi gravado; a próxima rodada recomeça do ledger
        written = ledger.append_batch(batch, expect_last_seq=st.last_seq)
        st.last_seq = written[-1]["seq"]
        done.append({"date": ds, "events": len(written),
                     "by_type": {t: sum(1 for e in written if e["type"] == t) for t in sorted({e["type"] for e in written})}})
    return {"market": market, "upto": upto.isoformat(), "processed": done, "waiting": waiting}
