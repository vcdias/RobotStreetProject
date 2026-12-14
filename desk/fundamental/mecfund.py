"""MEC-FUND: o book mecânico pareado do Fundamental v2 (plano aprovado, Seções 3, 4 e 7; decisão 13).

Um book por mercado (MEC-FUND-BR, MEC-FUND-US), com o capital, os aportes e o caixa dos books compartilhados
(R$ 5.000 + R$ 500/mês a 100% do CDI; US$ 500 + US$ 100/mês sem rendimento). Todo mês, no screen do último pregão,
sorteia nomes do pacote de cada pool (os 50 maiores scores com o teto setorial; na B3, o pool todo) na proporção de
estilos do mês. Até os traders entrarem, 50/50 entre W e C. Depois, a proporção admitida pelo book compartilhado.

Regras (†: parâmetro inicial, ajustável por hotfix):
- Sorteio com semente fixa: sha256("ciclo|book|pool|ativo"), o menor primeiro. Reproduzível e auditável.
- Quantos sorteios: até 8 no primeiro ciclo (4 W + 4 C, como o ciclo de montagem do Mês 1). Nos seguintes, com
  traders, o número de entradas do book compartilhado no mês; antes deles, o parâmetro `draws`: "vagas" (toda
  vaga livre, até 8, como o regime normal; decisão 22 do Vitor) ou um número fixo (2 = 1 W + 1 C).
  Caixa e vagas limitam a execução.
- Entrada na abertura do pregão seguinte ao screen, com peso de 1/10† do patrimônio. Se o caixa não cobre o peso
  inteiro, compra o que o caixa cobre, desde que seja pelo menos metade† do peso; senão, não compra.
- Limites: 12 posições; setor até 30% do patrimônio na entrada; trim automático quando uma posição passa de 20%†,
  vendendo de volta a 15% na abertura seguinte.
- Saída: no fechamento do 252º† pregão (o pregão de entrada é o 1º), o mesmo horizonte da base rate. Sem kill
  criteria (não há ticket) e sem stop. Ativo que fica 5† pregões sem negociar sai pelo último fechamento.
- Queda de 25%† da cota desde o pico: aviso de revisão com o Vitor, sem venda (o baseline roda sempre).
- Proventos brutos (decisão 16) entram no caixa na data-ex; desdobramentos ajustam a quantidade.
- Custos por lado do v1.2 (função importada só para leitura), pela liquidez do universo do mês.

Ledger próprio (`ledger/fundamental.jsonl`, cadeia de hash própria, com a mesma classe do v1.2, que é só
leitura/escrita do arquivo indicado). O estado nunca é salvo: é sempre `replay(ledger)`.
"""
from __future__ import annotations

import csv
import hashlib
import math
import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from .. import calendars
from ..base_rates import cost_per_side          # v1.2, só leitura
from ..config import CACHE_DB, LEDGER_DIR, LOCAL_DIR
from ..ledger import Ledger, LedgerError        # v1.2, só leitura (a classe escreve só no caminho indicado)

LEDGER_PATH = LEDGER_DIR / "fundamental.jsonl"
LIVE_DB = LOCAL_DIR / "fundamental" / "live_prices.sqlite"

BOOKS = {   # book: (mercado, moeda, capital inicial, aporte mensal)
    "MEC-FUND-BR": ("BR", "BRL", 5000.0, 500.0),
    "MEC-FUND-US": ("US", "USD", 500.0, 100.0),
    "FUND-BR": ("BR", "BRL", 5000.0, 500.0),       # books compartilhados dos traders (decisão 24): mesmo motor
    "FUND-US": ("US", "USD", 500.0, 100.0),
}
MEC_BOOKS = ("MEC-FUND-BR", "MEC-FUND-US")
FUND_BOOKS = ("FUND-BR", "FUND-US")
AUTHOR_TRIM = 0.5    # TRIM do autor no ciclo: vende metade da posição (parâmetro inicial)
PARAMS = {
    "weight": 0.10, "min_fill": 0.5, "max_positions": 12, "pos_cap": 0.15, "trim_at": 0.20, "sector_cap": 0.30,
    "horizon": 252, "first_draws": 8, "draws": "vagas", "no_trade_days": 5, "review_dd": 0.25,
}
POOLS = ("W", "C")
LATE_DIV_DAYS = 45   # como no v1.2: janela para proventos que o Yahoo publica dias depois da data-ex
JUMP = 3.0      # fechamento contra fechamento acima de 3× (ou abaixo de 1/3) sem evento: alerta de dado


def _r6(x: float) -> float:
    return round(x, 6)


def _round_qty(market: str, q: float) -> float:
    if market == "BR":
        return float(math.floor(q + 1e-9))            # fracionário da B3: 1 ação
    return math.floor(q * 1e4 + 1e-9) / 1e4            # fracionárias nos EUA


def _half_split(x: float, seed: str) -> int:
    """Arredonda; meia vaga exata (0,5; 1,5…) vai para cima ou para baixo pelo hash da semente, não pela regra
    do arredondamento bancário do Python (que mandava 0,5 sempre para C e 1,5 sempre para W)."""
    lo = math.floor(x + 1e-9)
    if abs(x - lo - 0.5) < 1e-9:
        return lo + (int(hashlib.sha256(seed.encode()).hexdigest(), 16) & 1)
    return int(round(x))


def lottery(cycle: str, book: str, pool: str, symbol: str) -> str:
    return hashlib.sha256(f"{cycle}|{book}|{pool}|{symbol}".encode()).hexdigest()


# ============================================================================ estado
@dataclass
class Pos:
    pos_id: str
    symbol: str
    pool: str
    sector: str
    entry_date: str
    entry: float
    qty: float
    cost_rate: float
    entry_cost: float
    exit_date: str               # pregão em cujo fechamento sai por tempo
    dividends: float = 0.0
    last_close: float | None = None
    no_bar: int = 0              # pregões seguidos sem negociar
    trim_on: str | None = None   # trim pendente: executa na abertura deste pregão
    trimmed: float = 0.0         # resultado já realizado nos trims (venda − custo de entrada das ações vendidas)
    div_dates: list = field(default_factory=list)   # datas-ex já creditadas (evita crédito duplo dos atrasados)
    splits: list = field(default_factory=list)
    meta: dict = field(default_factory=dict)        # books FUND: tickets, autores, p_cons, kill criteria, alvo
    sell_on: list | None = None                     # books FUND: [pregão, fração, motivo] da venda decidida


