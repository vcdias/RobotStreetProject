"""Testes do ledger e do motor de execução com um feed falso. Rodar: python tests/test_engine.py"""
import json
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from desk import books, calendars, engine  # noqa: E402
from desk.base_rates import TIME_STOP  # noqa: E402
from desk.engine import Bar  # noqa: E402
from desk.ledger import Ledger, LedgerError  # noqa: E402

START = date(2026, 1, 5)          # segunda, pregão nos dois mercados
FLAT = Bar(10.0, 10.1, 9.9, 10.0)


class FakeFeed:
    def __init__(self):
        self.bars, self.divs, self.splits, self.missing = {}, {}, {}, set()
        self.rate = 0.0    # % ao dia (o teste de CDI liga)
        self.extra_cdi = []   # dias úteis bancários sem pregão na B3

    def set(self, sym, d, o, h, l, c, market="BR"):
        self.bars[(market, sym, d)] = Bar(o, h, l, c)

    def bar(self, market, symbol, d):
        if (market, symbol, d) in self.missing:
            return None
        return self.bars.get((market, symbol, d), FLAT)

    def dividend(self, market, symbol, d):
        return self.divs.get((market, symbol, d), 0.0)

    def dividends_between(self, market, symbol, start, end):
        return sorted((d.isoformat(), v) for (m, s, d), v in self.divs.items()
                      if m == market and s == symbol and start <= d < end)

    def split(self, market, symbol, d):
        return self.splits.get((market, symbol, d))

    def cdi_rates(self, start, end):
        return [(start.isoformat(), self.rate)] + [(x, r) for x, r in self.extra_cdi if start.isoformat() < x < end.isoformat()]

    def has_session_data(self, market, d):
        return True


def ev_ok(*a):
    return 0.5


def fresh():
    tmp = Path(tempfile.mkdtemp()) / f"ledger_{id(object())}.jsonl"
    led = Ledger(tmp)
    engine.init_books(led, START)
    return led


def S(n, market="BR"):
    """n-ésimo pregão a partir do início (1 = START)."""
    return calendars.add_sessions(market, START, n)


def order(book="WB-BR", d=None, **kw):
    o = {"book": book, "symbol": "AAAA3", "cls": "ACAO", "sector": "Energia", "setup": "W", "p": 0.4, "m": 2,
         "adtv": 100e6, "entry_date": (d or S(2)).isoformat(), "band": [9.5, 10.5], "stop": 9.0, "target": 12.0}
    o.update(kw)
    return o


def run(led, feed, upto, market="BR", ev_fn=ev_ok):
    return engine.process(led, market, upto, feed, ev_fn)


def book(led, name="WB-BR"):
    return engine.load(led).books[name]


def events(led, t, bk="WB-BR"):
    return [e for e in led.read() if e["type"] == t and e.get("book") == bk]


# ---------------------------------------------------------------------------- ledger

def test_ledger_chain_and_tamper():
    led = fresh()
    assert led.verify()["ok"] and led.verify()["events"] == len(books.BOOK_SPECS)
    lines = led.path.read_text(encoding="utf-8").splitlines()
    ev = json.loads(lines[2]); ev["capital"] = 999999.0
    lines[2] = json.dumps(ev, ensure_ascii=False, separators=(",", ":"))
    led.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    v = led.verify()
    assert not v["ok"] and "hash" in v["error"]


def test_init_once_and_first_mark():
    led = fresh()
    try:
        engine.init_books(led, START)
        raise AssertionError("init duplicado deveria falhar")
    except LedgerError:
        pass
    run(led, FakeFeed(), S(1))
    b = book(led)
    assert b.last_date == START.isoformat() and b.nav == 2500 and b.nav_unit == 1.0


# ---------------------------------------------------------------------------- entradas

