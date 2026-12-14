"""Testes do MEC-FUND (sem rede). Rodar: python tests/test_mecfund.py"""
import csv
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from desk import calendars  # noqa: E402
from desk.fundamental import mecfund as mf  # noqa: E402
from desk.ledger import Ledger, LedgerError  # noqa: E402

D = date.fromisoformat


class FakeFeed:
    def __init__(self):
        self.bars, self.splits, self.divs, self.cdi = {}, {}, {}, {}

    def set(self, sym, d, o, c=None):
        self.bars[(sym, str(d))] = (o, o if c is None else c)

    def path(self, sym, start, closes, market="BR"):
        """Uma barra por pregão a partir de start (abertura = fechamento anterior, salvo a primeira)."""
        prev = closes[0]
        for d, c in zip(calendars.sessions(market, start, date(2030, 1, 1)), closes):
            self.set(sym, d, prev, c)
            prev = c

    def bar(self, market, symbol, d):
        return self.bars.get((symbol, d.isoformat()))

    def split(self, symbol, d):
        return self.splits.get((symbol, d.isoformat()))

    def dividend(self, symbol, d):
        return self.divs.get((symbol, d.isoformat()), 0.0)

    def splits_between(self, symbol, start, end):
        return sorted((d, v) for (s, d), v in self.splits.items() if s == symbol and start.isoformat() <= d < end.isoformat())

    def dividends_between(self, symbol, start, end):
        return sorted((d, v) for (s, d), v in self.divs.items() if s == symbol and start.isoformat() <= d < end.isoformat())

    def cdi_rates(self, start, end):
        return [(d.isoformat(), self.cdi.get(d.isoformat(), 0.0))
                for d in calendars.sessions("BR", start, end) if d < end]

    def has_session(self, market, d):
        return True


def fresh():
    return Ledger(Path(tempfile.mkdtemp()) / "mec.jsonl")


def open_book(lg, book="MEC-FUND-BR", start="2027-01-04", **prm):
    mkt, ccy, cap, monthly = mf.BOOKS[book]
    lg.append_batch([{"type": "book_open", "book": book, "market": mkt, "currency": ccy, "capital": cap,
                      "monthly": monthly, "params": {**mf.PARAMS, **prm}, "date": start}])


def packet(rows):
    p = Path(tempfile.mkdtemp()) / "pk.csv"
    with open(p, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, ["symbol", "sector", "status", "pacote_w", "pacote_c", "score_w", "score_c"])
        w.writeheader()
        for sym, sec, pw, pc in rows:
            w.writerow({"symbol": sym, "sector": sec, "status": "ok", "pacote_w": pw, "pacote_c": pc,
                        "score_w": 0.5, "score_c": 0.5})
    return p


def evs(lg, t):
    return [e for e in lg.read() if e["type"] == t]


def state(lg):
    return mf.load(lg).books


SECTORS = ["S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10"]
ROWS = [(f"W{i}", SECTORS[i % 10], True, False) for i in range(10)] + \
       [(f"C{i}", SECTORS[(i + 5) % 10], False, True) for i in range(10)]


# ----------------------------------------------------------------------------------------------- sorteio
def test_sorteio_reproduzivel_e_proporcao():
    lg = fresh()
    open_book(lg, draws=2)
    pk = packet(ROWS)
    a = mf.plan(mf.load(lg), "MEC-FUND-BR", pk, D("2026-12-30"), {})
    b = mf.plan(mf.load(lg), "MEC-FUND-BR", pk, D("2026-12-30"), {})
    assert a == b
    orders = [e for e in a if e["type"] == "order"]
    assert len(orders) == 8
    assert sum(o["pool"] == "W" for o in orders) == 4 and sum(o["pool"] == "C" for o in orders) == 4
    assert all(o["symbol"].startswith(o["pool"]) for o in orders)
    assert a[0]["packet_sha256"] and a[0]["entry_date"] == "2027-01-04"
    # o sorteio é o menor hash de cada pool
    w = sorted((mf.lottery("MEC-FUND-BR-2026-12-30", "MEC-FUND-BR", "W", s), s) for s, *_ in ROWS if s.startswith("W"))
    assert [o["symbol"] for o in orders if o["pool"] == "W"] == [s for _, s in w[:4]]
    # ciclo seguinte: 1 + 1; o mesmo mês não entra duas vezes
    lg.append_batch(a)
    try:
        mf.plan(mf.load(lg), "MEC-FUND-BR", pk, D("2026-12-30"), {})
        raise AssertionError("ciclo repetido aceito")
    except LedgerError:
        pass
    pk2 = packet(ROWS + [("W99", "S1", True, False)])     # screen novo
    nxt = [e for e in mf.plan(mf.load(lg), "MEC-FUND-BR", pk2, D("2027-01-29"), {}) if e["type"] == "order"]
    assert sorted(o["pool"] for o in nxt) == ["C", "W"]
    assert not {o["symbol"] for o in nxt} & {o["symbol"] for o in orders}