@dataclass
class Book:
    book: str
    market: str
    currency: str
    capital: float
    monthly: float
    params: dict
    start: str
    cash: float
    units: float
    nav: float
    nav_unit: float = 1.0
    peak_nav_unit: float = 1.0
    last_date: str | None = None
    review: bool = False
    contributed: float = 0.0
    positions: dict = field(default_factory=dict)
    pending: dict = field(default_factory=dict)
    closed: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    cycles: list = field(default_factory=list)
    kind: str = "mec"                               # "mec" (MEC-FUND) ou "fund" (book compartilhado dos traders)


@dataclass
class State:
    books: dict = field(default_factory=dict)
    last_seq: int = 0


class StateError(RuntimeError):
    pass


def apply(st: State, ev: dict) -> None:
    t = ev["type"]
    st.last_seq = ev.get("seq", st.last_seq)
    if t == "book_open":
        if ev["book"] in st.books:
            raise StateError(f"book {ev['book']} já aberto")
        st.books[ev["book"]] = Book(book=ev["book"], market=ev["market"], currency=ev["currency"],
                                    capital=ev["capital"], monthly=ev["monthly"], params=ev["params"],
                                    start=ev["date"], cash=ev["capital"], units=ev["capital"], nav=ev["capital"],
                                    kind=ev.get("kind", "mec"))
        return
    if t.startswith(("monthly_", "watch_", "score_")):
        return     # ciclo mensal dos traders (blind.py) e vigilância de balanços (watch.py): não mudam os books
    b: Book = st.books[ev["book"]]
    if t == "cycle":
        b.cycles.append({k: ev[k] for k in ("cycle", "date", "packet", "packet_sha256", "mix", "draws")})
    elif t == "order":
        b.pending[ev["order_id"]] = dict(ev)
    elif t == "skip":
        o = b.pending.pop(ev["order_id"])
        b.skipped.append({"order_id": ev["order_id"], "symbol": o["symbol"], "pool": o["pool"], "date": ev["date"],
                          "reason": ev["reason"]})
    elif t == "entry":
        o = b.pending.pop(ev["order_id"])
        b.cash -= ev["qty"] * ev["price"] + ev["cost"]
        b.positions[ev["pos_id"]] = Pos(pos_id=ev["pos_id"], symbol=o["symbol"], pool=o["pool"], sector=o["sector"],
                                        entry_date=ev["date"], entry=ev["price"], qty=ev["qty"],
                                        cost_rate=ev["cost_rate"], entry_cost=ev["cost"],
                                        exit_date=ev["exit_date"], last_close=ev["price"], meta=dict(o.get("meta") or {}))
    elif t == "split":
        p = b.positions[ev["pos_id"]]
        p.splits.append([ev.get("split_date", ev["date"]), ev["ratio"]])
        p.qty *= ev["ratio"]
        p.entry /= ev["ratio"]
        if p.last_close and not ev.get("late"):   # atrasado: o último fechamento marcado já é o pós-desdobramento
            p.last_close /= ev["ratio"]
    elif t == "dividend":
        p = b.positions[ev["pos_id"]]
        b.cash += ev["amount"]
        p.dividends += ev["amount"]
        p.div_dates.append(ev.get("ex_date", ev["date"]))
        if p.last_close is not None and not ev.get("late"):   # o fechamento anterior é com provento; o de hoje, ex
            p.last_close = max(0.0, p.last_close - ev["per_share"])
    elif t == "dividend_closed":
        c = next(c for c in b.closed if c["pos_id"] == ev["pos_id"])
        b.cash += ev["amount"]
        c["div_dates"].append(ev["ex_date"])
        c["pnl"] += ev["amount"]
    elif t == "cdi":
        b.cash += ev["amount"]
    elif t == "contribution":
        b.cash += ev["amount"]
        b.units += ev["units"]
        b.contributed += ev["amount"]
    elif t == "trim_order":
        b.positions[ev["pos_id"]].trim_on = ev["exec_date"]
    elif t == "trim_cancel":
        b.positions[ev["pos_id"]].trim_on = None
    elif t == "trim":
        p = b.positions[ev["pos_id"]]
        b.cash += ev["qty"] * ev["price"] - ev["cost"]
        p.qty -= ev["qty"]
        p.trimmed += ev["qty"] * (ev["price"] - p.entry) - ev["cost"]
        if ev.get("kind", "trim") == "trim":
            p.trim_on = None
        else:                                        # TRIM do autor
            p.sell_on = None
    elif t == "sell_order":
        p = b.positions[ev["pos_id"]]
        if p.sell_on:
            raise StateError(f"{ev['pos_id']} já tem venda marcada para {p.sell_on[0]}")
        p.sell_on = [ev["exec_date"], ev["fraction"], ev["kind"]]
        if ev.get("exit_authors"):      # quem vendeu a própria parte deixa de ser autor do resto da posição
            p.meta = {**p.meta, "authors": [a for a in p.meta.get("authors", []) if a not in ev["exit_authors"]]}
    elif t == "sell_cancel":
        b.positions[ev["pos_id"]].sell_on = None
    elif t == "exit":
        p = b.positions.pop(ev["pos_id"])
        b.cash += ev["qty"] * ev["price"] - ev["cost"]
        b.closed.append({"pos_id": p.pos_id, "symbol": p.symbol, "pool": p.pool, "entry_date": p.entry_date,
                         "date": ev["date"], "kind": ev["kind"], "pnl": ev["pnl"], "qty": ev["qty"],
                         "div_dates": list(p.div_dates), "splits": list(p.splits),
                         **({"meta": p.meta} if p.meta else {})})
    elif t == "no_bar":
        b.positions[ev["pos_id"]].no_bar = ev["count"]
    elif t == "mark":
        b.nav, b.nav_unit, b.peak_nav_unit, b.last_date = ev["nav"], ev["nav_unit"], ev["peak_nav_unit"], ev["date"]
        for pid, c in ev["closes"].items():
            b.positions[pid].last_close = c
            b.positions[pid].no_bar = ev["no_bar"].get(pid, 0)
    elif t == "review":
        b.review = True
    elif t == "review_reset":
        b.review = False
        b.peak_nav_unit = b.nav_unit
    elif t == "data_alert":
        pass
    else:
        raise StateError(f"tipo de evento desconhecido: {t}")


