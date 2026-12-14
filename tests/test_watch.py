"""Testes da vigilância de balanços dos books FUND (sem rede). Rodar: python tests/test_watch.py"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.test_blind import _run_to_final  # noqa: E402  (mesmas pastas temporárias)
from tests.test_mecfund import FakeFeed  # noqa: E402
from tests.test_monthly import _ticket  # noqa: E402
from desk.fundamental import blind, mecfund, watch  # noqa: E402

D = date.fromisoformat


class FakeFS:
    def __init__(self, quarters):
        self.q = sorted(quarters, key=lambda x: x["period_end"])

    def history(self, as_of, n=8):
        return [x for x in self.q if x["known_since"] <= as_of.isoformat()][-n:]

    def latest(self, as_of):
        h = self.history(as_of, 1)
        return h[-1] if h else None


def Q(end, known, **m):
    return {"period_end": end, "known_since": known, "flags": m.pop("flags", []), **m}


def _setup(C, wb=None, cm=None, closes=None):
    wb = wb or [_ticket(symbol="AAA", p=0.60)]
    cm = cm or [_ticket(symbol="BBB", p=0.58)]
    lg = _run_to_final(C, wb, cm)
    blind.final(lg, C, adtv_fn=lambda m, d: {})
    entry = next(e for e in lg.read() if e["type"] == "monthly_open")["entry_date"]["US"]
    feed = FakeFeed()
    for s in ("AAA", "BBB", "CCC"):
        feed.path(s, D(entry), (closes or {}).get(s, [50.0] * 300), market="US")
    mecfund.process(lg, "US", D(entry), feed)
    return lg, feed, D(entry)


def _loader(by_symbol):
    def f(market, symbols, today):
        return {s: by_symbol.get(s, KeyError(s)) for s in symbols}
    return f


def test_kill_limpo_vende_e_marcos_resolvem():
    lg, feed, entry = _setup("2027-01-03")
    fs = {"AAA": FakeFS([Q("2026-12-31", "2027-02-10", gross_margin=0.34, revenue_ttm_yoy=0.08, operating_margin=0.20),
                         Q("2027-03-31", "2027-05-01", gross_margin=0.33, revenue_ttm_yoy=0.12, operating_margin=0.21)]),
          "BBB": FakeFS([Q("2027-03-31", "2027-05-02", gross_margin=0.40, revenue_ttm_yoy=0.05, operating_margin=0.15)])}
    today = D("2027-05-03")
    res = watch.check(lg, "US", today, _loader(fs))
    assert res["events"]["sell_order"] == 1 and res["events"]["watch_filing"] == 2, res
    ev = lg.read()
    (so,) = [e for e in ev if e["type"] == "sell_order"]
    assert so["kind"] == "kill" and so["exec_date"] == "2027-05-04" and "gross_margin" in so["reason"]
    ms = {(e["ticket_id"].split("-")[-1], e["index"]): e["outcome"] for e in ev if e["type"] == "watch_milestone"}
    # o dossiê termina no 3T26: o marco é decidido pelo 4T26 (2026-12-31), publicado depois da entrada.
    # Decisão 29, na ordem: receita TTM a/a > 12% e margem operacional > 18% (padronizados, do dossiê), margem bruta
    # ≥ 39% (variante). AAA: 8% (0), 20% (1), 34% (0). BBB: 5% (0), 15% (0), 40% (1).
    assert ms == {("AAA", 0): 0, ("AAA", 1): 1, ("AAA", 2): 0, ("BBB", 0): 0, ("BBB", 1): 0, ("BBB", 2): 1}, ms
    assert {e["period_end"] for e in ev if e["type"] == "watch_milestone" and "AAA" in e["ticket_id"]} == {"2026-12-31"}
    # segunda rodada no mesmo dia: nada novo
    again = watch.check(lg, "US", today, _loader(fs))
    assert sum(again["events"].values()) == 0, again
    # o motor executa a venda na abertura seguinte
    mecfund.process(lg, "US", D("2027-05-04"), feed)
    (ex,) = [e for e in lg.read() if e["type"] == "exit"]
    assert ex["kind"] == "kill" and ex["symbol"] == "AAA"
    assert not watch.pending_reviews(lg.read())        # venda limpa não pede decisão


def test_autor_do_kill_vem_do_ticket_e_nao_do_formato_do_id():
    """[C13] O autor de cada ticket vem do ticket revelado (campo trader), não da 4ª parte do ticket_id."""
    lg, feed, entry = _setup("2027-01-03")
    real = watch.watchlist

    def short_ids(events, market):          # ids sem o prefixo de data: o split("-")[3] antigo não acha o autor
        pos, tks = real(events, market)
        ren = {tid: tid.split("-", 3)[3] for tid in tks}
        for _, p in pos:
            p.meta["tickets"] = [ren.get(t, t) for t in p.meta.get("tickets", [])]
        return pos, {ren[t]: v for t, v in tks.items()}
    fs = {"AAA": FakeFS([Q("2026-12-31", "2027-02-10", gross_margin=0.34, revenue_ttm_yoy=0.08),
                         Q("2027-03-31", "2027-05-01", gross_margin=0.33, revenue_ttm_yoy=0.12)])}
    watch.watchlist = short_ids
    try:
        res = watch.check(lg, "US", D("2027-05-03"), _loader(fs))
    finally:
        watch.watchlist = real
    assert res["events"].get("sell_order") == 1, res
    (so,) = [e for e in lg.read() if e["type"] == "sell_order"]
    assert so["kind"] == "kill" and so["fraction"] == 1.0


def test_kill_com_aviso_abre_revisao_sem_vender():
    kc = [{"metric": "operating_margin", "op": "<", "value": 0.10}]
    lg, _, _ = _setup("2027-01-31", wb=[_ticket(symbol="AAA", p=0.60, kill_criteria=kc)])
    fs = {"AAA": FakeFS([Q("2027-03-31", "2027-05-01", operating_margin=0.05, gross_margin=0.4,
                           revenue_ttm_yoy=0.1, flags=["ebit_aprox_lair"])])}
    watch.check(lg, "US", D("2027-05-03"), _loader(fs))
    ev = lg.read()
    assert not [e for e in ev if e["type"] == "sell_order"]
    (rv,) = watch.pending_reviews(ev)
    assert rv["kind"] == "kill_aviso" and rv["book"] == "FUND-US"


def test_queda_de_20_e_preco_justo_abrem_revisao():
    path = [50.0, 50.0, 39.0] + [39.0] * 20 + [63.0] * 10
    lg, feed, entry = _setup("2027-02-28", closes={"AAA": path})
    from desk import calendars
    days = calendars.sessions("US", entry, D("2030-01-01"))
    mecfund.process(lg, "US", days[2], feed)
    watch.check(lg, "US", days[2], _loader({}))
    kinds = [r["kind"] for r in watch.pending_reviews(lg.read())]
    assert kinds == ["queda_20"], kinds
    mecfund.process(lg, "US", days[25], feed)
    watch.check(lg, "US", days[25], _loader({}))
    kinds = sorted(r["kind"] for r in watch.pending_reviews(lg.read()))
    assert kinds == ["alvo", "queda_20"], kinds          # preço 63 ≥ preço justo 62 do ticket
    watch.check(lg, "US", days[25], _loader({}))
    assert len(watch.pending_reviews(lg.read())) == 2   # cada gatilho uma vez só


def test_kill_de_um_autor_vende_so_a_parte_dele_e_queda_com_dias_pulados():
    kc = [{"metric": "gross_margin", "op": "<", "value": 0.36}]
    path = [50.0, 50.0, 39.0] + [39.0] * 40
    lg, feed, entry = _setup("2027-04-25", wb=[_ticket(symbol="AAA", p=0.60, kill_criteria=kc)],
                             cm=[_ticket(symbol="AAA", p=0.58)], closes={"AAA": path})
    from desk import calendars
    days = calendars.sessions("US", entry, D("2030-01-01"))
    mecfund.process(lg, "US", days[5], feed)            # a rotina ficou dias sem rodar: a queda foi no 3º pregão
    watch.check(lg, "US", days[5], _loader({}))
    (rv,) = watch.pending_reviews(lg.read())
    assert rv["kind"] == "queda_20" and rv["key"].endswith(days[2].isoformat()), rv
    fs = {"AAA": FakeFS([Q("2027-06-30", "2027-08-02", gross_margin=0.30, revenue_ttm_yoy=0.1)])}
    watch.check(lg, "US", D("2027-08-03"), _loader(fs))
    (so,) = [e for e in lg.read() if e["type"] == "sell_order"]
    assert so["fraction"] == 0.5 and so["exit_authors"] == ["WB"], so
    (p,) = mecfund.replay(lg.read()).books["FUND-US"].positions.values()
    assert p.meta["authors"] == ["CM"]                  # o resto da posição fica com a Carren


def test_kill_com_aviso_num_trimestre_anterior_da_janela_vai_para_revisao():
    kc = [{"metric": "operating_margin", "op": "<", "value": 0.10, "consecutive_quarters": 2}]
    lg, _, _ = _setup("2027-05-30", wb=[_ticket(symbol="AAA", p=0.60, kill_criteria=kc)])
    fs = {"AAA": FakeFS([Q("2027-06-30", "2027-08-02", operating_margin=0.05, gross_margin=0.4, revenue_ttm_yoy=0.1,
                           flags=["ebit_aprox_lair"]),
                         Q("2027-09-30", "2027-11-01", operating_margin=0.04, gross_margin=0.4, revenue_ttm_yoy=0.1)])}
    watch.check(lg, "US", D("2027-11-03"), _loader(fs))
    ev = lg.read()
    assert not [e for e in ev if e["type"] == "sell_order"]
    (rv,) = watch.pending_reviews(ev)
    assert rv["kind"] == "kill_aviso" and rv["value"] == 0.04 and rv["period_end"] == "2027-09-30"


def test_marco_anulado_sem_balanco_em_150_dias_e_erro_nao_anula():
    lg, _, entry = _setup("2027-03-28")
    old = {"AAA": FakeFS([Q("2026-12-31", "2027-02-10", gross_margin=0.4, revenue_ttm_yoy=0.1)]),
           "BBB": FakeFS([Q("2026-12-31", "2027-02-10", gross_margin=0.4, revenue_ttm_yoy=0.1)])}
    late = D("2027-09-30")
    res = watch.check(lg, "US", late, _loader({"AAA": old["AAA"]}))    # BBB com erro de leitura
    assert "BBB" in res["errors"]
    ms = [e for e in lg.read() if e["type"] == "watch_milestone"]
    assert {e["ticket_id"].split("-")[-1] for e in ms} == {"AAA"} and all(e["status"] == "anulado" for e in ms)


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