def test_entry_sizing_and_target():
    led, f = fresh(), FakeFeed()
    run(led, f, S(1))
    engine.submit_order(led, order())
    f.set("AAAA3", S(2), 10.0, 10.2, 9.8, 10.1)
    f.set("AAAA3", S(3), 10.2, 12.5, 10.1, 12.3)
    run(led, f, S(3))
    e = events(led, "entry")[0]
    assert e["qty"] == 25 and e["r_eff"] == 1.0 and e["size_limit"] == "risco"   # 1% de 2.500 / R$1 de risco
    x = events(led, "exit")[0]
    assert x["kind"] == "target" and x["price"] == 12.0
    exp = 25 * 2.0 - 25 * 10 * 0.0015 - 25 * 12 * 0.0015
    assert abs(x["pnl"] - exp) < 1e-6 and abs(x["r_trade"] - exp / 25) < 1e-6
    b = book(led)
    assert not b.positions and b.closed[0]["outcome"] == 1


def test_gap_skip_and_ev_skip_and_cost_veto():
    led, f = fresh(), FakeFeed()
    run(led, f, S(1))
    engine.submit_order(led, order(symbol="GAP3"))
    engine.submit_order(led, order(symbol="EVX3"))
    engine.submit_order(led, order(symbol="CST3", adtv=20e6, stop=9.9, band=[9.95, 10.5]))
    f.set("GAP3", S(2), 11.0, 11.0, 10.8, 10.9)
    run(led, f, S(2), ev_fn=lambda m, s, p, rr, mm: 0.1 if s == "W" and rr < 0 else 0.5)
    sk = {e["symbol"]: e for e in events(led, "skip")}
    assert sk["GAP3"]["kind"] == "gap"
    assert "custo" in sk["CST3"]["reason"]          # 2 × 0,35% × 10 / 0,1 = 70% do risco
    led2, f2 = fresh(), FakeFeed()
    run(led2, f2, S(1))
    engine.submit_order(led2, order())
    run(led2, f2, S(2), ev_fn=lambda *a: 0.1)
    assert "EV" in events(led2, "skip")[0]["reason"]


def test_position_cap_gives_effective_r():
    led, f = fresh(), FakeFeed()
    run(led, f, S(1))
    engine.submit_order(led, order(stop=9.8, band=[9.9, 10.5], target=10.6))   # risco R$0,20 → 125 ações = R$1.250
    run(led, f, S(2))
    e = events(led, "entry")[0]
    assert e["size_limit"] == "teto" and e["qty"] == 62 and abs(e["r_eff"] - 62 * 0.2 / 25) < 1e-9


def test_us_fractional():
    led, f = fresh(), FakeFeed()
    run(led, f, S(1, "US"), "US")
    engine.submit_order(led, order(book="WB-US", symbol="AAA", d=S(2, "US"), stop=7.0, band=[9.5, 10.5], target=16.0))
    run(led, f, S(2, "US"), "US")
    e = events(led, "entry", "WB-US")[0]
    assert e["qty"] == 0.8333   # US$2,50 / US$3 de risco


# ---------------------------------------------------------------------------- saídas

def test_stop_gap_at_open_and_same_day_both():
    led, f = fresh(), FakeFeed()
    run(led, f, S(1))
    engine.submit_order(led, order(symbol="GAPD3"))
    engine.submit_order(led, order(symbol="BOTH3"))
    f.set("GAPD3", S(3), 8.5, 8.7, 8.4, 8.6)
    f.set("BOTH3", S(3), 10.0, 12.5, 8.5, 10.0)
    run(led, f, S(3))
    x = {e["symbol"]: e for e in events(led, "exit")}
    assert x["GAPD3"]["kind"] == "stop" and x["GAPD3"]["price"] == 8.5
    assert x["BOTH3"]["kind"] == "stop" and x["BOTH3"]["price"] == 9.0


def test_time_stop_25th_session():
    led, f = fresh(), FakeFeed()
    run(led, f, S(1))
    engine.submit_order(led, order())
    last = calendars.add_sessions("BR", S(2), TIME_STOP)
    run(led, f, last)
    x = events(led, "exit")[0]
    assert x["kind"] == "time" and x["date"] == last.isoformat()
    assert len(calendars.sessions("BR", S(2), last)) == TIME_STOP


