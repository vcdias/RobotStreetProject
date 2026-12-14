"""Testes do ciclo de domingo (desk/sunday.py). Rodar: python tests/test_sunday.py"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from desk import carren, engine, sunday  # noqa: E402
from desk.ledger import Ledger  # noqa: E402

CYCLE = date(2026, 11, 29)
C = CYCLE.isoformat()


def fake_scan(market: str, cycle: date) -> dict:
    uni = {"BR": {"WEGE3": {"cls": "ACAO", "sector": "Industrial", "name": "WEG", "close": 50.0, "atr14": 1.5,
                            "adtv20": 300_000_000, "tier": "alto"}},
           "US": {"AAPL": {"cls": "ACAO", "sector": "Technology", "name": "Apple", "close": 200.0, "atr14": 5.0,
                           "adtv20": 10_000_000_000, "tier": "alto"},
                  "MSFT": {"cls": "ACAO", "sector": "Technology", "name": "Microsoft", "close": 400.0, "atr14": 8.0,
                           "adtv20": 9_000_000_000, "tier": "alto"}}}[market]
    cands = ([{"symbol": "WEGE3", "setup": "C", "cls": "ACAO", "sector": "Industrial", "close": 50.0, "atr14": 1.5,
               "band": [49.25, 50.45], "default_stop": 47.0, "default_target": 56.0, "base_rate_default": None,
               "earnings": None, "earnings_blackout": None}] if market == "BR" else
             [{"symbol": "AAPL", "setup": "W", "cls": "ACAO", "sector": "Technology", "close": 200.0, "atr14": 5.0,
               "band": [197.5, 202.5], "default_stop": 190.0, "default_target": 220.0, "base_rate_default": None,
               "earnings": None, "earnings_blackout": False}])
    return {"market": market, "asof": "2026-11-27", "universe_asof": "2026-11-27", "universe_lookahead": False,
            "universe_size": len(uni), "regime": "acima_MM200", "regime_label": "teste",
            "blackout_window": ["2026-11-27", "2026-12-07"], "stale_symbols": 0, "candidates": cands,
            "base_rates": {"W": [], "C": []}, "universe": uni,
            "earnings_us": {"MSFT": "2026-12-03"} if market == "US" else {}, "earnings_synced": market == "US"}


def outlook():
    return {"BR": "BOVA11 abaixo da MM200.", "US": "SPY em alta.",
            "predictions": [{"text": "CDI acima de 13% em 2026-12-10", "series": "CDI", "op": ">", "level": 13.0,
                             "p": 0.8, "resolve_by": "2026-12-10"},
                            {"text": "^VIX > 20 em 2026-12-20", "series": "^VIX", "op": ">", "level": 20.0,
                             "p": 0.3, "resolve_by": "2026-12-20"}]}


SHADOW_FORECASTS = [
    {"shadow_id": f"{C}-SH-US-W-AAPL", "p": 0.35},
    {"shadow_id": f"{C}-SH-BR-C-WEGE3", "p": 0.28},
]

WB_DRAFT = {"outlook": outlook(), "shadow_forecasts": SHADOW_FORECASTS, "memory_review": "nada ainda", "reviews": [],
            "tickets": [{"book": "WB-US", "symbol": "AAPL", "thesis": "Rompimento com volume.", "band": [197.5, 202.5],
                         "stop": 190.0, "target": 220.0, "p_base": 0.61, "dp_macro": 0.0,
                         "adjust_reason": "base 0,35 + momentum", "kill_criteria": "perder 195", "pre_mortem": "falso rompimento"}],
            "nothing": [{"book": "WB-BR", "reason": "sem rompimento limpo", "best_rejected": "nenhum elegível"}],
            "post_mortems": []}
CM_DRAFT = {"outlook": outlook(), "shadow_forecasts": SHADOW_FORECASTS, "memory_review": "nada ainda", "reviews": [],
            "tickets": [{"book": "CM-BR", "symbol": "WEGE3", "thesis": "Recuo na MM50.", "band": [49.25, 50.45],
                         "stop": 47.0, "target": 56.0, "p_base": 0.33, "dp_macro": -0.02, "adjust_reason": "base 0,33 − macro",
                         "kill_criteria": "fechar abaixo de 47,5", "pre_mortem": "tendência quebra",
                         "earnings_date": None, "earnings_source": "RI: próximo resultado em fevereiro"}],
            "nothing": [{"book": "CM-US", "reason": "nada no setup", "best_rejected": "nenhum elegível"}],
            "post_mortems": []}
TID_WB, TID_CM = f"{C}-WB-US-AAPL", f"{C}-CM-BR-WEGE3"


class Env:
    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        os.environ["ROBOTSTREET_CYCLES"] = str(t / "cycles")
        os.environ["ROBOTSTREET_VAULT"] = str(t / "vault")
        self.led = Ledger(t / "ledger.jsonl")
        engine.init_books(self.led, date(2026, 11, 30))
        sunday.open_cycle(self.led, CYCLE, fake_scan)
        return self

    def __exit__(self, *a):
        os.environ.pop("ROBOTSTREET_CYCLES", None)
        os.environ.pop("ROBOTSTREET_VAULT", None)
        self.tmp.cleanup()


def expect_error(fn, text):
    try:
        fn()
    except sunday.CycleError as e:
        assert text in str(e), str(e)
        return
    raise AssertionError(f"esperava erro com {text!r}")


def ok(r):
    assert r.get("ok"), r
    return r


def test_full_cycle_blind_and_atomic():
    with Env() as env:
        led = env.led
        expect_error(lambda: sunday.submit(led, C, "draft", "CM", CM_DRAFT), "orquestra")
        ok(sunday.submit(led, C, "draft", "WB", WB_DRAFT))
        ok(sunday.submit(led, C, "draft", "CM", CM_DRAFT))
        expect_error(lambda: sunday.submit(led, C, "draft", "WB", WB_DRAFT), "um envio por etapa")
        expect_error(lambda: sunday.submit(led, C, "critique", "WB", {"critiques": []}), "etapa draft")
        # nada com p no ledger ou na pasta pública antes do final
        text = led.path.read_text(encoding="utf-8")
        assert "0.61" not in text and "0.31" not in text and "adjust_reason" not in text
        r = sunday.advance(led, C)
        assert r["next"] == "critique", r
        pub = json.loads((Path(os.environ["ROBOTSTREET_CYCLES"]) / C / "tickets_redacted.json").read_text(encoding="utf-8"))
        assert {t["ticket_id"] for t in pub["tickets"]} == {TID_WB, TID_CM}
        pub_text = (Path(os.environ["ROBOTSTREET_CYCLES"]) / C / "tickets_redacted.json").read_text(encoding="utf-8")
        for leak in ("gap_pp", "0.61", "0.31", "0.33", "p_base", "dp_macro", "adjust_reason", '"ev"', "p_min"):
            assert leak not in pub_text, leak
        ok(sunday.submit(led, C, "critique", "WB", {"critiques": [{"ticket_id": TID_CM, "p_critico": 0.25,
                                                                   "steelman": "WEGE3 caiu 8% em 5 pregões. A MM50 já cedeu duas vezes."}]}))
        bad = sunday.submit(led, C, "critique", "CM", {"critiques": [{"ticket_id": TID_CM, "p_critico": 0.4, "steelman": "x"}]})
        assert not bad["ok"] and "não é ticket a criticar" in bad["errors"][0]
        ok(sunday.submit(led, C, "critique", "CM", {"critiques": [{"ticket_id": TID_WB, "p_critico": 0.45,
                                                                   "steelman": "Rompimentos falham 60% das vezes nesse regime. O volume caiu 30%."}]}))
        sunday.advance(led, C)
        steel = (Path(os.environ["ROBOTSTREET_CYCLES"]) / C / "steelman.json").read_text(encoding="utf-8")
        assert "p_critico" not in steel and "0.45" not in steel
        # update: revise sem fato novo é recusado; keep com p diferente também; p_post > p_pre recusado (Item 12.3)
        r = sunday.submit(led, C, "update", "WB", {"updates": [{"ticket_id": TID_WB, "action": "revise", "p_post": 0.5}]})
        assert not r["ok"] and "fato novo" in r["errors"][0]
        r = sunday.submit(led, C, "update", "WB", {"updates": [{"ticket_id": TID_WB, "action": "keep", "p_post": 0.5}]})
        assert not r["ok"] and "revise" in r["errors"][0]
        r = sunday.submit(led, C, "update", "WB", {"updates": [{"ticket_id": TID_WB, "action": "revise", "p_post": 0.70,
                                                                "new_fact": "volume subiu"}]})
        assert not r["ok"] and "não pode subir" in r["errors"][0], r
        ok(sunday.submit(led, C, "update", "WB", {"updates": [{"ticket_id": TID_WB, "action": "revise", "p_post": 0.58,
                                                               "stop": 191.0, "new_fact": "volume caiu 30%"}]}))
        ok(sunday.submit(led, C, "update", "CM", {"updates": [{"ticket_id": TID_CM, "action": "keep"}]}))
        r = sunday.advance(led, C)
        assert r["next"] == "recritique", r
        upd = json.loads((Path(os.environ["ROBOTSTREET_CYCLES"]) / C / "updates.json").read_text(encoding="utf-8"))
        assert upd["recritique"] == [{"ticket_id": TID_WB, "trader": "WB"}] and "p_post" not in json.dumps(upd)
        # só a Carren precisa re-criticar: ela pode enviar sem o orquestrador
        ok(sunday.submit(led, C, "recritique", "CM", {"critiques": [{"ticket_id": TID_WB, "p_critico": 0.5}]}))
        sunday.advance(led, C)
        r = sunday.advance(led, C)
        assert r["orders"] == 2 and r["tickets"] == {"ordered": 1, "passed": 1, "withdrawn": 0}, r
        evs = led.read()
        assert led.verify()["ok"]
        fin = next(e for e in evs if e["type"] == "cycle_final")
        t_wb = next(t for t in fin["tickets"] if t["ticket_id"] == TID_WB)
        assert t_wb["p_pre"] == 0.61 and t_wb["p_post"] == 0.58 and t_wb["p_critico"] == 0.45 and t_wb["p_critico_final"] == 0.5
        assert t_wb["stop"] == 191.0
        cons = {c["ticket_id"]: c for c in fin["consensus"]}
        assert cons[TID_WB]["status"] == "ordered" and cons[TID_WB]["p_cons"] == 0.54
        assert cons[TID_CM]["status"] == "passed"
        assert fin["decisions"]["WB-BR"]["FAZER_NADA"]["reason"] == "sem rompimento limpo"
        assert fin["decisions"]["WB-US"]["COMPRAR"] == ["AAPL"]
        assert len(fin["predictions"]) == 4
        assert len(fin["shadow_forecasts"]) == 4  # 2 shadow candidates x 2 traders
        reveals = [e for e in evs if e["type"] == "cycle_reveal"]
        assert all(sunday.commitment(e["doc"], e["salt"]) == e["commit"] for e in reveals)
        st = engine.load(led)
        o = st.books["WB-US"].pending[f"WB-US-2026-11-30-AAPL"]
        assert o["p"] == 0.58 and o["stop"] == 191.0 and o["ticket_id"] == TID_WB
        assert st.books["CONS-US"].pending["CONS-US-2026-11-30-AAPL"]["p"] == 0.54
        assert (Path(os.environ["ROBOTSTREET_CYCLES"]) / C / "report.md").exists()
        # Baseline: o pacote não mostra o robô; a abertura guarda só o hash; as ordens entram no final, conferidas
        cyc = Path(os.environ["ROBOTSTREET_CYCLES"]) / C
        assert "MEC-" not in (cyc / "packet.md").read_text(encoding="utf-8")
        assert "MEC-" not in (cyc / "packet.json").read_text(encoding="utf-8")
        opened = next(e for e in evs if e["type"] == "cycle_open")
        assert "mechanical_sha256" in opened and fin["mechanical_plan_matches_open"]
        first_mec = [i for i, e in enumerate(evs) if e["type"] == "order" and e["book"].startswith("MEC-")]
        assert all(i > evs.index(opened) + 1 for i in first_mec)
        assert "## Baseline Mecânico desta semana" in (cyc / "report.md").read_text(encoding="utf-8")
        expect_error(lambda: sunday.advance(led, C), "não está em andamento")


def test_tampered_vault_blocks_final():
    with Env() as env:
        led = env.led
        ok(sunday.submit(led, C, "draft", "WB", WB_DRAFT))
        ok(sunday.submit(led, C, "draft", "CM", CM_DRAFT))
        box = next((Path(os.environ["ROBOTSTREET_VAULT"]) / C).glob("draft_CM_*.vault"))
        assert "0.33" not in box.read_text(encoding="ascii")      # codificado: leitura acidental não mostra p
        data = sunday._unpack(box.read_text(encoding="ascii"))
        data["doc"]["tickets"][0]["p"] = 0.9
        box.write_text(sunday._pack(data), encoding="ascii")
        expect_error(lambda: sunday.advance(led, C), "não confere")


def test_force_missing_trader_and_blackout():
    with Env() as env:
        led = env.led
        d = json.loads(json.dumps(WB_DRAFT))
        d["tickets"].append({"book": "WB-US", "symbol": "MSFT", "thesis": "x.", "band": [396, 404], "stop": 384.0,
                             "target": 432.0, "p_base": 0.7, "dp_macro": 0.0, "adjust_reason": "y",
                             "kill_criteria": "z", "pre_mortem": "w"})
        ok(sunday.submit(led, C, "draft", "WB", d))
        expect_error(lambda: sunday.advance(led, C), "faltam envios")
        expect_error(lambda: sunday.advance(led, C, force=True), "--reason")
        sunday.advance(led, C, force=True, reason="Carren fora do ar")
        # a Carren não tem tickets: o Wharlie não precisa criticar; ela precisa
        expect_error(lambda: sunday.advance(led, C), "Carren")
        sunday.advance(led, C, force=True, reason="prazo")     # red team sem a Carren
        sunday.advance(led, C, force=True, reason="prazo")     # update sem o Wharlie: keep
        r = sunday.advance(led, C)
        assert r["orders"] == 1, r            # AAPL; MSFT cai no blackout; consenso sem p_critico
        fin = next(e for e in led.read() if e["type"] == "cycle_final")
        msft = next(t for t in fin["tickets"] if t["symbol"] == "MSFT")
        assert msft["status"] == "passed" and "blackout" in msft["passed_reasons"][0]
        assert all(c["status"] == "excluded" for c in fin["consensus"])
        assert fin["decisions"]["CM-BR"]["FAZER_NADA"]["reason"] == "não submeteu rascunho no prazo"
        assert len(fin["forced"]) == 3
        assert "Etapas fechadas no prazo" in (Path(os.environ["ROBOTSTREET_CYCLES"]) / C / "report.md").read_text(encoding="utf-8")


def test_draft_validation():
    packet = {"markets": {m: fake_scan(m, CYCLE) | {"entry_date": "2026-11-30", "books": []} for m in ("BR", "US")}}
    packet["markets"]["US"]["books"] = [{"book": "WB-US", "positions": [
        {"pos_id": "P1", "book": "WB-US", "symbol": "NVDA", "stop": 100.0, "target": 140.0, "last_close": 120.0,
         "p_eq": 0.5, "pending_stop": None}], "pending_orders": [], "closed_since_last_cycle": []}]
    d = json.loads(json.dumps(WB_DRAFT))
    _, errs, _ = sunday.validate_draft(d, "WB", packet, C)
    assert any("falta revisão" in e for e in errs), errs
    d["reviews"] = [{"pos_id": "P1", "decision": "VENDER", "p_updated": 0.55, "reason": "r"}]
    _, errs, _ = sunday.validate_draft(d, "WB", packet, C)
    assert any("p_eq" in e for e in errs), errs
    d["reviews"] = [{"pos_id": "P1", "decision": "MANTER", "p_updated": 0.55, "reason": "r", "new_stop": 121.0}]
    _, errs, _ = sunday.validate_draft(d, "WB", packet, C)
    assert any("novo stop" in e for e in errs), errs
    d["reviews"][0]["new_stop"] = 110.0
    d["tickets"][0]["dp_macro"] = 0.08
    d["tickets"].append(dict(d["tickets"][0], symbol="WEGE3"))
    d["nothing"] = []
    _, errs, _ = sunday.validate_draft(d, "WB", packet, C)
    assert any("Δp_macro" in e for e in errs) and any("fora do universo" in e for e in errs), errs
    assert any("WB-BR: sem ticket" in e for e in errs), errs
    d = json.loads(json.dumps(WB_DRAFT))
    d["reviews"] = [{"pos_id": "P1", "decision": "MANTER", "p_updated": 0.55, "reason": "r"}]
    clean, errs, warns = sunday.validate_draft(d, "WB", packet, C)
    assert not errs, errs
    t = clean["tickets"][0]
    assert t["m"] == 2.0 and t["rr"] == 2.0 and t["setup"] == "W" and t["signal_fired"] and t["ev"] > 0.2
    assert t["p"] == 0.61 and t["l_rule"] == "empirical"
    # fora do sinal da semana: regra conservadora; fechamento fora da banda: erro; B3 sem fonte: erro
    d2 = json.loads(json.dumps(d))
    d2["tickets"][0].update(symbol="MSFT", band=[396, 404], stop=384.0, target=432.0)
    clean, errs, _ = sunday.validate_draft(d2, "WB", packet, C)
    assert not errs and clean["tickets"][0]["l_rule"] == "conservative", errs
    d2["tickets"][0].update(band=[402, 404])
    _, errs, _ = sunday.validate_draft(d2, "WB", packet, C)
    assert any("fora da banda" in e for e in errs), errs
    cm = json.loads(json.dumps(CM_DRAFT))
    cm["tickets"][0]["earnings_source"] = ""
    _, errs, _ = sunday.validate_draft(cm, "CM", packet, C)
    assert any("earnings_source" in e for e in errs), errs
    d3 = json.loads(json.dumps(d))
    d3["reviews"].append(dict(d3["reviews"][0]))
    d3["outlook"]["predictions"] = d3["outlook"]["predictions"][:1]
    d3["tickets"][0]["p_base"] = None
    _, errs, _ = sunday.validate_draft(d3, "WB", packet, C)
    assert any("repetida" in e for e in errs) and any("2 a 3" in e for e in errs) and any("p_base" in e for e in errs), errs
    # Item 1 & 2: shadow obrigatório, previsão não verificável/parcial/nan/unidade recusada, unsourced_numbers estrito, FII recusado
    pk_sh = dict(packet, shadow_candidates=sunday._draw_shadow_candidates(C, packet["markets"]))
    pk_sh["markets"] = json.loads(json.dumps(packet["markets"]))
    pk_sh["markets"]["BR"]["macro"] = {"CDI": {"date": "2026-11-27", "rate_pct_day": 0.0508, "annualized_pct": 13.65},
                                       "BOVA11": {"symbol": "BOVA11", "date": "2026-11-27", "close": 125.0}}
    d4 = json.loads(json.dumps(d))
    d4["shadow_forecasts"] = {"nao": "lista"}
    d4["outlook"]["predictions"][0] = {"text": "Copom mantém a Selic", "p": 0.8, "resolve_by": "2026-12-10"}
    d4["outlook"]["BR"] = "Dólar a 5,37, Selic em 15,00% e VIX em 17,3."
    _, errs, warns = sunday.validate_draft(d4, "WB", pk_sh, C)
    assert any("shadow_forecasts: precisa ser uma lista" in e for e in errs), errs
    assert any("shadow_forecast" in e for e in errs), errs
    assert any("série verificável" in e for e in errs), errs
    assert any("números sem fonte em outlook.BR" in w and "5,37" in w and "15,00" in w and "17,3" in w for w in warns), warns
    # Previsão estruturada parcial, NaN ou level >50% fora do valor congelado
    d5 = json.loads(json.dumps(d))
    d5["outlook"]["predictions"] = [
        {"text": "BOVA11 > 120", "series": "BOVA11", "p": 0.5, "resolve_by": "2026-12-10"},
        {"text": "CDI > 100", "series": "CDI", "op": ">", "level": 100.0, "p": 0.5, "resolve_by": "2026-12-10"},
        {"text": "SPY > nan", "series": "SPY", "op": ">", "level": "nan", "p": 0.5, "resolve_by": "2026-12-10"},
    ]
    _, errs5, _ = sunday.validate_draft(d5, "WB", pk_sh, C)
    assert any("series, op e level juntos" in e for e in errs5), errs5
    assert any("difere >50%" in e for e in errs5), errs5
    assert any("número inválido" in e for e in errs5), errs5
    pk_fii = json.loads(json.dumps(packet))
    pk_fii["markets"]["BR"]["universe"]["HGLG11"] = {"cls": "FII", "sector": "FII", "name": "CSHG", "close": 160.0,
                                                      "atr14": 2.0, "adtv20": 50_000_000, "tier": "alto"}
    cm_fii = json.loads(json.dumps(CM_DRAFT))
    cm_fii["tickets"][0].update(symbol="HGLG11", band=[159.0, 161.0], stop=155.0, target=170.0)
    _, errs, _ = sunday.validate_draft(cm_fii, "CM", pk_fii, C)
    assert any("FII fora do universo" in e for e in errs), errs


def test_carren_bridge_hides_content():
    with Env() as env:
        led = env.led
        ok(sunday.submit(led, C, "draft", "WB", WB_DRAFT))
        answers = iter(["nada de json aqui", "Segue:\n```json\n" + json.dumps(CM_DRAFT) + "\n```"])
        r = carren.run_stage(led, C, "draft", caller=lambda prompt: next(answers))
        assert r["ok"] and r["attempts"] == 2 and "0.31" not in json.dumps(r), r
        assert "tickets" not in r or isinstance(r.get("counts"), dict)
        prompt = carren.build_prompt(led, C, "draft")
        assert "Não execute comandos de terminal" in prompt and "packet.md" in prompt


def test_carren_bridge_agy_failures():
    """2026-12-08: timeout ou saída vazia do agy vira AgyFailure; o diagnóstico vai para o cofre e a mesma
    pergunta é repetida, sem culpar a Carren."""
    import subprocess as sp
    real_run = sp.run
    try:
        def boom(*a, **k):
            raise sp.TimeoutExpired(cmd="agy", timeout=1, output=b"parcial", stderr=b"erro do agy")
        sp.run = boom
        try:
            carren.run_agy(["agy"], 1)
            raise AssertionError("devia levantar")
        except carren.AgyFailure as e:
            assert e.kind == "timeout" and e.diag["stderr_tail"] == "erro do agy"

        class R:
            returncode, stdout, stderr = 0, "  \n", "comando de terminal negado"
        sp.run = lambda *a, **k: R()
        try:
            carren.run_agy(["agy"], 1)
            raise AssertionError("devia levantar")
        except carren.AgyFailure as e:
            assert e.kind.startswith("saída vazia") and "negado" in e.diag["stderr_tail"]
    finally:
        sp.run = real_run
    old_model = os.environ.pop("ROBOTSTREET_CM_MODEL", None)
    try:
        assert carren.agy_model_args() == [] and "não fixado" in carren.agy_model_label()
        os.environ["ROBOTSTREET_CM_MODEL"] = "gemini-x"
        assert carren.agy_model_args() == ["--model", "gemini-x"]
    finally:
        os.environ.pop("ROBOTSTREET_CM_MODEL", None)
        if old_model is not None:
            os.environ["ROBOTSTREET_CM_MODEL"] = old_model
    with Env() as env:
        led = env.led
        ok(sunday.submit(led, C, "draft", "WB", WB_DRAFT))
        calls = []

        def flaky(prompt):
            calls.append(prompt)
            if len(calls) == 1:
                raise carren.AgyFailure("timeout", {"stderr_tail": "segredo da Carren"})
            return "```json\n" + json.dumps(CM_DRAFT) + "\n```"
        r = carren.run_stage(led, C, "draft", caller=flaky)
        assert r["ok"] and r["attempts"] == 2 and r["agy_failures"] == ["timeout"], r
        assert calls[0] == calls[1], "falha do agy não acrescenta erros ao prompt"
        assert "segredo" not in json.dumps(r)
        notes = list((Path(os.environ["ROBOTSTREET_VAULT"]) / C).glob("carren_draft_agy_*.vault"))
        assert len(notes) == 1 and "segredo" not in notes[0].read_text(encoding="ascii")   # codificado no cofre


def test_one_submission_order_and_forfeit():
    with Env() as env:
        led = env.led
        called = []
        try:
            carren.run_stage(led, C, "draft", caller=lambda p: called.append(p) or "{}")
        except sunday.CycleError as e:
            assert "orquestra" in str(e)
        assert not called, "a Carren não pode ser chamada antes do compromisso do orquestrador"
        sunday.forfeit(led, C, "draft", "WB", "Wharlie fora do ar")
        expect_error(lambda: sunday.submit(led, C, "draft", "WB", WB_DRAFT), "perdeu o prazo")
        ok(sunday.submit(led, C, "draft", "CM", CM_DRAFT))
        expect_error(lambda: sunday.submit(led, C, "draft", "CM", CM_DRAFT), "um envio por etapa")
        sunday.advance(led, C)       # forfeit não conta como faltando
        ev = [e for e in led.read() if e["type"] == "cycle_commit"]
        assert all("counts" not in e for e in ev)
        # a Carren tem ticket: o Wharlie precisa criticar todos
        r = sunday.submit(led, C, "critique", "WB", {"critiques": []})
        assert not r["ok"] and "sem crítica" in r["errors"][0], r
        ok(sunday.submit(led, C, "critique", "WB", {"critiques": [{"ticket_id": TID_CM, "p_critico": 0.3,
            "steelman": "Caiu 8% em 5 pregões. Pode perder a MM50.",
            "earnings_claim": {"date": "2026-12-02", "source": "RI WEG"}}]}))
        sunday.advance(led, C)
        r = sunday.submit(led, C, "update", "CM", {"updates": [{"ticket_id": TID_CM, "action": "keep"},
                                                               {"ticket_id": TID_CM, "action": "withdraw"}]})
        assert not r["ok"] and "repetido" in r["errors"][0], r
        r = sunday.submit(led, C, "update", "CM", {"updates": [{"ticket_id": TID_CM, "action": "keep", "dp_macro": 0.0}]})
        assert not r["ok"] and "Δp_macro" in r["errors"][0], r
        ok(sunday.submit(led, C, "update", "CM", {"updates": [{"ticket_id": TID_CM, "action": "keep"}]}))
        sunday.advance(led, C)
        sunday.advance(led, C)
        fin = next(e for e in led.read() if e["type"] == "cycle_final")
        t = fin["tickets"][0]
        assert t["status"] == "passed" and any("blackout" in x for x in t["passed_reasons"]), t
        assert fin["decisions"]["WB-BR"]["FAZER_NADA"]["reason"] == "não submeteu rascunho no prazo"
        assert fin["forced"] and fin["forced"][0]["forfeited"] == ["WB"]


def test_grid_point_is_conservative():
    from desk import admission
    assert admission.grid_point(2.9, 1.6) == (2.0, 1.5)
    assert admission.grid_point(3.0, 2.0) == (3.0, 2.0)
    assert admission.grid_point(1.0, 2.0) == (1.5, 2.0)
    r = admission.evaluate("US", "W", 0.4, 2.0, 1.0)
    assert r["loss_avg_r_used"] == -1.0 and "off_grid" in r


def test_mechanical_plan():
    from desk import mechanical
    led = Ledger(Path(tempfile.mkdtemp()) / "l.jsonl")
    engine.init_books(led, date(2026, 11, 30))
    st = engine.load(led)
    br = {"p": 0.3, "n": 200, "ci90": [0.2, 0.4]}
    def cand(sym, setup, adtv, tier="alto", **kw):
        c = {"symbol": sym, "setup": setup, "cls": "ACAO", "sector": f"S{sym}", "close": 100.0, "atr14": 2.0, "adtv20": adtv,
             "tier": tier, "band": [99.0, 101.0], "default_stop": 96.0, "default_target": 108.0,
             "base_rate_default": br, "earnings": None, "earnings_blackout": False}
        c.update(kw)
        return c
    cands = [cand("A", "W", 9e8), cand("B", "W", 8e8), cand("C", "W", 7e8), cand("D", "W", 6e8),
             cand("E", "W", 5e8, earnings_blackout=True, earnings="2026-12-01"), cand("F", "W", 4e8, cls="FII"),
             cand("G", "C", 3e8), cand("H", "W", 2e7, tier="baixo", default_stop=99.5, band=[99.6, 101.0]),
             cand("K", "W", 1e9, default_stop=-1.0)]
    packet = {"markets": {"US": {"candidates": cands, "regime": "acima_MM200", "entry_date": "2026-11-30"}}}
    orders, log = mechanical.plan(st, packet, C)
    by = {(x["book"], x["symbol"]): x for x in log}
    # sorteio com semente fixa entre os elegíveis (A–D), não EV nem ADTV
    drawn = sorted("ABCD", key=lambda s: mechanical.lottery(C, "MEC-W-US", s))
    assert [o["symbol"] for o in orders if o["book"] == "MEC-W-US"] == drawn[:3]
    assert "sorteio" in by[("MEC-W-US", drawn[3])]["reason"]
    assert [o["symbol"] for o in orders if o["book"] == "MEC-C-US"] == ["G"]
    assert "blackout" in by[("MEC-W-US", "E")]["reason"] and "inválido" in by[("MEC-W-US", "K")]["reason"]
    assert "FII" in by[("MEC-W-US", "F")]["reason"] and "custo" in by[("MEC-W-US", "H")]["reason"]
    # setor: com todos no mesmo setor, só 2 ordens (máx 2 por setor) e o resto fica de fora pelo setor
    same = [cand(s, "W", 9e8, sector="TECH") for s in "ABCD"]
    st2 = engine.load(led)
    orders2, log2 = mechanical.plan(st2, {"markets": {"US": {"candidates": same, "regime": "acima_MM200",
                                                             "entry_date": "2026-11-30"}}}, C)
    assert len(orders2) == 2 and sum("setor TECH" in x.get("reason", "") for x in log2) == 2
    assert st2.books["MEC-W-US"].params["kill_dd"] == 1.0
    o = next(o for o in orders if o["symbol"] == "A")
    assert o["p"] == 0.3 and o["atr14"] == 2.0 and o["stop"] == 96.0 and o["entry_date"] == "2026-11-30"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