def test_sorteio_respeita_setor_e_vagas():
    lg = fresh()
    open_book(lg, max_positions=4)
    rows = [(f"W{i}", "Igual", True, False) for i in range(6)] + [(f"C{i}", "Igual", False, True) for i in range(6)]
    out = mf.plan(mf.load(lg), "MEC-FUND-BR", packet(rows), D("2026-12-30"), {})
    orders = [e for e in out if e["type"] == "order"]
    assert len(orders) == 3                                # 30% / 10% = 3 no mesmo setor (havia 4 vagas)
    assert any("setor" in x["reason"] for x in out[0]["log"])
    assert any("vaga" in x["reason"] for x in out[0]["log"])


def test_modo_vagas_e_n_do_book_compartilhado():
    lg = fresh()
    open_book(lg, draws="vagas")
    pk = packet(ROWS)
    lg.append_batch(mf.plan(mf.load(lg), "MEC-FUND-BR", pk, D("2026-12-30"), {}))      # 8 pendentes
    pk = packet(ROWS + [("W99", "S1", True, False)])
    nxt = [e for e in mf.plan(mf.load(lg), "MEC-FUND-BR", pk, D("2027-01-29"), {}) if e["type"] == "order"]
    assert len(nxt) == 4                                   # 12 vagas - 8 ocupadas
    two = [e for e in mf.plan(mf.load(lg), "MEC-FUND-BR", pk, D("2027-01-29"), {}, {"W": 2 / 3, "C": 1 / 3}, 3)
           if e["type"] == "order"]
    assert sorted(o["pool"] for o in two) == ["C", "W", "W"]


def test_ciclo_pela_data_do_ciclo_e_pacote_unico():
    """Decisão 23: ciclo dos traders no domingo, com o screen do último pregão do mês anterior."""
    lg = fresh()
    open_book(lg, start="2026-12-07")
    lg.append_batch(mf.plan(mf.load(lg), "MEC-FUND-BR", packet(ROWS), D("2026-12-04"), {}))
    pk = packet(ROWS + [("W99", "S1", True, False)])
    evs = mf.plan(mf.load(lg), "MEC-FUND-BR", pk, D("2026-12-30"), {}, cycle_date=D("2027-01-03"))
    assert evs[0]["cycle"] == "MEC-FUND-BR-2027-01-03" and evs[0]["entry_date"] == "2027-01-04"
    assert all(e["entry_date"] == "2027-01-04" for e in evs[1:])
    lg.append_batch(evs)
    for kw in ({"cycle_date": D("2027-01-03")}, {"cycle_date": D("2027-01-10")}):   # mesmo ciclo; mesmo pacote
        try:
            mf.plan(mf.load(lg), "MEC-FUND-BR", pk, D("2026-12-30"), {}, **kw)
            raise AssertionError(f"aceito: {kw}")
        except LedgerError:
            pass


# ----------------------------------------------------------------------------------------------- execução
def _cycle(lg, feed, rows=ROWS, as_of="2026-12-30", start=D("2027-01-04"), price=10.0, n=300):
    for s, *_ in rows:
        feed.path(s, start, [price] * n)
    lg.append_batch(mf.plan(mf.load(lg), "MEC-FUND-BR", packet(rows), D(as_of), {}))