def test_dividend_and_split():
    led, f = fresh(), FakeFeed()
    run(led, f, S(1))
    engine.submit_order(led, order())
    f.divs[("BR", "AAAA3", S(3))] = 0.5
    run(led, f, S(3))
    b = book(led)
    p = next(iter(b.positions.values()))
    assert abs(p.stop - 8.5) < 1e-9 and abs(p.target - 11.5) < 1e-9 and abs(p.dividends - 12.5) < 1e-9
    f.splits[("BR", "AAAA3", S(4))] = 2.0
    f.set("AAAA3", S(4), 5.0, 5.05, 4.95, 5.0)
    run(led, f, S(4))
    p = next(iter(book(led).positions.values()))
    assert p.qty == 50 and abs(p.stop - 4.25) < 1e-9 and not events(led, "exit")


def test_suspect_split_freezes():
    led, f = fresh(), FakeFeed()
    run(led, f, S(1))
    engine.submit_order(led, order())
    run(led, f, S(2))
    f.set("AAAA3", S(3), 5.0, 5.05, 4.95, 5.0)    # caiu à metade sem evento de desdobramento
    run(led, f, S(3))
    assert not events(led, "exit") and events(led, "data_alert")[0]["kind"] == "suspect_split"


# ---------------------------------------------------------------------------- cotas, CDI, aportes, kill switch

def test_cdi_and_contribution_units():
    led, f = fresh(), FakeFeed()
    f.rate = 0.05
    feb1 = calendars.first_session_of_month("BR", 2026, 2)
    run(led, f, feb1)
    b = book(led)
    n = len(calendars.sessions("BR", START, feb1)) - 1
    nav_before = 2500 * (1.0005 ** n)
    assert abs(b.nav - (nav_before + 250)) < 1e-4
    c = events(led, "contribution")[0]
    assert c["date"] == feb1.isoformat() and abs(c["units"] - 250 / c["nav_unit"]) < 1e-6
    assert abs(b.nav_unit - nav_before / 2500) < 1e-6        # aporte não mexe na cota
    assert not events(led, "cdi", "WB-US") and not events(led, "contribution", "WB-US")


def test_kill_switch_blocks_entries():
    led, f = fresh(), FakeFeed()
    run(led, f, S(1))
    for s in ["K1", "K2", "K3", "K4"]:
        engine.submit_order(led, order(symbol=s, sector=s))
    run(led, f, S(2))
    for s in ["K1", "K2", "K3", "K4"]:
        f.set(s, S(3), 1.5, 1.5, 1.4, 1.45)  # gap através do stop nas 4 posições: −8,5R ≈ −34% do book
    run(led, f, S(3))
    assert book(led).killed and events(led, "kill_switch")
    engine.submit_order(led, order(symbol="NEW3", d=S(4)))
    run(led, f, S(4))
    assert "kill switch" in [e for e in events(led, "skip") if e["symbol"] == "NEW3"][0]["reason"]


# ---------------------------------------------------------------------------- vender, stop, consenso

def test_sell_rules_and_consensus():
    led, f = fresh(), FakeFeed()
    run(led, f, S(1))
    engine.submit_order(led, order())
    engine.submit_order(led, order(book="CONS-BR"))
    run(led, f, S(2))
    pid = next(iter(book(led).positions))
    try:
        engine.submit_sell(led, "WB-BR", pid, 0.9, "teste", S(2))
        raise AssertionError("p acima de p_eq não pode vender")
    except ValueError as e:
        assert "MANTER" in str(e)
    cpid = next(iter(book(led, "CONS-BR").positions))
    for fn in (lambda: engine.submit_sell(led, "CONS-BR", cpid, 0.01, "x", S(2)),
               lambda: engine.submit_stop_raise(led, "CONS-BR", cpid, 9.5, "x", S(2))):
        try:
            fn()
            raise AssertionError("consenso não aceita saída discricionária")
        except ValueError as e:
            assert "só saídas mecânicas" in str(e)
    engine.submit_stop_raise(led, "WB-BR", pid, 9.5, "trailing", S(2))
    sell = engine.submit_sell(led, "WB-BR", pid, 0.1, "tese quebrou", S(2))
    assert sell["exec_date"] == S(3).isoformat()
    f.set("AAAA3", S(3), 10.3, 10.4, 10.2, 10.3)
    run(led, f, S(3))
    x = events(led, "exit")[0]
    assert x["kind"] == "sell" and x["price"] == 10.3
    assert book(led, "CONS-BR").positions            # consenso não segue a venda do dono


