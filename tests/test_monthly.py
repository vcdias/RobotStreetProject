"""Testes do ciclo mensal do v2: pacote e validação do rascunho (sem rede). Rodar: python tests/test_monthly.py"""
import copy
import csv
import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TMP = Path(tempfile.mkdtemp())
os.environ["ROBOTSTREET_CYCLES_FUND"] = str(TMP / "cycles_fund")
os.environ["ROBOTSTREET_POOLS"] = str(TMP / "pools")
os.environ["ROBOTSTREET_DOSSIES_FUND"] = str(TMP / "dossies")
from desk.fundamental import dossier, mecfund, monthly  # noqa: E402
from desk.ledger import Ledger  # noqa: E402

D = date.fromisoformat
CYCLE = "2027-01-03"
COLS = ["symbol", "name", "sector", "status", "pool_w", "pool_c", "pacote_w", "pacote_c", "score_w", "score_c", "roic",
        "revenue_ttm_yoy", "fcf_yield", "earnings_yield", "net_debt_ebitda", "flags"]


def _screen():
    (TMP / "pools").mkdir(exist_ok=True)
    # AAA no pacote W, BBB e DDD no C, CCC nos dois; ZZZ sem dados; YYY ok, mas fora dos pacotes (decisão 28)
    rows = [("AAA", True, False), ("BBB", False, True), ("CCC", True, True), ("DDD", False, True), ("ZZZ", False, False),
            ("YYY", False, False)]
    with open(TMP / "pools" / "US_2026-12-31.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, COLS)
        w.writeheader()
        for s, pw, pc in rows:
            w.writerow({"symbol": s, "name": f"{s} Inc", "sector": "Tech", "status": "sem_dados" if s == "ZZZ" else "ok", "pool_w": pw, "pool_c": pc,
                        "pacote_w": pw, "pacote_c": pc, "score_w": 0.9 if pw else 0.4, "score_c": 0.9 if pc else 0.4,
                        "roic": 0.2, "revenue_ttm_yoy": 0.1, "fcf_yield": 0.05, "earnings_yield": 0.06,
                        "net_debt_ebitda": 1.0, "flags": ""})


def _fake_dossier(market, symbol, as_of, row=None, fs=None, with_release=True):
    cur = {"price": 50.0, "price_date": "2026-12-31", "period_end": "2026-09-30", "revenue_ttm_yoy": 0.12, "gross_margin": 0.40,
           "operating_margin": 0.18, "fcf_ttm": 1.5e9, "net_debt_ebitda": 1.2, "roic": 0.21, "shares_yoy": 0.0,
           "receivables_minus_revenue_yoy": 0.02, "pe": 18.0, "net_debt": 2e9}
    return {"market": market, "symbol": symbol, "name": f"{symbol} Inc", "as_of": as_of.isoformat(), "screen": row or {},
            "base_rates": dossier.base_rates(market), "current": cur, "flags": [], "history": [],
            "multiples_history": [], "multiples_median_5y": {"pe": 22.0}, "kill_metrics": {},
            "release": {"text": "Revenue grew 12% to $3,400 million; gross margin 40.1%."}}


def _open(positions=None):
    _screen()
    lg = Ledger(TMP / f"l{os.urandom(4).hex()}.jsonl")
    real = dossier.build
    dossier.build = _fake_dossier
    try:
        out = monthly.open_cycle(lg, D(CYCLE), {"US": D("2026-12-31")}, positions=positions, month1=True)
    finally:
        dossier.build = real
    return lg, out


def _ticket(**kw):
    t = {"book": "FUND-US", "symbol": "AAA", "thesis": "Margem sobe. Receita cresce 12%.",
         "variant_perception": "O mercado subestima a margem.", "p": 0.48, "p6": 0.45,
         "adjust_reason": "parte da base rate do pool W", "pre_mortem": "se perder, foi a margem",
         "fair_value": {"per_share": 62.0, "method": "P/L de 22 sobre o lucro TTM"},
         "kill_criteria": [{"metric": "gross_margin", "op": "<", "value": 0.35, "consecutive_quarters": 2}],
         # decisão 29: p dos 2 marcos padronizados do dossiê (receita a/a e margem operacional) + 1 marco variante
         "standard_milestones": {"revenue_ttm_yoy": 0.55, "operating_margin": 0.52},
         "variant_milestone": {"text": "margem bruta ≥ 39%", "metric": "gross_margin", "op": ">=", "value": 0.39, "p": 0.7}}
    t.update(kw)
    return t


def test_abertura_congela_pacote_e_grava_hash():
    lg, out = _open()
    pk = monthly.load_packet(CYCLE)
    assert out["dossiers"] == {"US": 4}                          # decisão 28: só os pacotes W e C (YYY e ZZZ fora)
    assert [r["symbol"] for r in pk["markets"]["US"]["table"]] == ["AAA", "BBB", "CCC", "DDD"]
    assert not (TMP / "cycles_fund" / CYCLE / "dossies").exists()  # dossiês fora da pasta pública do ciclo
    assert (TMP / "dossies" / CYCLE / "US" / "DDD.json").exists()
    assert sorted(pk["markets"]["US"]["dossiers"]) == ["AAA", "BBB", "CCC", "DDD"] and pk["markets"]["US"]["held"] == []
    assert pk["entry_date"]["US"] == "2027-01-04" and pk["max_tickets"] == 4
    ev = [e for e in lg.read() if e["type"] == "monthly_open"]
    assert len(ev) == 1 and ev[0]["packet_sha256"] == out["packet_sha256"]
    assert "ZZZ" in pk["markets"]["US"]["universe"]
    assert (TMP / "cycles_fund" / CYCLE / "packet.md").exists()
    assert mecfund.replay(lg.read()).books == {}                   # o estado dos books ignora o evento
    try:
        monthly.open_cycle(lg, D(CYCLE), {"US": D("2026-12-31")})
        raise AssertionError("ciclo aberto duas vezes")
    except monthly.CycleError:
        pass


def test_dossies_so_dos_pacotes_e_das_posicoes_abertas():
    """Decisão 28: fora dos pacotes, só ganha dossiê o ativo com posição aberta no book FUND do mercado."""
    import shutil
    shutil.rmtree(TMP / "dossies" / CYCLE, ignore_errors=True)
    pos = [{"pos_id": "P1", "book": "FUND-US", "symbol": "YYY", "author": "WB", "entry_date": "2026-12-07"},
           {"pos_id": "P2", "book": "FUND-BR", "symbol": "XXXX3", "author": "CM", "entry_date": "2026-12-07"}]
    _, out = _open(pos)
    pk = monthly.load_packet(CYCLE)
    mk = pk["markets"]["US"]
    assert out["dossiers"] == {"US": 5} and "YYY" in mk["dossiers"] and mk["held"] == ["YYY"]
    assert "ZZZ" not in mk["dossiers"] and (TMP / "dossies" / CYCLE / "US" / "YYY.md").exists()
    assert "YYY" not in [r["symbol"] for r in mk["table"]]          # não entra na tabela dos pacotes
    assert "revisão e objeção (posições abertas): YYY" in (TMP / "cycles_fund" / CYCLE / "packet.md").read_text(encoding="utf-8")
    # o ativo da posição aberta não aceita ticket novo, e nem estaria nos pacotes
    _, errs, _ = monthly.validate_draft({"tickets": [_ticket(symbol="YYY")], "reviews": [
        {"pos_id": "P1", "decision": "MANTER", "p_updated": 0.5, "reason": "x"}]}, "WB", pk, CYCLE, "m")
    assert any("fora dos pacotes" in e for e in errs), errs


def test_abertura_interrompida_reaproveita_dossie_da_mesma_data():
    _open()
    ddir = monthly.dossiers_dir(CYCLE, "US")
    raw = (ddir / "AAA.json").read_bytes()
    import hashlib
    assert monthly._reuse(ddir, "AAA", D("2026-12-31")) == hashlib.sha256(raw).hexdigest()
    assert monthly._reuse(ddir, "AAA", D("2026-11-30")) is None      # outra data de corte: gera de novo
    assert monthly._reuse(ddir, "QQQ", D("2026-12-31")) is None


def test_rascunho_valido_ganha_pool_base_rate_e_modelo():
    _open()
    pk = monthly.load_packet(CYCLE)
    doc, errs, warns = monthly.validate_draft({"tickets": [_ticket()]}, "WB", pk, CYCLE, "claude-opus-5-5")
    assert not errs, errs
    t = doc["tickets"][0]
    assert t["pool"] == "W" and t["base_rate"]["admissao"] == pk["markets"]["US"]["base_rates"]["W"]["admissao"]
    assert t["model"] == "claude-opus-5-5" and t["ticket_id"] == f"{CYCLE}-WB-US-AAA" and t["dossier_sha256"]
    assert not warns, warns
    # decisão 29: o desk monta os 2 marcos padronizados do dossiê (o trader só deu o p) e põe o variante por último
    ms = t["milestones"]
    assert [(m["kind"], m["metric"], m["op"], m["value"], m["p"]) for m in ms] == [
        ("standard", "revenue_ttm_yoy", ">", 0.12, 0.55), ("standard", "operating_margin", ">", 0.18, 0.52),
        ("variant", "gross_margin", ">=", 0.39, 0.7)]
    assert ms[0]["key"] == "std_rev_yoy" and ms[1]["key"] == "std_op_margin" and ms[2]["variant"] is True
    assert "standard_milestones" not in t and "variant_milestone" not in t
    # sem marco variante: só os 2 padronizados
    t2 = {k: v for k, v in _ticket().items() if k != "variant_milestone"}
    doc, errs, _ = monthly.validate_draft({"tickets": [t2]}, "WB", pk, CYCLE, "m")
    assert not errs and [m["kind"] for m in doc["tickets"][0]["milestones"]] == ["standard", "standard"], errs


def test_marcos_padronizados_com_metrica_ausente():
    """Decisão 29: métrica padronizada ausente no dossiê cai para a próxima disponível; sem nenhuma, só o variante."""
    cur = {"revenue_ttm_yoy": 0.12, "operating_margin": None, "gross_margin": 0.40, "fcf_ttm": 1.5e9}
    assert [x["metric"] for x in dossier.standard_milestones(cur)] == ["revenue_ttm_yoy", "gross_margin"]
    cur = {"revenue_ttm_yoy": None, "operating_margin": None, "gross_margin": None, "fcf_ttm": 2e8}
    (only,) = dossier.standard_milestones(cur)
    assert only["metric"] == "fcf_ttm" and only["value"] == 2e8 and only["op"] == ">"
    assert dossier.standard_milestones({"revenue_ttm_yoy": float("nan")}) == []
    _open()
    pk = monthly.load_packet(CYCLE)
    real = monthly.load_dossier

    def patched(**cur):
        def f(cycle, market, symbol, expect=None):
            d = real(cycle, market, symbol, expect=expect)
            d["current"].update(cur)
            return d
        return f
    try:
        monthly.load_dossier = patched(operating_margin=None)
        _, errs, _ = monthly.validate_draft({"tickets": [_ticket()]}, "WB", pk, CYCLE, "m")
        assert any("standard_milestones" in e and "gross_margin" in e for e in errs), errs   # pede as chaves certas
        t = _ticket(standard_milestones={"revenue_ttm_yoy": 0.5, "gross_margin": 0.5},
                    variant_milestone={"text": "receita a/a ≥ 10%", "metric": "revenue_ttm_yoy", "op": ">=", "value": 0.10, "p": 0.6})
        doc, errs, _ = monthly.validate_draft({"tickets": [t]}, "WB", pk, CYCLE, "m")
        assert not errs and [m["metric"] for m in doc["tickets"][0]["milestones"]] == [
            "revenue_ttm_yoy", "gross_margin", "revenue_ttm_yoy"], errs
        # nenhuma métrica padronizada: o ticket passa só com o variante (ou sem marco), com aviso
        monthly.load_dossier = patched(revenue_ttm_yoy=None, operating_margin=None, gross_margin=None, fcf_ttm=None)
        t = _ticket(standard_milestones={}, kill_criteria=[{"metric": "roic", "op": "<", "value": 0.1}],
                    variant_milestone={"text": "ROIC ≥ 20%", "metric": "roic", "op": ">=", "value": 0.2, "p": 0.6})
        doc, errs, warns = monthly.validate_draft({"tickets": [t]}, "WB", pk, CYCLE, "m")
        assert not errs and [m["kind"] for m in doc["tickets"][0]["milestones"]] == ["variant"], errs
        assert any("sem métrica para marco padronizado" in w for w in warns), warns
    finally:
        monthly.load_dossier = real


def test_pool_do_autor_e_nome_fora_do_pacote():
    """Decisão 26: no pacote do outro estilo vale a linha mais alta entre o pool do autor e o universo. Decisão 28:
    fora dos dois pacotes, o ticket é recusado."""
    _open()
    pk = monthly.load_packet(CYCLE)
    brs = pk["markets"]["US"]["base_rates"]
    assert brs["universo"]["admissao"] < min(brs["W"]["admissao"], brs["C"]["admissao"])
    for trader, sym, pool, out in (("CM", "CCC", "C", False), ("WB", "CCC", "W", False), ("WB", "BBB", "W", True),
                                   ("CM", "AAA", "C", True), ("WB", "DDD", "W", True)):
        doc, errs, _ = monthly.validate_draft({"tickets": [_ticket(symbol=sym)]}, trader, pk, CYCLE, "m")
        t = doc["tickets"][0] if not errs else {}
        assert not errs and t["pool"] == pool and t["fora_do_pacote"] is out, (trader, sym, errs, t.get("pool"))
    # universo mais exigente que o pool do autor: o nome fora do pacote usa o universo; o do pacote, não
    brs["universo"] = dict(brs["universo"], admissao=brs["W"]["admissao"] + 0.01)
    for sym, pool in (("BBB", "universo"), ("DDD", "universo"), ("AAA", "W")):
        doc, errs, _ = monthly.validate_draft({"tickets": [_ticket(symbol=sym)]}, "WB", pk, CYCLE, "m")
        t = doc["tickets"][0]
        assert not errs and t["pool"] == pool and t["base_rate"]["admissao"] == brs[pool]["admissao"], (sym, t["pool"])
    for trader in ("WB", "CM"):                     # YYY: ok no screen, com dossiê de nenhum pacote → recusado
        _, errs, _ = monthly.validate_draft({"tickets": [_ticket(symbol="YYY")]}, trader, pk, CYCLE, "m")
        assert any("fora dos pacotes W e C" in e and "decisão 28" in e for e in errs), errs


def test_erros_que_recusam_o_envio():
    _open()
    pk = monthly.load_packet(CYCLE)
    cases = {
        "fora do universo": _ticket(symbol="QQQ"),
        "sem dossiê": _ticket(symbol="ZZZ"),
        "tese longa": _ticket(thesis="Um. Dois. Três. Quatro. Cinco."),
        "p inválido": _ticket(p=1.2),
        "kill fora do vocabulário": _ticket(kill_criteria=[{"metric": "pe", "op": "<", "value": 10}]),
        "sem kill": _ticket(kill_criteria=[]),
        "fora dos pacotes": _ticket(symbol="YYY"),
        "milestones do trader": _ticket(milestones=[{"text": "x", "metric": "gross_margin", "op": ">", "value": 0.1, "p": 0.9}]),
        "sem standard_milestones": {k: v for k, v in _ticket().items() if k != "standard_milestones"},
        "padronizado faltando": _ticket(standard_milestones={"revenue_ttm_yoy": 0.55}),
        "padronizado a mais": _ticket(standard_milestones={"revenue_ttm_yoy": 0.55, "operating_margin": 0.5, "roic": 0.5}),
        "p padronizado inválido": _ticket(standard_milestones={"revenue_ttm_yoy": 1.5, "operating_margin": 0.5}),
        "dois variantes": _ticket(variant_milestone=[_ticket()["variant_milestone"]] * 2),
        "variante sem texto": _ticket(variant_milestone=dict(_ticket()["variant_milestone"], text="")),
        "variante com trimestres": _ticket(variant_milestone=dict(_ticket()["variant_milestone"], consecutive_quarters=2)),
        "variante fora do vocabulário": _ticket(variant_milestone=dict(_ticket()["variant_milestone"], metric="pe")),
        "variante igual ao padronizado": _ticket(variant_milestone={"text": "x", "metric": "revenue_ttm_yoy", "op": ">",
                                                                    "value": 0.12, "p": 0.6}),
        "preço justo": _ticket(fair_value={"per_share": 0, "method": "x"}),
    }
    for name, t in cases.items():
        _, errs, _ = monthly.validate_draft({"tickets": [t]}, "WB", pk, CYCLE, "m")
        assert errs, name
    _, errs, _ = monthly.validate_draft({"tickets": [cases["padronizado faltando"]]}, "WB", pk, CYCLE, "m")
    assert any("revenue_ttm_yoy, operating_margin" in e for e in errs), errs     # o erro diz as chaves esperadas
    _, errs, _ = monthly.validate_draft({"tickets": [_ticket(symbol=s) for s in ("AAA", "BBB", "CCC", "AAA", "BBB")]},
                                        "WB", pk, CYCLE, "m")
    assert any("no máximo 4" in e for e in errs)
    _, errs, _ = monthly.validate_draft({}, "WB", pk, CYCLE, "m")
    assert any("nothing" in e for e in errs)
    _, errs, _ = monthly.validate_draft({"nothing": [{"book": "FUND-US", "reason": "nada barato", "best_rejected": "AAA"}]},
                                        "WB", pk, CYCLE, "m")
    assert not errs, errs


def test_revisao_obrigatoria_das_posicoes_do_autor():
    _open()
    pk = copy.deepcopy(monthly.load_packet(CYCLE))
    pk["positions"] = [{"pos_id": "P1", "book": "FUND-US", "symbol": "AAA", "author": "WB"},
                       {"pos_id": "P2", "book": "FUND-US", "symbol": "BBB", "author": "CM"}]
    base = {"nothing": [{"book": "FUND-US", "reason": "x", "best_rejected": "y"}]}
    _, errs, _ = monthly.validate_draft(base, "WB", pk, CYCLE, "m")
    assert any("P1" in e for e in errs) and not any("P2" in e for e in errs)
    ok = dict(base, reviews=[{"pos_id": "P1", "decision": "MANTER", "p_updated": 0.5, "reason": "tese intacta"}])
    assert not monthly.validate_draft(ok, "WB", pk, CYCLE, "m")[1]
    dup = dict(base, reviews=ok["reviews"] * 2)                  # [C13] revisão repetida da mesma posição
    assert any("repetida" in e for e in monthly.validate_draft(dup, "WB", pk, CYCLE, "m")[1])
    bad = dict(base, reviews=[{"pos_id": "P2", "decision": "VENDER", "p_updated": 0.3, "reason": "x"}])
    assert any("não é posição sua" in e for e in monthly.validate_draft(bad, "WB", pk, CYCLE, "m")[1])
    # o ativo com posição aberta não aceita ticket novo
    _, errs, _ = monthly.validate_draft({"tickets": [_ticket()], "reviews": ok["reviews"]}, "WB", pk, CYCLE, "m")
    assert any("já há posição" in e for e in errs)


def test_numero_sem_fonte_vira_aviso():
    _open()
    pk = monthly.load_packet(CYCLE)
    t = _ticket(thesis="Receita cresce 12% e a margem bruta é 40,1%. O P/L de 18 está abaixo da mediana de 22.")
    _, errs, warns = monthly.validate_draft({"tickets": [t]}, "WB", pk, CYCLE, "m")
    assert not errs and not warns, warns
    t = _ticket(thesis="O CEO prometeu crescer 73% e a margem vai a 55,5%.")
    _, errs, warns = monthly.validate_draft({"tickets": [t]}, "WB", pk, CYCLE, "m")
    assert not errs and warns and "73" in warns[0] and "55,5" in warns[0]
    assert monthly.unsourced_numbers("margem de 40,2%", _fake_dossier("US", "AAA", D("2026-12-31"))) == ["40,2"]
    d = _fake_dossier("US", "AAA", D("2026-12-31"))
    assert monthly.unsourced_numbers("receita de 3.400 milhões em 2026, 4 trimestres", d) == []
    # valor absoluto de número negativo do dossiê ("as ações caíram 8,0%" para ações a/a de −8,0%)
    assert monthly.unsourced_numbers("as ações caíram 8,0%", {"q": [{"shares_yoy": -0.08}]}) == []
    assert monthly.unsourced_numbers("as ações caíram 8,0%", {"q": [{"shares_yoy": 0.07}]}) == ["8,0"]
    # razão acima de 300% citada em %, data que não vira número, negativo do release em valor absoluto
    assert monthly.unsourced_numbers("ROIC de 352%", {"roic": 3.52}) == []
    assert monthly.unsourced_numbers("dia 30 e 9", {"period_end": "2026-09-30"}) == ["30"]
    assert monthly.unsourced_numbers("o lucro caiu 3,2%", {"release": {"text": "lucro de −3,2% no trimestre"}}) == []
    assert not monthly.has_quantity("em 2027, por 3 trimestres") and monthly.has_quantity("margem de 39,6%")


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
