"""Testes do passo de revisões de domingo (sem rede). Rodar: python tests/test_reviews.py"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.test_watch import FakeFS, Q, _loader, _setup  # noqa: E402
from tests.test_monthly import _ticket  # noqa: E402
from desk.fundamental import carren_fund, mecfund, reviews, watch  # noqa: E402

D = date.fromisoformat
KC = [{"metric": "operating_margin", "op": "<", "value": 0.10}]


def _kill_aviso(C, cm_kill=False, period="2027-03-31", known="2027-05-01", today="2027-05-03"):
    flag = Q(period, known, operating_margin=0.05, gross_margin=0.4, revenue_ttm_yoy=0.1, flags=["ebit_aprox_lair"])
    lg, feed, entry = _setup(C, wb=[_ticket(symbol="AAA", p=0.60, kill_criteria=KC)],
                             cm=[_ticket(symbol="BBB", p=0.58, **({"kill_criteria": KC} if cm_kill else {}))])
    fs = {"AAA": FakeFS([flag]), "BBB": FakeFS([flag])}
    watch.check(lg, "US", D(today), _loader(fs))
    return lg, feed


def _pid(lg, symbol):
    return next(k for k, r in reviews.open_reviews(lg.read()).items() if r["symbol"] == symbol)


def test_vender_fecha_a_revisao_e_o_motor_executa():
    lg, feed = _kill_aviso("2027-04-25")
    pid = _pid(lg, "AAA")
    assert reviews.open_reviews(lg.read())[pid]["authors"] == ["WB"]
    res = reviews.decide(lg, "WB", {"decisions": [{"pos_id": pid, "decision": "VENDER", "p_updated": 0.30,
                                                   "reason": "margem abaixo do kill, mesmo com o aviso"}]}, "m", D("2027-05-09"))
    assert res == {"ok": True, "trader": "WB", "decisions": 1}, res
    out = reviews.close(lg, D("2027-05-09"))
    assert out["sells"] == 1 and out["closed"] == 1, out
    ev = lg.read()
    (so,) = [e for e in ev if e["type"] == "sell_order"]
    assert so["kind"] == "revisao" and so["fraction"] == 1.0 and so["exec_date"] == "2027-05-10"
    assert not watch.pending_reviews(ev) and not reviews.open_reviews(ev)
    mecfund.process(lg, "US", D("2027-05-10"), feed)
    (ex,) = [e for e in lg.read() if e["type"] == "exit"]
    assert ex["symbol"] == "AAA" and ex["kind"] == "revisao"
    assert reviews.close(lg, D("2027-05-16"))["closed"] == 0        # nada mais aberto


def test_validacao_e_quem_nao_decide_mantem():
    lg, _ = _kill_aviso("2027-05-30", True, "2027-06-30", "2027-08-02", "2027-08-04")
    a, b = _pid(lg, "AAA"), _pid(lg, "BBB")
    bad = reviews.decide(lg, "CM", {"decisions": [{"pos_id": a, "decision": "VENDER", "p_updated": 0.2, "reason": "x"}]}, "g")
    assert not bad["ok"] and any("não tem revisão aberta sua" in e for e in bad["errors"]) \
        and any(f"falta a decisão sobre {b}" in e for e in bad["errors"]), bad
    bad = reviews.decide(lg, "WB", {"decisions": [{"pos_id": a, "decision": "SEGURAR", "p_updated": 1.5, "reason": ""}]}, "m")
    assert not bad["ok"] and len(bad["errors"]) == 3, bad
    assert not [e for e in lg.read() if e["type"] == "watch_review_decision"]     # recusa não grava nada
    d = {"pos_id": a, "decision": "TRIM", "p_updated": 0.4, "reason": "x"}       # [C13] decisão repetida no envio
    bad = reviews.decide(lg, "WB", {"decisions": [d, dict(d, decision="VENDER")]}, "m")
    assert not bad["ok"] and any("repetida" in e for e in bad["errors"]), bad
    assert not [e for e in lg.read() if e["type"] == "watch_review_decision"]
    assert reviews.decide(lg, "WB", {"decisions": [{"pos_id": a, "decision": "TRIM", "p_updated": 0.4,
                                                    "reason": "metade fora até o próximo balanço"}]}, "m")["ok"]
    again = reviews.decide(lg, "WB", {"decisions": [{"pos_id": a, "decision": "VENDER", "p_updated": 0.2, "reason": "x"}]}, "m")
    assert not again["ok"] and "já decidiu" in again["errors"][0]
    out = reviews.close(lg, D("2027-08-08"))       # a Carren não decidiu BBB: só fecha com --force e motivo
    assert not out["ok"] and out["missing"] == {b: ["CM"]}, out
    out = reviews.close(lg, D("2027-08-08"), force=True, reason="Carren fora do ar no domingo")
    assert out == {"ok": True, "closed": 2, "sells": 1, "missing": {b: ["CM"]}}, out
    ev = lg.read()
    (so,) = [e for e in ev if e["type"] == "sell_order"]
    assert so["pos_id"] == a and so["fraction"] == 0.5
    cl = {e["pos_id"]: e for e in ev if e["type"] == "watch_review_close"}
    assert cl[b]["fraction"] == 0.0 and cl[b]["exec_date"] is None and cl[b]["note"]
    assert not watch.pending_reviews(ev)


def test_segunda_revisao_da_mesma_posicao_pede_decisao_nova():
    lg, feed = _kill_aviso("2027-07-25", False, "2027-09-30", "2027-11-01", "2027-11-03")
    a = _pid(lg, "AAA")
    assert reviews.decide(lg, "WB", {"decisions": [{"pos_id": a, "decision": "TRIM", "p_updated": 0.4,
                                                    "reason": "metade fora"}]}, "m", D("2027-11-07"))["ok"]
    assert reviews.close(lg, D("2027-11-07"))["sells"] == 1
    # novo trimestre, novo kill com aviso na mesma posição: a decisão antiga não vale
    fs = {"AAA": FakeFS([Q("2027-12-31", "2028-02-10", operating_margin=0.04, gross_margin=0.4, revenue_ttm_yoy=0.1,
                           flags=["ebit_aprox_lair"])])}
    from desk.fundamental import mecfund
    from desk import calendars
    mecfund.process(lg, "US", calendars.next_session("US", D("2027-11-08"), include_today=True), feed)
    watch.check(lg, "US", D("2028-02-11"), _loader(fs))
    rv = reviews.open_reviews(lg.read())
    assert a in rv and rv[a]["decisions"] == {}, rv
    out = reviews.close(lg, D("2028-02-13"))
    assert not out["ok"]                                   # sem decisão nova, não fecha (e não repete o TRIM)
    assert len([e for e in lg.read() if e["type"] == "sell_order"]) == 1


def test_ponte_da_carren_nas_revisoes():
    lg, _ = _kill_aviso("2027-06-27", True, "2027-09-30", "2027-11-01", "2027-11-03")
    b = _pid(lg, "BBB")
    seen = []

    def caller(prompt):
        seen.append(prompt)
        if len(seen) == 1:
            return "sem json"
        return '```json\n{"decisions": [{"pos_id": "%s", "decision": "MANTER", "p_updated": 0.5, ' \
               '"reason": "aviso de EBIT aproximado; espero o próximo balanço"}]}\n```' % b
    res = carren_fund.run_reviews(lg, caller)
    assert res["ok"] and res["attempts"] == 2, res
    assert b in seen[0] and "AAA" not in seen[0].split("Etapa:")[1], "a Carren só vê as revisões dela"
    assert "recusou" in seen[1]
    assert carren_fund.run_reviews(lg, caller)["skipped"]
    (d,) = [e for e in lg.read() if e["type"] == "watch_review_decision"]
    assert d["trader"] == "CM" and d["decision"] == "MANTER"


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