def test_idempotent_and_replay():
    led, f = fresh(), FakeFeed()
    run(led, f, S(1))
    engine.submit_order(led, order())
    run(led, f, S(5))
    n = len(led.read())
    out = run(led, f, S(5))
    assert out["processed"] == [] and len(led.read()) == n
    b1, b2 = book(led), engine.load(led).books["WB-BR"]
    assert b1.nav == b2.nav and b1.cash == b2.cash


def test_sector_and_max_positions():
    led, f = fresh(), FakeFeed()
    run(led, f, S(1))
    for s in ["E1", "E2", "E3"]:
        engine.submit_order(led, order(symbol=s, sector="Energia"))
    for s in ["X1", "X2", "X3", "X4"]:
        engine.submit_order(led, order(symbol=s, sector=s, stop=9.8, band=[9.9, 10.5], target=10.6))
    run(led, f, S(2))
    sk = {e["symbol"]: e["reason"] for e in events(led, "skip")}
    assert "setor" in sk["E3"]
    assert len(book(led).positions) == 5 and any("posições" in r for r in sk.values())


def test_kill_reset_does_not_retrigger():
    led, f = fresh(), FakeFeed()
    run(led, f, S(1))
    for s in ["K1", "K2", "K3", "K4"]:
        engine.submit_order(led, order(symbol=s, sector=s))
    run(led, f, S(2))
    for s in ["K1", "K2", "K3", "K4"]:
        f.set(s, S(3), 1.5, 1.5, 1.4, 1.45)
    run(led, f, S(3))
    assert book(led).killed
    engine.kill_reset(led, "WB-BR", "revisado com o Vitor", S(3))
    run(led, f, S(5))
    assert not book(led).killed and len(events(led, "kill_switch")) == 1


def test_frozen_persists_until_unfreeze():
    led, f = fresh(), FakeFeed()
    run(led, f, S(1))
    engine.submit_order(led, order())
    run(led, f, S(2))
    nav0 = book(led).nav
    f.set("AAAA3", S(3), 5.0, 5.05, 4.95, 5.0)
    f.set("AAAA3", S(4), 5.2, 5.3, 5.1, 5.2)    # dia seguinte: +4%, fora da tolerância do detector
    run(led, f, S(4))
    assert not events(led, "exit") and book(led).nav == nav0      # NAV segue no último preço confiável
    pid = next(iter(book(led).positions))
    engine.unfreeze(led, "WB-BR", pid, "queda real", S(4))
    f.set("AAAA3", S(5), 5.3, 5.4, 5.2, 5.3)
    run(led, f, S(5))
    assert events(led, "exit")[0]["kind"] == "stop"


def test_stop_raise_not_retroactive():
    led, f = fresh(), FakeFeed()
    run(led, f, S(1))
    engine.submit_order(led, order())
    run(led, f, S(2))
    pid = next(iter(book(led).positions))
    ev = engine.submit_stop_raise(led, "WB-BR", pid, 9.8, "trailing", S(2))
    assert ev["exec_date"] == S(3).isoformat()
    try:
        engine.submit_stop_raise(led, "WB-BR", pid, 9.9, "retroativo", S(1))
        raise AssertionError("decisão retroativa deveria falhar")
    except ValueError as e:
        assert "retroativa" in str(e)
    f.set("AAAA3", S(3), 10.0, 10.1, 9.85, 10.0)   # mínima 9,85: acima do novo stop
    run(led, f, S(3))
    assert book(led).positions[pid].stop == 9.8 and not events(led, "exit")