def test_entrada_com_peso_de_um_decimo_e_custo():
    lg, feed = fresh(), FakeFeed()
    open_book(lg)
    _cycle(lg, feed)
    mf.process(lg, "BR", D("2027-01-04"), feed)
    ent = evs(lg, "entry")
    assert len(ent) == 8
    e = ent[0]
    assert e["qty"] == 50 and e["price"] == 10.0          # 10% de 5.000 = 500 → 50 ações, custo de 0,35% à parte
    assert abs(e["cost"] - 50 * 10 * 0.0035) < 1e-9
    b = state(lg)["MEC-FUND-BR"]
    assert len(b.positions) == 8 and not b.pending
    assert abs(b.cash - (5000 - 8 * (500 + 1.75))) < 1e-6
    assert e["exit_date"] == calendars.add_sessions("BR", D("2027-01-04"), 252).isoformat()


def test_caixa_curto_pula_a_ordem():
    lg, feed = fresh(), FakeFeed()
    open_book(lg, weight=0.2, max_positions=12)
    _cycle(lg, feed)
    mf.process(lg, "BR", D("2027-01-04"), feed)
    # 4 entradas de 20% (1.000) gastam 4.000+; a 5ª ainda cabe (~986 de caixa ≥ 50%); as seguintes não
    assert len(evs(lg, "entry")) == 5
    sk = evs(lg, "skip")
    assert len(sk) == 3 and all("caixa cobre" in s["reason"] for s in sk)


def test_saida_por_tempo_no_fechamento_do_ultimo_pregao():
    lg, feed = fresh(), FakeFeed()
    open_book(lg, horizon=5)
    rows = ROWS[:1] + ROWS[10:11]
    _cycle(lg, feed, rows=rows)
    feed.path("W0", D("2027-01-04"), [10, 10, 10, 10, 12, 12, 12])
    end = calendars.add_sessions("BR", D("2027-01-04"), 5)
    mf.process(lg, "BR", end, feed)
    ex = {e["symbol"]: e for e in evs(lg, "exit")}
    assert set(ex) == {"W0", "C0"} and ex["W0"]["kind"] == "tempo" and ex["W0"]["date"] == end.isoformat()
    assert ex["W0"]["price"] == 12
    q = ex["W0"]["qty"]
    assert abs(ex["W0"]["pnl"] - (q * 2 - q * 10 * 0.0035 - q * 12 * 0.0035)) < 1e-6


def test_trim_acima_de_20_por_cento_volta_a_15():
    lg, feed = fresh(), FakeFeed()
    open_book(lg)
    _cycle(lg, feed)
    s0 = D("2027-01-04")
    sym = [e["symbol"] for e in mf.plan(mf.load(fresh_with_book()), "MEC-FUND-BR", packet(ROWS), D("2026-12-30"), {})
           if e["type"] == "order"][0]
    feed.path(sym, s0, [10, 60, 60, 60])                  # uma posição de ~10% vira ~40%
    mf.process(lg, "BR", calendars.add_sessions("BR", s0, 3), feed)
    to = evs(lg, "trim_order")
    assert len(to) == 1 and to[0]["symbol"] == sym
    tr = evs(lg, "trim")
    assert len(tr) == 1 and tr[0]["date"] == calendars.add_sessions("BR", s0, 3).isoformat()
    b = state(lg)["MEC-FUND-BR"]
    p = next(p for p in b.positions.values() if p.symbol == sym)
    m = evs(lg, "mark")[-1]
    assert 0.14 < m["weights"][p.pos_id] <= 0.15
    assert p.trim_on is None


def fresh_with_book():
    lg = fresh()
    open_book(lg)
    return lg


def test_provento_e_desdobramento():
    lg, feed = fresh(), FakeFeed()
    open_book(lg)
    rows = ROWS[:1]
    _cycle(lg, feed, rows=rows)
    s0 = D("2027-01-04")
    s2, s3 = calendars.add_sessions("BR", s0, 2), calendars.add_sessions("BR", s0, 3)
    feed.divs[("W0", s2.isoformat())] = 0.5
    feed.splits[("W0", s3.isoformat())] = 2.0
    feed.path("W0", s0, [10, 9.5, 4.75, 4.75])
    mf.process(lg, "BR", s3, feed)
    dv = evs(lg, "dividend")
    assert len(dv) == 1 and abs(dv[0]["amount"] - 50 * 0.5) < 1e-9
    p = next(iter(state(lg)["MEC-FUND-BR"].positions.values()))
    assert p.qty == 100 and p.entry == 5.0
    assert not evs(lg, "data_alert")