def replay(events: list[dict]) -> State:
    st = State()
    for ev in events:
        apply(st, ev)
    return st


# ============================================================================ preços
class Feed:
    """Preço como negociado e eventos, para o motor. `con` tem as tabelas bars, events (Yahoo) e cdi.

    - B3: barras do COTAHIST (sem ajuste).
    - EUA: barras do Yahoo, ajustadas por desdobramento; o ajuste posterior à data é desfeito (como no v1.2).
    - Proventos e desdobramentos do Yahoo, também levados à escala da data.
    """

    def __init__(self, con: sqlite3.Connection, cdi_con: sqlite3.Connection | None = None):
        self.con, self.cdi_con = con, cdi_con or con
        self._splits: dict[str, list[tuple[str, float]]] = {}

    def _later(self, symbol: str, d: str) -> float:
        if symbol not in self._splits:
            self._splits[symbol] = [(x, float(v)) for x, v in self.con.execute(
                "SELECT date, value FROM events WHERE source = 'yahoo' AND symbol = ? AND kind = 'split'", (symbol,))]
        return math.prod(r for x, r in self._splits[symbol] if x > d and r > 0)

    def bar(self, market: str, symbol: str, d: date) -> tuple[float, float] | None:
        """(abertura, fechamento) do pregão, ou None."""
        src = "b3" if market == "BR" else "yahoo"
        r = self.con.execute("SELECT open, close FROM bars WHERE source = ? AND symbol = ? AND date = ?",
                             (src, symbol, d.isoformat())).fetchone()
        if r is None or r[1] is None or r[1] <= 0:
            return None
        k = self._later(symbol, d.isoformat()) if market == "US" else 1.0
        return (r[0] or r[1]) * k, r[1] * k

    def split(self, symbol: str, d: date) -> float | None:
        r = self.con.execute("SELECT value FROM events WHERE source = 'yahoo' AND symbol = ? AND date = ? "
                             "AND kind = 'split'", (symbol, d.isoformat())).fetchone()
        return float(r[0]) if r and r[0] else None

    def dividend(self, symbol: str, d: date) -> float:
        r = self.con.execute("SELECT SUM(value) FROM events WHERE source = 'yahoo' AND symbol = ? AND date = ? "
                             "AND kind = 'dividend'", (symbol, d.isoformat())).fetchone()
        return float(r[0]) * self._later(symbol, d.isoformat()) if r and r[0] else 0.0

    def splits_between(self, symbol: str, start: date, end: date) -> list[tuple[str, float]]:
        """Desdobramentos com start ≤ data < end (razão do evento, sem reescala)."""
        return [(x, float(v)) for x, v in self.con.execute(
            "SELECT date, value FROM events WHERE source = 'yahoo' AND symbol = ? AND kind = 'split' "
            "AND date >= ? AND date < ? ORDER BY date", (symbol, start.isoformat(), end.isoformat())) if v]

    def dividends_between(self, symbol: str, start: date, end: date) -> list[tuple[str, float]]:
        """Proventos com start ≤ data-ex < end, na escala da data-ex."""
        return [(x, float(v) * self._later(symbol, x)) for x, v in self.con.execute(
            "SELECT date, SUM(value) FROM events WHERE source = 'yahoo' AND symbol = ? AND kind = 'dividend' "
            "AND date >= ? AND date < ? GROUP BY date ORDER BY date", (symbol, start.isoformat(), end.isoformat()))]

    def cdi_rates(self, start: date, end: date) -> list[tuple[str, float]]:
        return [(x, float(v)) for x, v in self.cdi_con.execute(
            "SELECT date, rate_pct_day FROM cdi WHERE date >= ? AND date < ? ORDER BY date",
            (start.isoformat(), end.isoformat()))]

    def has_session(self, market: str, d: date) -> bool:
        if market == "BR":
            return self.con.execute("SELECT COUNT(*) FROM bars WHERE source = 'b3' AND date = ?",
                                    (d.isoformat(),)).fetchone()[0] >= 50
        return self.con.execute("SELECT 1 FROM bars WHERE source = 'yahoo' AND symbol = 'SPY' AND date = ?",
                                (d.isoformat(),)).fetchone() is not None


_LIVE_SCHEMA = """
CREATE TABLE IF NOT EXISTS bars (source TEXT, symbol TEXT, date TEXT, open REAL, high REAL, low REAL, close REAL,
    adjclose REAL, volume REAL, PRIMARY KEY (source, symbol, date)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS events (source TEXT, symbol TEXT, date TEXT, kind TEXT, value REAL,
    PRIMARY KEY (source, symbol, date, kind)) WITHOUT ROWID;
"""


def live_feed() -> Feed:
    """Feed do dia a dia: B3 e CDI do cache do v1.2 (só leitura, a rotina diária do v1.2 o atualiza); barras dos
    EUA e eventos do Yahoo do banco próprio do MEC-FUND (`sync`)."""
    LIVE_DB.parent.mkdir(parents=True, exist_ok=True)
    w = sqlite3.connect(LIVE_DB)
    w.executescript(_LIVE_SCHEMA)
    w.close()
    con = sqlite3.connect(f"file:{LIVE_DB.as_posix()}?mode=ro", uri=True)
    con.execute(f"ATTACH DATABASE 'file:{CACHE_DB.as_posix()}?mode=ro' AS v12")
    # Views temporárias sombreiam os nomes de main: `bars` junta a B3 do v1.2 com os EUA do banco próprio.
    con.executescript("""
        CREATE TEMP VIEW bars AS
            SELECT source, symbol, date, open, close FROM v12.bars WHERE source = 'b3'
            UNION ALL SELECT source, symbol, date, open, close FROM main.bars WHERE source = 'yahoo';
        CREATE TEMP VIEW cdi AS SELECT date, rate_pct_day FROM v12.cdi;
    """)
    return Feed(con)