def test_open_risk_net_of_dividends():
    led, f = fresh(), FakeFeed()
    run(led, f, S(1))
    engine.submit_order(led, order())
    f.divs[("BR", "AAAA3", S(3))] = 1.0
    run(led, f, S(3))
    from desk.books import open_risk
    assert abs(open_risk(book(led)) - 25.0) < 1e-9


def test_entries_by_ev_and_no_duplicate_ticker():
    led, f = fresh(), FakeFeed()
    run(led, f, S(1))
    for i in range(10):
        engine.submit_order(led, order(book="CONS-BR", symbol=f"C{i}", sector=f"S{i}", stop=9.8, band=[9.9, 10.5],
                                       target=10.6, p=0.30 + i * 0.01))
    engine.submit_order(led, order(symbol="DUP3", d=S(2)))
    engine.submit_order(led, order(symbol="DUP3", d=S(3), order_id="WB-BR-dup"))
    run(led, f, S(2), ev_fn=lambda m, s, p, rr, mm: p)            # EV = p: as de maior p têm prioridade
    held = {p.symbol for p in book(led, "CONS-BR").positions.values()}
    assert held and all(int(s[1:]) >= 10 - len(held) for s in held)   # entraram as do topo
    run(led, f, S(3))
    assert "já há posição" in [e for e in events(led, "skip") if e["order_id"] == "WB-BR-dup"][0]["reason"]


def test_p_equilibrium_and_cdi_bank_days():
    assert abs(engine.p_equilibrium(11.98, 9.0, 12.0) - 2.98 / 3) < 1e-12
    led, f = fresh(), FakeFeed()
    f.rate = 0.05
    fri, mon = S(5), S(6)
    assert (fri.weekday(), mon.weekday()) == (4, 0)
    f.extra_cdi = [("2026-01-10", 0.05)]          # finge um dia útil bancário sem pregão na B3
    run(led, f, mon)
    c = [e for e in events(led, "cdi") if e["date"] == mon.isoformat()][0]
    assert len(c["rates"]) == 2 and abs(c["amount"] - c["base"] * (1.0005 ** 2 - 1)) < 1e-6

def test_late_dividends_open_and_closed():
    led, f = fresh(), FakeFeed()
    run(led, f, S(1))
    engine.submit_order(led, order())
    engine.submit_order(led, order(symbol="BBBB3", sector="Bancos"))
    f.set("BBBB3", S(4), 12.1, 12.2, 12.0, 12.1)        # BBBB3 sai no alvo (gap) em S(4)
    run(led, f, S(5))                                    # o Yahoo ainda não publicou os proventos de S(3)
    assert not events(led, "dividend")
    f.divs[("BR", "AAAA3", S(3))] = 0.5
    f.divs[("BR", "BBBB3", S(3))] = 0.4
    run(led, f, S(6))
    d = events(led, "dividend")[0]
    assert d["late"] and d["ex_date"] == S(3).isoformat() and d["date"] == S(6).isoformat()
    p = next(iter(book(led).positions.values()))
    assert abs(p.stop - 8.5) < 1e-9 and abs(p.dividends - 12.5) < 1e-9
    c = events(led, "dividend_closed")[0]
    assert c["symbol"] == "BBBB3" and abs(c["amount"] - 0.4 * 25) < 1e-9
    run(led, f, S(8))
    assert len(events(led, "dividend")) == 1 and len(events(led, "dividend_closed")) == 1   # sem crédito duplo


def test_late_dividend_after_split_and_after_stop_raise():
    led, f = fresh(), FakeFeed()
    run(led, f, S(1))
    engine.submit_order(led, order())
    run(led, f, S(2))                                    # 25 ações a R$10, stop 9
    pid = next(iter(book(led).positions))
    f.set("AAAA3", S(3), 9.5, 9.6, 9.4, 9.5)             # data-ex de R$0,50 em S(3); Yahoo ainda não publicou
    f.splits[("BR", "AAAA3", S(4))] = 2.0
    f.set("AAAA3", S(4), 4.75, 4.8, 4.7, 4.75)
    run(led, f, S(4))
    engine.submit_stop_raise(led, "WB-BR", pid, 4.6, "trailing olhando preço ex", S(4))
    f.divs[("BR", "AAAA3", S(3))] = 0.5                  # o feed devolve na escala da data-ex
    f.set("AAAA3", S(5), 4.75, 4.8, 4.7, 4.75)
    run(led, f, S(5))
    d = events(led, "dividend")[0]
    assert abs(d["amount"] - 12.5) < 1e-9 and abs(d["per_share"] - 0.25) < 1e-9   # 25 × 0,50 = 50 × 0,25
    p = book(led).positions[pid]
    assert p.qty == 50 and abs(p.target - (6.0 - 0.25)) < 1e-9
    assert abs(p.stop - 4.6) < 1e-9                       # stop elevado depois da data-ex não é rebaixado


