"""Books, cotas e o estado do desk reconstruído a partir do ledger (Rulebook v1.2, Seções 3 e 5).

O estado nunca é salvo: é sempre `replay(ledger)`. Toda mudança passa por um evento, e o mesmo `apply()`
serve para reconstruir o passado e para avançar o motor. Assim o estado é função pura do ledger.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

TRADER_PARAMS = {"r_pct": 0.01, "pos_cap": 0.25, "pos_cap_etf": 0.35, "max_sector": 2,
                 "open_risk_cap": 0.05, "kill_dd": 0.15, "discretionary": True}
CONS_PARAMS = {"r_pct": 0.005, "pos_cap": 0.125, "pos_cap_etf": 0.175, "max_sector": 4,
               "open_risk_cap": 0.05, "kill_dd": 0.15, "discretionary": False}

# Baseline Mecânico (Seção 9): o sinal puro de cada setup, com as regras de risco de um book de trader,
# sem filtro de EV, sem julgamento e só com saídas mecânicas.
# Sem kill switch: o Baseline precisa rodar o sinal puro o tempo todo (como o Random Book). O DD fica no relatório.
MECH_PARAMS = dict(TRADER_PARAMS, discretionary=False, admission=False, kill_dd=1.0)

# book: (trader, mercado, moeda, capital inicial, aporte mensal, máx posições, tipo)
BOOK_SPECS = {
    "WB-BR":   ("Wharlie", "BR", "BRL", 2500.0, 250.0, 5, "trader"),
    "CM-BR":   ("Carren",  "BR", "BRL", 2500.0, 250.0, 5, "trader"),
    "CONS-BR": ("Consenso", "BR", "BRL", 5000.0, 500.0, 10, "consensus"),
    "WB-US":   ("Wharlie", "US", "USD", 250.0, 50.0, 4, "trader"),
    "CM-US":   ("Carren",  "US", "USD", 250.0, 50.0, 4, "trader"),
    "CONS-US": ("Consenso", "US", "USD", 500.0, 100.0, 8, "consensus"),
    "MEC-W-BR": ("Mecânico W", "BR", "BRL", 2500.0, 250.0, 5, "mechanical"),
    "MEC-C-BR": ("Mecânico C", "BR", "BRL", 2500.0, 250.0, 5, "mechanical"),
    "MEC-W-US": ("Mecânico W", "US", "USD", 250.0, 50.0, 4, "mechanical"),
    "MEC-C-US": ("Mecânico C", "US", "USD", 250.0, 50.0, 4, "mechanical"),
}
MECH_SETUP = {"MEC-W-BR": "W", "MEC-C-BR": "C", "MEC-W-US": "W", "MEC-C-US": "C"}
PARAMS_BY_KIND = {"trader": TRADER_PARAMS, "consensus": CONS_PARAMS, "mechanical": MECH_PARAMS}


def book_open_events(start: date) -> list[dict]:
    out = []
    for book, (trader, market, ccy, cap, monthly, max_pos, kind) in BOOK_SPECS.items():
        params = dict(PARAMS_BY_KIND[kind], max_positions=max_pos)
        if kind == "mechanical":
            params["setup"] = MECH_SETUP[book]
        out.append({"type": "book_open", "book": book, "date": start.isoformat(), "trader": trader,
                    "market": market, "currency": ccy, "kind": kind, "capital": cap, "monthly": monthly,
                    "params": params})
    return out


@dataclass
class Position:
    pos_id: str
    order_id: str
    ticket_id: str | None
    symbol: str
    cls: str
    sector: str | None
    issuer: str | None
    setup: str
    p: float
    entry_date: str
    entry: float
    qty: float
    stop: float
    initial_stop: float
    target: float
    cost_rate: float
    entry_cost: float
    time_stop_date: str
    r_money: float           # 1R nominal do book na entrada
    risk_money: float        # qty × (entrada − stop inicial): o risco efetivamente tomado
    dividends: float = 0.0
    div_dates: list = field(default_factory=list)   # datas-ex já creditadas (evita crédito duplo dos atrasados)
    last_close: float | None = None
    sell_on: str | None = None   # VENDER discricionário: executa na abertura deste pregão
    pending_stop: list | None = None   # [pregão em que vale, novo stop, data do pedido]: nunca retroativo
    stop_set: str = ""           # data em que o stop atual foi escrito (entrada ou pedido de stop_raise)
    splits: list = field(default_factory=list)      # [data, razão] dos desdobramentos durante a posição
    frozen: bool = False         # desdobramento suspeito: sem stop/alvo até hotfix (unfreeze ou split)


@dataclass
class Book:
    book: str
    trader: str
    market: str
    currency: str
    kind: str
    capital: float
    monthly: float
    params: dict
    start: str
    cash: float
    units: float
    peak_nav_unit: float = 1.0
    kill_peak: float = 1.0            # pico de referência do kill switch; recomeça no kill_reset
    nav_unit: float = 1.0
    nav: float = 0.0
    last_date: str | None = None      # último pregão marcado a mercado (= processado)
    killed: bool = False
    positions: dict = field(default_factory=dict)
    pending: dict = field(default_factory=dict)
    closed: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    contributed: float = 0.0


@dataclass
class State:
    books: dict = field(default_factory=dict)
    last_seq: int = 0
    order_ids: set = field(default_factory=set)


class StateError(RuntimeError):
    pass


def apply(st: State, ev: dict) -> None:
    t = ev["type"]
    st.last_seq = ev.get("seq", st.last_seq)
    if t.startswith("cycle_"):   # ciclo de domingo (desk/sunday.py): registro, não mexe nos books
        return
    if t == "book_open":
        if ev["book"] in st.books:
            raise StateError(f"book {ev['book']} já aberto")
        st.books[ev["book"]] = Book(book=ev["book"], trader=ev["trader"], market=ev["market"], currency=ev["currency"],
                                    kind=ev["kind"], capital=ev["capital"], monthly=ev["monthly"], params=ev["params"],
                                    start=ev["date"], cash=ev["capital"], units=ev["capital"], nav=ev["capital"])
        return
    b: Book = st.books[ev["book"]]
    if t == "contribution":
        b.cash += ev["amount"]
        b.units += ev["units"]
        b.contributed += ev["amount"]
    elif t == "order":
        st.order_ids.add(ev["order_id"])
        b.pending[ev["order_id"]] = dict(ev, band=list(ev["band"]))   # cópia: order_adjust mexe nela
    elif t == "order_adjust":
        o = b.pending[ev["order_id"]]
        if ev["kind"] == "dividend":
            o["band"] = [o["band"][0] - ev["value"], o["band"][1] - ev["value"]]
            o["stop"] -= ev["value"]
            o["target"] -= ev["value"]
        else:  # split: razão novo/antigo
            o["band"] = [o["band"][0] / ev["value"], o["band"][1] / ev["value"]]
            o["stop"] /= ev["value"]
            o["target"] /= ev["value"]
    elif t == "order_cancel":
        b.pending.pop(ev["order_id"], None)
    elif t == "skip":
        o = b.pending.pop(ev["order_id"])
        b.skipped.append({"order_id": ev["order_id"], "ticket_id": o.get("ticket_id"), "date": ev["date"],
                          "kind": ev["kind"], "reason": ev["reason"]})
    elif t == "entry":
        o = b.pending.pop(ev["order_id"])
        b.cash -= ev["qty"] * ev["price"] + ev["cost"]
        b.positions[ev["pos_id"]] = Position(
            pos_id=ev["pos_id"], order_id=ev["order_id"], ticket_id=o.get("ticket_id"), symbol=o["symbol"],
            cls=o["cls"], sector=o.get("sector"), issuer=o.get("issuer"), setup=o["setup"], p=o["p"],
            entry_date=ev["date"], entry=ev["price"], qty=ev["qty"], stop=o["stop"], initial_stop=o["stop"],
            target=o["target"], cost_rate=ev["cost_rate"], entry_cost=ev["cost"], time_stop_date=ev["time_stop_date"],
            r_money=ev["r_money"], risk_money=ev["risk_money"], last_close=ev["price"], stop_set=o["date"])
    elif t == "split":
        p = b.positions[ev["pos_id"]]
        r = ev["ratio"]
        p.qty *= r
        for f in ("entry", "stop", "initial_stop", "target"):
            setattr(p, f, getattr(p, f) / r)
        if p.last_close:
            p.last_close /= r
        if p.pending_stop:
            p.pending_stop = [p.pending_stop[0], p.pending_stop[1] / r, p.pending_stop[2]]
        p.splits.append([ev["date"], r])
        p.frozen = False
    elif t == "dividend":
        p = b.positions[ev["pos_id"]]
        d = ev["per_share"]
        ex = ev.get("ex_date", ev["date"])
        b.cash += ev["amount"]
        p.dividends += ev["amount"]
        p.div_dates.append(ex)
        p.target -= d                       # o alvo nunca muda: foi escrito com provento
        # Stop e stop pendente só descem se foram escritos antes da data-ex (em preço com provento). Um stop
        # elevado depois da data-ex já olhou preço ex e não pode ser rebaixado por um provento que chegou atrasado.
        if p.stop_set < ex:
            p.stop -= d
        if p.pending_stop and p.pending_stop[2] < ex:
            p.pending_stop = [p.pending_stop[0], p.pending_stop[1] - d, p.pending_stop[2]]
        if not ev.get("late") and p.last_close is not None:
            # Na data-ex o último fechamento é com provento; sem isso uma posição congelada contaria o provento 2×.
            # Num provento atrasado, o último fechamento já é ex.
            p.last_close = max(0.0, p.last_close - d)
    elif t == "stop_raise":
        b.positions[ev["pos_id"]].pending_stop = [ev["exec_date"], ev["new_stop"], ev["date"]]
    elif t == "stop_apply":
        p = b.positions[ev["pos_id"]]
        if ev["new_stop"] != p.stop:
            p.stop, p.stop_set = ev["new_stop"], p.pending_stop[2]
        p.pending_stop = None
    elif t == "unfreeze":
        b.positions[ev["pos_id"]].frozen = False
    elif t == "sell_order":
        b.positions[ev["pos_id"]].sell_on = ev["exec_date"]
    elif t == "exit":
        p = b.positions.pop(ev["pos_id"])
        b.cash += ev["qty"] * ev["price"] - ev["cost"]
        b.closed.append({k: ev[k] for k in ("pos_id", "date", "kind", "price", "pnl", "r_trade", "r_nominal")}
                        | {"symbol": p.symbol, "setup": p.setup, "p": p.p, "ticket_id": p.ticket_id,
                           "entry_date": p.entry_date, "entry": p.entry, "outcome": 1 if ev["kind"] == "target" else 0,
                           "qty": p.qty, "risk_money": p.risk_money, "r_money": p.r_money,
                           "div_dates": list(p.div_dates), "late_dividends": 0.0, "splits": list(p.splits)})
    elif t == "dividend_closed":
        # Provento que o Yahoo publicou depois de a posição fechar: o dono na data-ex recebe mesmo assim.
        c = next(x for x in b.closed if x["pos_id"] == ev["pos_id"])
        b.cash += ev["amount"]
        c["late_dividends"] += ev["amount"]
        c["div_dates"].append(ev["ex_date"])
    elif t == "cdi":
        b.cash += ev["amount"]
    elif t == "mark":
        b.nav, b.nav_unit, b.peak_nav_unit = ev["nav"], ev["nav_unit"], ev["peak_nav_unit"]
        b.kill_peak = ev["kill_peak_nav_unit"]
        b.last_date = ev["date"]
        for pid, c in ev["closes"].items():
            b.positions[pid].last_close = c
    elif t == "kill_switch":
        b.killed = True
    elif t == "kill_reset":
        b.killed = False
        b.kill_peak = b.nav_unit            # senão o kill switch dispara de novo no pregão seguinte
    elif t == "data_alert":
        if ev.get("kind") == "suspect_split" and ev.get("pos_id") in b.positions:
            b.positions[ev["pos_id"]].frozen = True
    else:
        raise StateError(f"tipo de evento desconhecido: {t}")


def replay(events: list[dict]) -> State:
    st = State()
    for ev in events:
        apply(st, ev)
    return st


def open_risk(b: Book) -> float:
    """Risco aberto (Seção 5): Σ max(0, (entrada real − stop atual) × quantidade − proventos recebidos).

    O provento baixa o stop, mas já está no caixa: a perda até o stop não muda.
    """
    return sum(max(0.0, (p.entry - p.stop) * p.qty - p.dividends) for p in b.positions.values())


def summary(b: Book) -> dict:
    return {
        "book": b.book, "trader": b.trader, "market": b.market, "currency": b.currency, "kind": b.kind,
        "start": b.start, "last_date": b.last_date, "nav": round(b.nav, 2), "cash": round(b.cash, 2),
        "units": round(b.units, 6), "nav_unit": round(b.nav_unit, 6), "peak_nav_unit": round(b.peak_nav_unit, 6),
        "drawdown_pct": round((b.nav_unit / b.peak_nav_unit - 1) * 100, 2), "contributed": round(b.contributed, 2),
        "killed": b.killed, "open_risk": round(open_risk(b), 2),
        "positions": [{"pos_id": p.pos_id, "symbol": p.symbol, "setup": p.setup, "qty": p.qty, "entry": p.entry,
                       "entry_date": p.entry_date, "stop": round(p.stop, 4), "target": round(p.target, 4),
                       "time_stop_date": p.time_stop_date, "last_close": p.last_close,
                       "dividends": round(p.dividends, 2), "sell_on": p.sell_on, "pending_stop": p.pending_stop,
                       "frozen": p.frozen} for p in b.positions.values()],
        "pending_orders": [{"order_id": o["order_id"], "symbol": o["symbol"], "entry_date": o["entry_date"]}
                           for o in b.pending.values()],
        "closed_trades": len(b.closed), "skipped": len(b.skipped),
    }