def sync_b3_cdi(st, upto: date | None = None) -> dict:
    """Baixa os pregões da B3 (COTAHIST) e o CDI que faltam no cache, desde o pregão seguinte ao último
    processado pelos books BR (ou o início deles). Assim o MEC-FUND-BR e o FUND-BR não dependem de a rotina do
    v1.2 ter rodado antes. Usa a mesma função do v1.2 (`desk.feed.sync_for`, só leitura do código), que pula os dias
    já presentes e grava com INSERT OR REPLACE: rodar as duas rotinas em qualquer ordem dá o mesmo cache."""
    from ..feed import sync_for                     # v1.2, só leitura
    from ..universe import last_closed_session      # v1.2, só leitura
    br = [b for b in st.books.values() if b.market == "BR"]
    if not br:
        return {"skipped": "nenhum book BR"}
    upto = upto or last_closed_session("BR")
    start = min(date.fromisoformat(b.last_date) + timedelta(days=1) if b.last_date else date.fromisoformat(b.start)
                for b in br)
    if start > upto:
        return {"b3_days": [], "cdi": None, "errors": []}
    log = sync_for("BR", start, upto, set())
    return {k: log.get(k) for k in ("b3_days", "cdi", "errors")}


def sync(symbols: set[str], market: str, start: date = date(2020, 1, 1)) -> dict:
    """Série inteira do Yahoo (barras nos EUA; eventos nos dois mercados) de cada ativo do book, trocando a que
    havia: o Yahoo reajusta o histórico a cada desdobramento, então a série é sempre baixada inteira."""
    from ..yahoo import fetch
    LIVE_DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(LIVE_DB, timeout=60)
    con.executescript(_LIVE_SCHEMA)
    errors, warnings = {}, {}
    for s in sorted(symbols | ({"SPY"} if market == "US" else set())):
        try:
            data = fetch(s, market, start)
        except Exception as e:
            errors[s] = f"{type(e).__name__}: {str(e)[:80]}"
            continue
        if data.get("warnings"):        # data do evento que não bate com barra: conferir a data-ex (só aviso)
            warnings[s] = list(data["warnings"])
        con.execute("DELETE FROM events WHERE source = 'yahoo' AND symbol = ?", (s,))
        con.executemany("INSERT OR REPLACE INTO events VALUES ('yahoo', :symbol, :date, :kind, :value)",
                        [dict(e, symbol=s) for e in data["events"]])
        if market == "US":
            con.execute("DELETE FROM bars WHERE source = 'yahoo' AND symbol = ?", (s,))
            con.executemany("INSERT OR REPLACE INTO bars VALUES ('yahoo', :symbol, :date, :open, :high, :low, :close, "
                            ":adjclose, :volume)", [dict(b, symbol=s) for b in data["bars"]])
        con.commit()
    con.close()
    return {"ativos": len(symbols), "erros": errors, "avisos": warnings}


def sync_gate(st: State, market: str, errors: dict[str, str]) -> dict:
    """Decide se a rotina diária processa o mercado apesar de falhas do Yahoo em alguns ativos.

    Falha num ativo só trava o mercado se ele estiver vivo: posição aberta que negociou no último pregão marcado,
    ordem pendente ou o SPY (calendário dos EUA). Não travam (viram alerta): ativo que só está na lista por
    proventos atrasados de posição já fechada, e posição aberta que já está há ≥1 pregão sem barra no feed (papel
    deslistado ou suspenso). Assim a regra dos 5 pregões sem negociação pode disparar em vez de o mercado inteiro
    parar. Não muda regra de negociação: só a ordem em que a rotina espera ou segue."""
    books = [b for b in st.books.values() if b.market == market]
    open_pos: dict[str, list[Pos]] = {}
    for b in books:
        for p in b.positions.values():
            open_pos.setdefault(p.symbol, []).append(p)
    pending = {o["symbol"] for b in books for o in b.pending.values()}
    blocking, alerts = {}, []
    for sym, err in sorted(errors.items()):
        if sym in pending or (market == "US" and sym == "SPY"):
            blocking[sym] = err
        elif sym in open_pos:
            if all(p.no_bar >= 1 for p in open_pos[sym]):
                alerts.append({"symbol": sym, "kind": "yahoo_sem_dado", "error": err,
                               "no_bar": max(p.no_bar for p in open_pos[sym]),
                               "note": "posição aberta sem barra no feed e Yahoo falhou: segue para a regra dos "
                                       f"{books[0].params.get('no_trade_days', PARAMS['no_trade_days'])} pregões "
                                       "sem negociação"})
            else:
                blocking[sym] = err
        else:
            alerts.append({"symbol": sym, "kind": "yahoo_sem_dado", "error": err,
                           "note": "só posição fechada (proventos atrasados): não trava o mercado"})
    return {"proceed": not blocking, "blocking": blocking, "alerts": alerts}


# ============================================================================ ciclo mensal (plano)
def adtv(market: str, as_of: date, hist: bool = False) -> dict[str, float]:
    """ADTV de 20 pregões do universo do v1.2 do mês (o mesmo arquivo que o screen usou), para o custo."""
    from .screens import universe_file
    with open(universe_file(market, as_of, hist), encoding="utf-8") as fh:
        return {r["symbol"]: float(r["adtv20"] or 0) for r in csv.DictReader(fh)}


def read_packet(path: Path) -> tuple[list[dict], str]:
    raw = Path(path).read_bytes()
    rows = list(csv.DictReader(raw.decode("utf-8").splitlines()))
    return rows, hashlib.sha256(raw).hexdigest()


def _true(v) -> bool:
    return str(v).strip().lower() in ("1", "true")