def test_provento_publicado_com_atraso():
    """O Yahoo publica a data-ex dias depois: credita uma vez, com a escala certa, também depois da saída."""
    lg, feed = fresh(), FakeFeed()
    open_book(lg, horizon=4)
    _cycle(lg, feed, rows=ROWS[:1])
    s0 = D("2027-01-04")
    days = calendars.sessions("BR", s0, calendars.add_sessions("BR", s0, 8))
    feed.splits[("W0", days[2].isoformat())] = 2.0
    feed.path("W0", s0, [10, 10, 5, 5, 5, 5, 5, 5, 5])
    mf.process(lg, "BR", days[4], feed)                    # saída por tempo no 4º pregão (days[3])
    assert len(evs(lg, "exit")) == 1
    feed.divs[("W0", days[1].isoformat())] = 0.2           # ex antes do desdobramento: 0,1 na escala nova × 100
    feed.divs[("W0", days[3].isoformat())] = 0.3           # ex no dia da saída: vendeu ex, recebe
    feed.divs[("W0", days[4].isoformat())] = 0.7           # depois da saída: não recebe
    mf.process(lg, "BR", days[6], feed)
    late = evs(lg, "dividend_closed")
    assert sorted((e["ex_date"], e["amount"]) for e in late) == [(days[1].isoformat(), 10.0), (days[3].isoformat(), 30.0)]
    c = state(lg)["MEC-FUND-BR"].closed[0]
    assert len(c["div_dates"]) == 2


def test_cdi_e_aporte_nao_mudam_a_cota():
    lg, feed = fresh(), FakeFeed()
    open_book(lg, start="2027-01-28")
    days = calendars.sessions("BR", D("2027-01-28"), D("2027-02-02"))
    for d in days:
        feed.cdi[d.isoformat()] = 0.05
    mf.process(lg, "BR", days[-1], feed)
    marks = evs(lg, "mark")
    contrib = evs(lg, "contribution")
    assert len(contrib) == 1 and contrib[0]["date"] == "2027-02-01"
    # a cota sobe só pelo CDI (0,05% ao dia); o aporte de 500 entra pela cota do dia
    for a, b in zip(marks, marks[1:]):
        assert abs(b["nav_unit"] / a["nav_unit"] - 1.0005) < 1e-6
    assert abs(marks[-1]["nav"] - (5000 * 1.0005 ** 3 + 500 * 1.0005)) < 1e-6


def test_sem_negociacao_por_5_pregoes_sai_pelo_ultimo_fechamento():
    lg, feed = fresh(), FakeFeed()
    open_book(lg)
    rows = ROWS[:1]
    _cycle(lg, feed, rows=rows)
    s0 = D("2027-01-04")
    for d in calendars.sessions("BR", calendars.add_sessions("BR", s0, 3), D("2027-03-01")):
        feed.bars.pop(("W0", d.isoformat()), None)
    mf.process(lg, "BR", calendars.add_sessions("BR", s0, 10), feed)
    ex = evs(lg, "exit")
    assert len(ex) == 1 and ex[0]["kind"] == "sem_negociacao" and ex[0]["price"] == 10
    assert ex[0]["date"] == calendars.add_sessions("BR", s0, 7).isoformat()