def test_mechanical_book_ignores_ev_filter_and_is_mechanical():
    led, f = fresh(), FakeFeed()
    engine.submit_order(led, order(book="WB-BR"))
    engine.submit_order(led, order(book="MEC-W-BR"))
    engine.submit_order(led, order(book="MEC-C-BR", setup="C", symbol="BBBB3", atr14=0.5))
    run(led, f, S(2), ev_fn=lambda *a: 0.05)                       # EV abaixo de +0,2R
    assert not book(led, "WB-BR").positions                        # trader: pulado pelo EV
    assert book(led, "MEC-W-BR").positions and book(led, "MEC-C-BR").positions
    assert book(led, "MEC-W-BR").params["setup"] == "W"
    pid = next(iter(book(led, "MEC-W-BR").positions))
    try:
        engine.submit_sell(led, "MEC-W-BR", pid, 0.01, "x", S(2))
    except ValueError as e:
        assert "só saídas mecânicas" in str(e)
    else:
        raise AssertionError("book mecânico aceitou VENDER")


def test_m_recomputed_at_open_with_atr():
    led, f = fresh(), FakeFeed()
    seen = []
    engine.submit_order(led, order(atr14=0.25))                    # abre a 10,0: risco 1,0 = 4 ATR
    run(led, f, S(2), ev_fn=lambda m, s, p, rr, mm: seen.append(mm) or 0.5)
    assert seen == [4.0], seen


def test_crash_day_does_not_freeze_as_suspect_split():
    """Item 7.2 (2026-12-08): queda de 50% em dia de crash forte do índice (15%, razão <= 4x) gera aviso sem congelar;
    em crash menor (9%, razão > 4x), ainda congela como split suspeito."""
    led, f = fresh(), FakeFeed()
    run(led, f, S(1))
    engine.submit_order(led, order())
    f.set("BOVA11", S(2), 100.0, 101.0, 99.0, 100.0)
    run(led, f, S(2))                                              # entra em AAAA3 a 10, stop 9
    f.set("BOVA11", S(3), 85.0, 86.0, 84.0, 85.0)                  # índice abre -15% (crash sistêmico, 50/15 <= 4x)
    f.set("AAAA3", S(3), 5.0, 5.1, 4.9, 5.0)                       # -50% compatível com split 2:1, mas é dia de crash
    run(led, f, S(3))
    alerts = events(led, "data_alert")
    assert any(a["kind"] == "crash_day_move" for a in alerts), alerts
    assert not any(a["kind"] == "suspect_split" for a in alerts), alerts
    exits = events(led, "exit")
    assert exits and exits[0]["kind"] == "stop" and exits[0]["price"] == 5.0, exits

    # Caso 2: índice cai 9% na abertura mas ação cai 50% (> 4x o índice) -> ainda congela como split suspeito
    led2, f2 = fresh(), FakeFeed()
    run(led2, f2, S(1))
    engine.submit_order(led2, order())
    f2.set("BOVA11", S(2), 100.0, 101.0, 99.0, 100.0)
    run(led2, f2, S(2))
    f2.set("BOVA11", S(3), 91.0, 92.0, 90.0, 91.0)
    f2.set("AAAA3", S(3), 5.0, 5.1, 4.9, 5.0)
    run(led2, f2, S(3))
    assert any(a["kind"] == "suspect_split" for a in events(led2, "data_alert"))
    assert not events(led2, "exit")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