def plan(st: State, book: str, packet: Path, as_of: date, adtv: dict[str, float],
         mix: dict[str, float] | None = None, n: int | None = None, cycle_date: date | None = None) -> list[dict]:
    """Eventos do ciclo do mês: o registro do ciclo e as ordens sorteadas. Não grava nada.

    `as_of`: o pregão do screen. `adtv`: liquidez média de 20 pregões de cada ativo (universo do mês), para o
    custo. `mix`: proporção de estilos (padrão 50/50 até os traders entrarem). `n`: quantos sorteios (com traders,
    o número de entradas que o book compartilhado admitiu no mês); sem `n`, vale o parâmetro `draws` do book.
    `cycle_date`: o dia do ciclo (com traders, o domingo do ciclo deles; padrão: `as_of`). Identifica o ciclo
    (decisão 23) e a entrada é no pregão seguinte a ele."""
    b = st.books[book]
    prm = b.params
    cycle_date = cycle_date or as_of
    if cycle_date < as_of:
        raise LedgerError(f"ciclo em {cycle_date} antes do screen de {as_of}")
    # O ciclo de dezembro de 2026, gravado antes da decisão 23, tem o id pelo mês; os seguintes, pela data.
    cycle = f"{book}-{cycle_date.isoformat()}"
    if any(c["cycle"] == cycle for c in b.cycles):
        raise LedgerError(f"ciclo {cycle} já registrado")
    if b.last_date is not None and b.last_date < as_of.isoformat():
        raise LedgerError(f"book marcado só até {b.last_date}: processe os pregões até {as_of} antes do ciclo")
    rows, sha = read_packet(packet)
    if any(c["packet_sha256"] == sha for c in b.cycles):
        raise LedgerError("este pacote já foi sorteado num ciclo anterior")
    entry = calendars.next_session(b.market, cycle_date + timedelta(days=1), include_today=True)
    if b.last_date is not None and b.last_date >= entry.isoformat():
        raise LedgerError(f"o pregão de entrada {entry} já foi processado")
    mix = mix or {"W": 0.5, "C": 0.5}
    slots = prm["max_positions"] - len(b.positions) - len(b.pending)
    if n is None:
        if not b.cycles:
            n = prm["first_draws"]
        elif prm["draws"] == "vagas":           # regime normal: toda vaga livre, até o mesmo teto do Mês 1
            n = max(0, min(slots, prm["first_draws"]))
        else:
            n = int(prm["draws"])
    quota = {"W": _half_split(n * mix["W"], f"{book}|{(cycle_date or as_of).isoformat()}")}
    quota["C"] = n - quota["W"]
    held = {p.symbol for p in b.positions.values()} | {o["symbol"] for o in b.pending.values()}
    eq = b.nav or b.capital
    sec_w: dict[str, float] = {}
    for p in b.positions.values():
        sec_w[p.sector] = sec_w.get(p.sector, 0.0) + p.qty * (p.last_close or p.entry) / eq
    picks: dict[str, list] = {}
    log = []
    for pool in POOLS:
        col = f"pacote_{pool.lower()}"
        cands = sorted((lottery(cycle, book, pool, r["symbol"]), r) for r in rows
                       if _true(r.get(col)) and r.get("status") == "ok")
        picks[pool] = cands
    chosen: list[tuple[str, dict, str]] = []
    taken = {"W": 0, "C": 0}
    idx = {"W": 0, "C": 0}
    if slots < n:
        log.append({"reason": f"{max(slots, 0)} vaga(s) para {n} sorteios ({prm['max_positions']} posições)"})
    # Alterna W e C para que, se faltarem vagas, a proporção se mantenha.
    while len(chosen) < n and slots > 0 and any(taken[p] < quota[p] and idx[p] < len(picks[p]) for p in POOLS):
        for pool in POOLS:
            if taken[pool] >= quota[pool]:
                continue
            while idx[pool] < len(picks[pool]) and slots > 0:
                h, r = picks[pool][idx[pool]]
                idx[pool] += 1
                sym, sec = r["symbol"], r.get("sector") or ""
                if sym in held:
                    log.append({"pool": pool, "symbol": sym, "reason": "já no book ou sorteado no outro pool"})
                    continue
                if sec and sec_w.get(sec, 0.0) + prm["weight"] > prm["sector_cap"] + 1e-9:
                    log.append({"pool": pool, "symbol": sym, "reason": f"setor {sec} passaria de {prm['sector_cap']:.0%}"})
                    continue
                chosen.append((pool, r, h))
                held.add(sym)
                slots -= 1
                taken[pool] += 1
                if sec:
                    sec_w[sec] = sec_w.get(sec, 0.0) + prm["weight"]
                break
    evs = [{"type": "cycle", "book": book, "date": as_of.isoformat(), "cycle": cycle, "cycle_date": cycle_date.isoformat(),
            "packet": str(packet),
            "packet_sha256": sha, "mix": mix, "draws": quota, "entry_date": entry.isoformat(),
            "chosen": [r["symbol"] for _, r, _ in chosen], "log": log}]
    for k, (pool, r, h) in enumerate(chosen, 1):
        sym = r["symbol"]
        evs.append({"type": "order", "book": book, "date": as_of.isoformat(), "order_id": f"{cycle}-{k}-{sym}",
                    "cycle": cycle, "symbol": sym, "pool": pool, "sector": r.get("sector") or "",
                    "lottery": h, "entry_date": entry.isoformat(),
                    "cost_rate": cost_per_side(b.market, adtv.get(sym, 0.0)),
                    "score": r.get(f"score_{pool.lower()}")})
    return evs