def test_yahoo_falha_em_papel_sem_barra_nao_trava_e_sai_por_sem_negociacao():
    """[C2] Papel deslistado: o Yahoo falha e o feed não tem barra. A rotina segue (alerta) e a regra dos 5 pregões
    sem negociação dispara; papel vivo, ordem pendente ou SPY com falha continuam travando o mercado."""
    lg, feed = fresh(), FakeFeed()
    open_book(lg)
    _cycle(lg, feed, rows=ROWS[:1])
    s0 = D("2027-01-04")
    err = {"W0": "HTTPError: 404"}
    assert not mf.sync_gate(mf.load(lg), "BR", err)["proceed"]          # ordem pendente: trava
    mf.process(lg, "BR", calendars.add_sessions("BR", s0, 2), feed)
    assert not mf.sync_gate(mf.load(lg), "BR", err)["proceed"]          # posição viva (negociou ontem): trava
    for d in calendars.sessions("BR", calendars.add_sessions("BR", s0, 3), D("2027-03-01")):
        feed.bars.pop(("W0", d.isoformat()), None)
    mf.process(lg, "BR", calendars.add_sessions("BR", s0, 3), feed)      # 1º pregão sem barra (rodada manual)
    assert next(iter(state(lg)["MEC-FUND-BR"].positions.values())).no_bar == 1
    for k in range(4, 12):                                               # rotina diária: gate + process
        g = mf.sync_gate(mf.load(lg), "BR", err)
        if not state(lg)["MEC-FUND-BR"].positions:
            assert g["proceed"] and g["alerts"][0]["note"].startswith("só posição fechada")
            continue
        assert g["proceed"] and not g["blocking"] and g["alerts"][0]["symbol"] == "W0", g
        mf.process(lg, "BR", calendars.add_sessions("BR", s0, k), feed)
    (ex,) = evs(lg, "exit")
    assert ex["kind"] == "sem_negociacao" and ex["price"] == 10
    assert ex["date"] == calendars.add_sessions("BR", s0, 7).isoformat()
    # SPY nos EUA e falha de ativo de outro mercado
    assert not mf.sync_gate(mf.load(lg), "US", {"SPY": "x"})["proceed"]
    assert mf.sync_gate(mf.load(lg), "BR", {})["proceed"]


def test_desdobramento_publicado_com_atraso():
    """[C3] O Yahoo publica o desdobramento no dia seguinte à data: o pregão seguinte o aplica uma vez, com a
    quantidade e a entrada ajustadas e sem reescalar o fechamento já marcado (pós-desdobramento)."""
    lg, feed = fresh(), FakeFeed()
    open_book(lg)
    _cycle(lg, feed, rows=ROWS[:1])
    s0 = D("2027-01-04")
    days = calendars.sessions("BR", s0, calendars.add_sessions("BR", s0, 8))
    feed.path("W0", s0, [10, 10, 5, 5, 5, 5, 5, 5, 5])                          # desdobramento 2:1 em days[2]
    mf.process(lg, "BR", days[2], feed)                                  # o Yahoo ainda não publicou
    p = next(iter(state(lg)["MEC-FUND-BR"].positions.values()))
    assert p.qty == 50 and not p.splits
    feed.splits[("W0", days[2].isoformat())] = 2.0                       # publicado depois
    feed.divs[("W0", days[2].isoformat())] = 0.1                         # provento na mesma data-ex, escala nova
    mf.process(lg, "BR", days[4], feed)
    (sp,) = evs(lg, "split")
    assert sp["late"] and sp["split_date"] == days[2].isoformat() and sp["date"] == days[3].isoformat()
    p = next(iter(state(lg)["MEC-FUND-BR"].positions.values()))
    assert p.qty == 100 and p.entry == 5.0 and p.splits == [[days[2].isoformat(), 2.0]]
    (dv,) = evs(lg, "dividend")
    assert abs(dv["amount"] - 100 * 0.1) < 1e-9                          # 0,1 por ação nova × 100
    m = evs(lg, "mark")[-1]
    assert abs(m["nav"] - (state(lg)["MEC-FUND-BR"].cash + 100 * 5)) < 1e-6
    assert not evs(lg, "data_alert")                                     # 2:1 fica abaixo do JUMP (3×)
    mf.process(lg, "BR", days[6], feed)
    assert len(evs(lg, "split")) == 1                                    # não aplica duas vezes
    assert mf.summary(mf.replay(Ledger(lg.path).read()).books["MEC-FUND-BR"]) == mf.summary(mf.load(lg).books["MEC-FUND-BR"])


def test_queda_de_25_por_cento_so_avisa():
    lg, feed = fresh(), FakeFeed()
    open_book(lg, weight=0.5, sector_cap=1.0, trim_at=1.0)
    rows = ROWS[:1] + ROWS[10:11]
    _cycle(lg, feed, rows=rows)
    s0 = D("2027-01-04")
    feed.path("W0", s0, [10, 4, 4])
    feed.path("C0", s0, [10, 4, 4])
    mf.process(lg, "BR", calendars.add_sessions("BR", s0, 3), feed)
    assert len(evs(lg, "review")) == 1
    assert not evs(lg, "exit") and len(state(lg)["MEC-FUND-BR"].positions) == 2