# ============================================================================ pregão
class _Session:
    def __init__(self, st: State, b: Book, d: date, feed: Feed):
        self.st, self.b, self.d, self.ds, self.feed = st, b, d, d.isoformat(), feed
        self.events: list[dict] = []
        self.bars: dict[str, tuple | None] = {}
        self.cdi_amount = 0.0

    def emit(self, e: dict) -> dict:
        e = {"type": e.pop("type"), "date": self.ds, "book": self.b.book, **e}
        apply(self.st, e)
        self.events.append(e)
        return e

    def bar(self, sym):
        if sym not in self.bars:
            self.bars[sym] = self.feed.bar(self.b.market, sym, self.d)
        return self.bars[sym]

    def sell(self, p: Pos, kind: str, price: float, qty: float | None = None) -> None:
        q = p.qty if qty is None else qty
        cost = q * price * p.cost_rate
        if qty is not None and qty < p.qty:
            self.emit({"type": "trim", "pos_id": p.pos_id, "symbol": p.symbol, "price": _r6(price), "qty": q,
                       "cost": _r6(cost), **({} if kind == "trim" else {"kind": kind})})
            return
        pnl = p.qty * (price - p.entry) - p.entry_cost - cost + p.dividends + p.trimmed
        self.emit({"type": "exit", "pos_id": p.pos_id, "symbol": p.symbol, "kind": kind, "price": _r6(price),
                   "qty": q, "cost": _r6(cost), "pnl": _r6(pnl)})

    def cdi(self) -> None:
        b = self.b
        if b.market != "BR" or b.last_date is None or b.cash <= 0:
            return
        rates = self.feed.cdi_rates(date.fromisoformat(b.last_date), self.d)
        if not rates or rates[0][0] != b.last_date:
            raise LookupError(f"CDI de {b.last_date} ausente")
        f = math.prod(1 + r / 100 for _, r in rates)
        self.cdi_amount = b.cash * (f - 1)
        self.emit({"type": "cdi", "rates": rates, "base": _r6(b.cash), "amount": _r6(self.cdi_amount)})

    def contribution(self) -> None:
        b, d = self.b, self.d
        if b.last_date is None or self.ds <= b.start:
            return
        if d != calendars.first_session_of_month(b.market, d.year, d.month):
            return
        nav_unit = (b.nav + self.cdi_amount) / b.units    # cota de ontem + CDI do pernoite: não dilui ninguém
        self.emit({"type": "contribution", "amount": b.monthly, "nav_unit": _r6(nav_unit),
                   "units": b.monthly / nav_unit})

    def late_dividends(self) -> None:
        """Proventos que o Yahoo publicou depois da data-ex (como no v1.2). Posição aberta: crédito agora. Posição
        fechada depois da data-ex: crédito em caixa (quem tinha o papel na data-ex recebe). O valor vem na escala
        da data-ex; um desdobramento posterior já multiplicou a quantidade, então o valor por ação é dividido."""
        def after(splits, dx):
            return math.prod(r for sd, r in splits if sd > dx)
        b = self.b
        for p in list(b.positions.values()):
            start = date.fromisoformat(p.entry_date) + timedelta(days=1)
            for dx, dv in self.feed.dividends_between(p.symbol, start, self.d):
                if dx not in p.div_dates:
                    ps = dv / after(p.splits, dx)
                    self.emit({"type": "dividend", "pos_id": p.pos_id, "symbol": p.symbol, "per_share": _r6(ps),
                               "qty": p.qty, "amount": _r6(ps * p.qty), "ex_date": dx, "late": True})
        horizon = (self.d - timedelta(days=LATE_DIV_DAYS)).isoformat()
        for c in b.closed:
            if c["date"] < horizon:
                continue
            start = date.fromisoformat(c["entry_date"]) + timedelta(days=1)
            end = date.fromisoformat(c["date"]) + timedelta(days=1)    # data-ex no dia da saída: vendeu ex, recebe
            for dx, dv in self.feed.dividends_between(c["symbol"], start, min(end, self.d)):
                if dx not in c["div_dates"]:
                    ps = dv / after(c["splits"], dx)
                    self.emit({"type": "dividend_closed", "pos_id": c["pos_id"], "symbol": c["symbol"],
                               "per_share": _r6(ps), "qty": c["qty"], "amount": _r6(ps * c["qty"]), "ex_date": dx})

    def late_splits(self) -> None:
        """Desdobramentos que o Yahoo publicou depois da data (paralelo aos proventos atrasados): data entre a
        entrada (exclusive) e hoje (exclusive), ainda não aplicada à posição. Ajusta quantidade e preço de entrada;
        o último fechamento marcado já é o pós-desdobramento (barra como negociada), então não é reescalado."""
        between = getattr(self.feed, "splits_between", None)
        if between is None:
            return
        for p in list(self.b.positions.values()):
            done = {sd for sd, _ in p.splits}
            start = date.fromisoformat(p.entry_date) + timedelta(days=1)
            for sd, r in between(p.symbol, start, self.d):
                if sd not in done and r and r != 1:
                    self.emit({"type": "split", "pos_id": p.pos_id, "symbol": p.symbol, "ratio": r,
                               "split_date": sd, "late": True})

    def corporate(self) -> None:
        self.late_splits()          # antes dos proventos atrasados: a escala deles usa os desdobramentos aplicados
        self.late_dividends()
        for p in list(self.b.positions.values()):
            r = self.feed.split(p.symbol, self.d)
            if r and r != 1:
                self.emit({"type": "split", "pos_id": p.pos_id, "symbol": p.symbol, "ratio": r})
            dv = self.feed.dividend(p.symbol, self.d)
            if dv:
                self.emit({"type": "dividend", "pos_id": p.pos_id, "symbol": p.symbol, "per_share": _r6(dv),
                           "qty": p.qty, "amount": _r6(dv * p.qty)})

    def at_open(self) -> None:
        b, prm = self.b, self.b.params
        for p in list(b.positions.values()):
            bar = self.bar(p.symbol)
            if bar is None:
                if p.no_bar + 1 >= prm["no_trade_days"]:
                    self.sell(p, "sem_negociacao", p.last_close or p.entry)
                continue
            if p.sell_on and p.sell_on[0] <= self.ds:     # venda decidida (autor no ciclo, kill criterion)
                frac, kind = p.sell_on[1], p.sell_on[2]
                q = p.qty if frac >= 1 else _round_qty(b.market, p.qty * frac)
                if q >= p.qty:
                    self.sell(p, kind, bar[0])
                    continue
                if q > 0:
                    self.sell(p, kind, bar[0], q)
                else:                                     # fração menor que uma ação: nada a vender, a marca sai
                    self.emit({"type": "sell_cancel", "pos_id": p.pos_id, "symbol": p.symbol,
                               "note": f"fração {frac} de {p.qty} ações arredonda para zero"})
            if p.trim_on and p.trim_on <= self.ds:
                eq = self.equity_at_open()
                q = round(p.qty - _round_qty(b.market, prm["pos_cap"] * eq / bar[0]), 4)   # fica com até 15%
                if q > 0:
                    self.sell(p, "trim", bar[0], q)
                else:
                    self.emit({"type": "trim_cancel", "pos_id": p.pos_id, "symbol": p.symbol,
                               "note": f"já abaixo de {prm['pos_cap']:.0%} na abertura"})
        # entradas, na ordem do sorteio, todas pesadas pelo patrimônio da abertura antes das compras do dia
        eq = self.equity_at_open()
        orders = sorted((o for o in b.pending.values() if o["entry_date"] <= self.ds), key=lambda o: o["order_id"])
        for o in orders:
            def skip(reason, o=o, **x):
                self.emit({"type": "skip", "order_id": o["order_id"], "symbol": o["symbol"], "reason": reason, **x})
            if o["entry_date"] < self.ds:
                skip("pregão de entrada não processado a tempo")
                continue
            bar = self.bar(o["symbol"])
            if bar is None:
                skip("sem negociação no pregão de entrada")
                continue
            if any(p.symbol == o["symbol"] for p in b.positions.values()):
                skip("já há posição no ativo")
                continue
            if len(b.positions) >= prm["max_positions"]:
                skip(f"máximo de {prm['max_positions']} posições")
                continue
            op, c = bar[0], o["cost_rate"]
            sec = o.get("sector") or ""
            if sec:
                sw = sum(p.qty * self.px_open(p) for p in b.positions.values() if p.sector == sec) / eq
                if sw + prm["weight"] > prm["sector_cap"] + 1e-9:
                    skip(f"setor {sec} passaria de {prm['sector_cap']:.0%}", sector_weight=_r6(sw))
                    continue
            target = prm["weight"] * eq
            money = min(target, b.cash / (1 + c))
            if money < prm["min_fill"] * target:
                skip(f"caixa cobre {money / target:.0%} do peso (mínimo {prm['min_fill']:.0%})", cash=_r6(b.cash))
                continue
            qty = _round_qty(b.market, money / op)
            if qty <= 0:
                skip("quantidade zero após arredondamento")
                continue
            self.emit({"type": "entry", "order_id": o["order_id"], "pos_id": o["order_id"], "symbol": o["symbol"],
                       "price": _r6(op), "qty": qty, "cost_rate": c, "cost": _r6(qty * op * c), "equity": _r6(eq),
                       "weight": _r6(qty * op / eq),
                       "exit_date": calendars.add_sessions(b.market, self.d, prm["horizon"]).isoformat()})

    def px_open(self, p: Pos) -> float:
        bar = self.bar(p.symbol)
        return bar[0] if bar else (p.last_close or p.entry)

    def equity_at_open(self) -> float:
        return self.b.cash + sum(p.qty * self.px_open(p) for p in self.b.positions.values())

    def at_close(self) -> None:
        for p in list(self.b.positions.values()):
            bar = self.bar(p.symbol)
            if bar is not None and self.ds >= p.exit_date:
                self.sell(p, "tempo", bar[1])

    def mark(self) -> None:
        b, prm = self.b, self.b.params
        closes, no_bar = {}, {}
        for p in b.positions.values():
            bar = self.bar(p.symbol)
            closes[p.pos_id] = bar[1] if bar else p.last_close
            if bar is None:
                no_bar[p.pos_id] = p.no_bar + 1
            elif p.last_close and not 1 / JUMP < bar[1] / p.last_close < JUMP:
                self.emit({"type": "data_alert", "pos_id": p.pos_id, "symbol": p.symbol,
                           "prev_close": p.last_close, "close": bar[1],
                           "note": "salto diário sem evento: conferir desdobramento ou grupamento antes do próximo pregão"})
        nav = b.cash + sum(b.positions[k].qty * (c or 0.0) for k, c in closes.items())
        nav_unit = nav / b.units
        peak = max(b.peak_nav_unit, nav_unit)
        weights = {k: b.positions[k].qty * (c or 0.0) / nav for k, c in closes.items()}
        self.emit({"type": "mark", "cash": _r6(b.cash), "nav": _r6(nav), "units": _r6(b.units),
                   "nav_unit": _r6(nav_unit), "peak_nav_unit": _r6(peak), "drawdown": _r6(nav_unit / peak - 1),
                   "positions": len(b.positions), "closes": closes, "no_bar": no_bar,
                   "weights": {k: _r6(w) for k, w in weights.items()}})
        nxt = calendars.next_session(b.market, self.d + timedelta(days=1), include_today=True).isoformat()
        for k, w in weights.items():
            p = b.positions[k]
            if w > prm["trim_at"] and not p.trim_on and p.exit_date > self.ds:
                self.emit({"type": "trim_order", "pos_id": k, "symbol": p.symbol, "weight": _r6(w), "exec_date": nxt,
                           "note": f"passou de {prm['trim_at']:.0%}: volta a {prm['pos_cap']:.0%} na abertura"})
        if not b.review and nav_unit <= (1 - prm["review_dd"]) * peak:
            self.emit({"type": "review", "nav_unit": _r6(nav_unit), "peak_nav_unit": _r6(peak),
                       "note": f"cota caiu {prm['review_dd']:.0%} do pico: revisão com o Vitor (sem venda)"})

    def run(self) -> list[dict]:
        self.cdi()
        self.contribution()
        self.corporate()
        self.at_open()
        self.at_close()
        self.mark()
        return self.events