def test_salto_sem_evento_gera_alerta():
    lg, feed = fresh(), FakeFeed()
    open_book(lg)
    _cycle(lg, feed, rows=ROWS[:1])
    s0 = D("2027-01-04")
    feed.path("W0", s0, [10, 10, 40])
    mf.process(lg, "BR", calendars.add_sessions("BR", s0, 3), feed)
    assert len(evs(lg, "data_alert")) == 1


def test_estado_vem_so_do_ledger():
    """O estado montado durante o processamento é o mesmo do replay do arquivo, pregão a pregão."""
    lg, feed = fresh(), FakeFeed()
    open_book(lg)
    _cycle(lg, feed)
    s0 = D("2027-01-04")
    for i, (sym, *_ ) in enumerate(ROWS):
        feed.path(sym, s0, [10 * (1 + (i % 7 - 3) * 0.01) ** j for j in range(40)])
    for d in calendars.sessions("BR", s0, calendars.add_sessions("BR", s0, 30)):
        feed.cdi[d.isoformat()] = 0.04
    end = calendars.add_sessions("BR", s0, 30)
    st = mf.load(lg)
    mf.process(lg, "BR", end, feed)
    a = mf.summary(mf.load(lg).books["MEC-FUND-BR"])
    lg2 = Ledger(lg.path)
    b = mf.summary(mf.replay(lg2.read()).books["MEC-FUND-BR"])
    assert a == b and a["last_date"] == end.isoformat() and st.last_seq < mf.load(lg).last_seq
    # processar de novo não faz nada
    assert mf.process(lg, "BR", end, feed)["processed"] == 0


def test_dois_mercados_no_mesmo_ledger():
    lg = fresh()
    mf.init(lg, D("2027-01-04"))
    books = state(lg)
    assert set(books) == {"MEC-FUND-BR", "MEC-FUND-US"}
    assert books["MEC-FUND-US"].cash == 500.0 and books["MEC-FUND-BR"].cash == 5000.0
    try:
        mf.init(lg, D("2027-01-04"))
        raise AssertionError("init repetido aceito")
    except LedgerError:
        pass


def test_book_fund_guarda_o_ticket_e_executa_a_venda_do_autor():
    lg, feed = fresh(), FakeFeed()
    open_book(lg, "FUND-BR")
    lg.append_batch([{"type": "order", "book": "FUND-BR", "date": "2027-01-03", "order_id": "FUND-BR-2027-01-03-1-AAA3",
                      "cycle": "2027-01-03", "symbol": "AAA3", "pool": "W", "sector": "S1", "entry_date": "2027-01-04",
                      "cost_rate": 0.0015, "meta": {"authors": ["WB"], "tickets": ["2027-01-03-WB-BR-AAA3"], "p_cons": 0.5}}])
    feed.path("AAA3", D("2027-01-04"), [10.0] * 30)
    mf.process(lg, "BR", D("2027-01-05"), feed)
    (p,) = state(lg)["FUND-BR"].positions.values()
    assert p.meta["authors"] == ["WB"] and p.qty == 50
    lg.append_batch([{"type": "sell_order", "book": "FUND-BR", "date": "2027-01-31", "pos_id": p.pos_id,
                      "exec_date": "2027-02-01", "kind": "autor", "fraction": 0.5, "reason": "TRIM", "by": "WB"}])
    try:                               # uma venda marcada por vez
        mf.apply(mf.load(lg), {"type": "sell_order", "book": "FUND-BR", "date": "2027-01-31", "pos_id": p.pos_id,
                               "exec_date": "2027-02-01", "kind": "autor", "fraction": 1.0, "reason": "x", "by": "WB"})
        raise AssertionError("duas vendas marcadas na mesma posição")
    except mf.StateError:
        pass
    mf.process(lg, "BR", D("2027-02-01"), feed)
    p = state(lg)["FUND-BR"].positions[p.pos_id]
    (tr,) = evs(lg, "trim")
    assert tr["kind"] == "autor" and tr["qty"] == 25 and p.qty == 25 and p.sell_on is None
    lg.append_batch([{"type": "sell_order", "book": "FUND-BR", "date": "2027-02-01", "pos_id": p.pos_id,
                      "exec_date": "2027-02-02", "kind": "kill", "fraction": 1.0, "reason": "margem", "by": "desk"}])
    mf.process(lg, "BR", D("2027-02-02"), feed)
    (ex,) = evs(lg, "exit")
    assert ex["kind"] == "kill" and not state(lg)["FUND-BR"].positions
    assert state(lg)["FUND-BR"].closed[0]["meta"]["authors"] == ["WB"]
    # preço parado: o resultado da posição é só o custo (0,15% por lado em 500), não a receita do trim
    assert abs(ex["pnl"] - (-0.75 - 0.375 - 0.375)) < 1e-6, ex["pnl"]


def test_venda_fracionada_que_arredonda_para_zero_cancela_e_autor_que_sai():
    lg, feed = fresh(), FakeFeed()
    open_book(lg, "FUND-BR")
    lg.append_batch([{"type": "order", "book": "FUND-BR", "date": "2027-01-03", "order_id": "FUND-BR-2027-01-03-1-AAA3",
                      "cycle": "2027-01-03", "symbol": "AAA3", "pool": "W", "sector": "S1", "entry_date": "2027-01-04",
                      "cost_rate": 0.0015, "meta": {"authors": ["CM", "WB"], "tickets": ["t1", "t2"]}}])
    feed.path("AAA3", D("2027-01-04"), [499.0] * 30)        # 1 ação (10% de 5.000)
    mf.process(lg, "BR", D("2027-01-05"), feed)
    (p,) = state(lg)["FUND-BR"].positions.values()
    assert p.qty == 1
    lg.append_batch([{"type": "sell_order", "book": "FUND-BR", "date": "2027-01-31", "pos_id": p.pos_id,
                      "exec_date": "2027-02-01", "kind": "revisao", "fraction": 0.5, "exit_authors": ["WB"]}])
    assert state(lg)["FUND-BR"].positions[p.pos_id].meta["authors"] == ["CM"]
    mf.process(lg, "BR", D("2027-02-01"), feed)
    p = state(lg)["FUND-BR"].positions[p.pos_id]
    assert p.qty == 1 and p.sell_on is None and evs(lg, "sell_cancel")
    lg.append_batch([{"type": "sell_order", "book": "FUND-BR", "date": "2027-02-01", "pos_id": p.pos_id,
                      "exec_date": "2027-02-02", "kind": "kill", "fraction": 1.0}])     # a marca saiu: nova venda entra


def test_meia_vaga_no_sorteio_nao_vai_sempre_para_o_mesmo_estilo():
    xs = {mf._half_split(0.5, f"MEC-FUND-BR|2027-{m:02d}-01") for m in range(1, 13)}
    assert xs == {0, 1}
    assert mf._half_split(1.4, "x") == 1 and mf._half_split(1.6, "x") == 2 and mf._half_split(2.0, "x") == 2


def test_init_padrao_abre_so_os_mec_fund():
    lg = fresh()
    mf.init(lg, D("2026-12-07"))
    assert set(state(lg)) == {"MEC-FUND-BR", "MEC-FUND-US"}
    mf.init(lg, D("2027-01-04"), ("FUND-BR", "FUND-US"))
    assert state(lg)["FUND-US"].kind == "fund" and state(lg)["MEC-FUND-US"].kind == "mec"


def test_feed_real_so_leitura():
    """As views temporárias do feed real juntam o cache do v1.2 (só leitura) e o banco próprio."""
    if not mf.CACHE_DB.exists():
        return
    f = mf.live_feed()
    assert f.has_session("BR", D("2026-12-03"))
    assert f.bar("BR", "PETR4", D("2026-12-03")) is not None
    assert f.cdi_rates(D("2026-11-03"), D("2026-11-10"))
    try:
        f.con.execute("INSERT INTO main.bars VALUES ('x','x','x',1,1,1,1,1,1)")
        raise AssertionError("banco aberto para escrita")
    except Exception as e:
        assert "readonly" in str(e).lower() or "read-only" in str(e).lower(), e


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"ok   {name}")
            except Exception as e:  # noqa: BLE001
                fails += 1
                import traceback
                print(f"FAIL {name}: {type(e).__name__}: {e}")
                traceback.print_exc()
    print(f"\n{fails} falha(s)")
    sys.exit(1 if fails else 0)