# ============================================================================ API
def ledger(path: Path | str | None = None) -> Ledger:
    return Ledger(path or LEDGER_PATH)


def load(lg: Ledger) -> State:
    return replay(lg.read())


def init(lg: Ledger, start: date, books=MEC_BOOKS) -> list[dict]:
    st = load(lg)
    evs = []
    for book in books:
        if book in st.books:
            raise LedgerError(f"{book} já aberto")
        mkt, ccy, cap, monthly = BOOKS[book]
        evs.append({"type": "book_open", "book": book, "market": mkt, "currency": ccy, "capital": cap,
                    "monthly": monthly, "params": dict(PARAMS),
                    "date": calendars.next_session(mkt, start, include_today=True).isoformat(),
                    **({"kind": "fund"} if book in FUND_BOOKS else {})})
    return lg.append_batch(evs, expect_last_seq=st.last_seq)


def submit_cycle(lg: Ledger, book: str, packet: Path, as_of: date, adtv: dict[str, float],
                 mix: dict[str, float] | None = None) -> list[dict]:
    st = load(lg)
    return lg.append_batch(plan(st, book, packet, as_of, adtv, mix), expect_last_seq=st.last_seq)


def process(lg: Ledger, market: str, upto: date, feed: Feed) -> dict:
    """Todos os pregões ainda não marcados de cada MEC-FUND do mercado até `upto`, um lote por pregão."""
    st = load(lg)
    books = [b for b in st.books.values() if b.market == market]
    if not books:
        return {"market": market, "processed": 0, "note": "nenhum book aberto"}
    first = min(date.fromisoformat(b.last_date or b.start) for b in books)
    done, waiting = 0, None
    for d in calendars.sessions(market, first, upto):
        ds = d.isoformat()
        todo = [b for b in books if b.start <= ds and (b.last_date is None or b.last_date < ds)]
        if not todo:
            continue
        if not feed.has_session(market, d):
            waiting = {"date": ds, "reason": "dados do pregão ainda não disponíveis"}
            break
        try:
            batch = []
            for b in todo:
                batch += _Session(st, b, d, feed).run()
        except LookupError as e:
            waiting = {"date": ds, "reason": str(e)}
            break
        written = lg.append_batch(batch, expect_last_seq=st.last_seq)
        st.last_seq = written[-1]["seq"]
        done += 1
    return {"market": market, "upto": upto.isoformat(), "processed": done, "waiting": waiting}


def summary(b: Book) -> dict:
    return {"book": b.book, "currency": b.currency, "start": b.start, "last_date": b.last_date,
            "nav": round(b.nav, 2), "cash": round(b.cash, 2), "nav_unit": round(b.nav_unit, 6),
            "drawdown_pct": round((b.nav_unit / b.peak_nav_unit - 1) * 100, 2), "contributed": b.contributed,
            "review": b.review, "cycles": len(b.cycles),
            "positions": [{"symbol": p.symbol, "pool": p.pool, "entry_date": p.entry_date, "qty": p.qty,
                           "entry": p.entry, "last_close": p.last_close, "exit_date": p.exit_date}
                          for p in b.positions.values()],
            "pending": [o["symbol"] for o in b.pending.values()], "closed": len(b.closed), "skipped": len(b.skipped)}


# ============================================================================ linha de comando
def _main(argv=None) -> None:
    import argparse
    import json
    import sys
    from ..universe import last_closed_session      # v1.2, só leitura
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m desk.fundamental.mecfund", description=__doc__.splitlines()[0])
    ap.add_argument("--ledger", help="outro arquivo de ledger (teste); padrão ledger/fundamental.jsonl")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("init", help="abre books (uma vez só): os MEC-FUND ou, com --books, os FUND dos traders")
    a.add_argument("--start", required=True, type=date.fromisoformat)
    a.add_argument("--books", nargs="+", choices=tuple(BOOKS), default=list(MEC_BOOKS))
    a.add_argument("--confirmo", action="store_true", help="obrigatório no ledger real")
    a = sub.add_parser("cycle", help="registra o sorteio do mês")
    a.add_argument("market", choices=("BR", "US"))
    a.add_argument("--as-of", required=True, type=date.fromisoformat, help="pregão do screen")
    a.add_argument("--packet", help="padrão fundamental/pools/{mercado}_{as-of}.csv")
    a.add_argument("--cycle-date", type=date.fromisoformat,
                   help="dia do ciclo (com traders, o domingo do ciclo deles); padrão: o pregão do screen")
    a.add_argument("--n", type=int, help="sorteios do mês (com traders: as entradas do book compartilhado)")
    a.add_argument("--mix-w", type=float, help="fração do Pool W (com traders: a do book compartilhado)")
    a.add_argument("--dry-run", action="store_true")
    a = sub.add_parser("sync", help="baixa do Yahoo as séries dos ativos do book")
    a.add_argument("market", choices=("BR", "US"))
    a = sub.add_parser("process", help="processa os pregões até a data")
    a.add_argument("market", choices=("BR", "US"))
    a.add_argument("--upto", type=date.fromisoformat, help="padrão: último pregão fechado")
    a = sub.add_parser("daily", help="sync + process até o último pregão fechado (rotina diária)")
    a.add_argument("market", choices=("BR", "US"))
    sub.add_parser("status")
    args = ap.parse_args(argv)
    lg = ledger(args.ledger)
    out: object
    if args.cmd == "init":
        if not args.ledger and not args.confirmo:
            raise SystemExit("init no ledger real é um compromisso: rode com --confirmo")
        out = init(lg, args.start, tuple(args.books))
    elif args.cmd == "cycle":
        from ..config import REPO_ROOT
        book = f"MEC-FUND-{args.market}"     # os books FUND recebem ordens só pelo final do ciclo mensal
        pk = Path(args.packet) if args.packet else REPO_ROOT / "fundamental" / "pools" / f"{args.market}_{args.as_of}.csv"
        mix = None if args.mix_w is None else {"W": args.mix_w, "C": 1 - args.mix_w}
        evs = plan(load(lg), book, pk, args.as_of, adtv(args.market, args.as_of), mix, args.n, args.cycle_date)
        out = evs if args.dry_run else lg.append_batch(evs, expect_last_seq=load(lg).last_seq)
    elif args.cmd in ("sync", "daily"):
        st = load(lg)
        syms = {p.symbol for b in st.books.values() if b.market == args.market for p in b.positions.values()}
        syms |= {o["symbol"] for b in st.books.values() if b.market == args.market for o in b.pending.values()}
        horizon = (date.today() - timedelta(days=LATE_DIV_DAYS)).isoformat()
        syms |= {c["symbol"] for b in st.books.values() if b.market == args.market for c in b.closed
                 if c["date"] >= horizon}     # proventos atrasados de quem saiu
        out = {"sync": sync(syms, args.market)}
        if args.market == "BR":
            out["sync_b3_cdi"] = sync_b3_cdi(st)
        if args.cmd == "daily":
            # Provento ou barra faltando de ativo vivo vira erro permanente no ledger: melhor esperar. Ativo morto
            # (posição já sem barra, ou só fechada) não trava o mercado: vira alerta (sync_gate).
            gate = sync_gate(st, args.market, out["sync"]["erros"])
            if gate["alerts"]:
                out["alertas"] = gate["alerts"]
            if not gate["proceed"]:
                out["process"] = {"waiting": {"reason": "falha ao sincronizar dados do Yahoo",
                                              "ativos": sorted(gate["blocking"])}}
            else:
                out["process"] = process(lg, args.market, last_closed_session(args.market), live_feed())
    elif args.cmd == "process":
        out = process(lg, args.market, args.upto or last_closed_session(args.market), live_feed())
    else:
        out = [summary(b) for b in load(lg).books.values()]
    print(json.dumps(out, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    _main()
