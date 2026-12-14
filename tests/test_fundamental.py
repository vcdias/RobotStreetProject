"""Testes do núcleo do Fundamental Front v2 (sem rede). Rodar: python tests/test_fundamental.py"""
import math
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from desk.fundamental import cvm, facts, screens, valuation  # noqa: E402
from desk.fundamental.facts import Fact, FactSet  # noqa: E402

D = date.fromisoformat


def _year(fs, concept, y, q_vals, filed_q, filed_fy, ytd_only=False, rank=0):
    """Publica um ano civil como um emissor faria: 3M (ou só acumulado) + 6M + 9M nos ITR/10-Q e o ano no DFP/10-K."""
    ends = [f"{y}-03-31", f"{y}-06-30", f"{y}-09-30"]
    starts = [f"{y}-01-01", f"{y}-04-01", f"{y}-07-01"]
    acc = 0.0
    for i in range(3):
        acc += q_vals[i]
        if not ytd_only:
            fs.add(concept, Fact(D(starts[i]), D(ends[i]), q_vals[i], D(filed_q[i]), rank))
        if i or ytd_only:
            fs.add(concept, Fact(D(f"{y}-01-01"), D(ends[i]), acc, D(filed_q[i]), rank))
    fs.add(concept, Fact(D(f"{y}-01-01"), D(f"{y}-12-31"), acc + q_vals[3], D(filed_fy), rank))


def _company():
    fs = FactSet("BR", "x")
    for y, rev in ((2024, [100, 110, 120, 130]), (2025, [120, 130, 140, 150])):
        _year(fs, "revenue", y, rev, [f"{y}-05-10", f"{y}-08-10", f"{y}-11-10"], f"{y + 1}-03-10")
        _year(fs, "cfo", y, [10, 20, 30, 40], [f"{y}-05-10", f"{y}-08-10", f"{y}-11-10"], f"{y + 1}-03-10", ytd_only=True)
    return fs


def test_trimestre_sai_do_acumulado_e_o_4o_do_anual():
    fs = _company()
    q = fs.quarters("cfo", D("2026-06-01"))
    assert [q[D(e)][1] for e in ("2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31")] == [10, 20, 30, 40]
    r = fs.quarters("revenue", D("2026-06-01"))
    assert r[D("2025-12-31")][1] == 150 and r[D("2025-12-31")][0] == D("2025-10-01")


def test_ttm_exige_quatro_trimestres_contiguos():
    fs = _company()
    a = D("2026-06-01")
    assert fs.ttm("revenue", D("2025-12-31"), a) == 540
    assert fs.ttm("revenue", D("2025-09-30"), a) == 130 + 120 + 130 + 140
    assert fs.ttm("revenue", D("2024-09-30"), a) is None          # faltam trimestres de 2023


def test_point_in_time_nao_ve_o_futuro():
    fs = _company()
    assert fs.quarter_ends(D("2025-11-09"))[-1] == D("2025-06-30")   # 3T25 sai em 2025-11-10
    assert fs.quarter_ends(D("2025-11-10"))[-1] == D("2025-09-30")
    assert D("2025-12-31") not in fs.quarters("revenue", D("2026-03-09"))
    m = fs.latest(D("2026-03-10"))
    assert m["period_end"] == "2025-12-31" and m["known_since"] == "2026-03-10"
    assert abs(m["revenue_ttm_yoy"] - (540 / 460 - 1)) < 1e-12


def test_reapresentacao_vale_so_depois_de_publicada():
    fs = _company()
    fs.add("revenue", Fact(D("2025-07-01"), D("2025-09-30"), 999, D("2026-05-10")))   # 3T25 reapresentado
    assert fs.quarters("revenue", D("2026-05-09"))[D("2025-09-30")][1] == 140
    assert fs.quarters("revenue", D("2026-05-10"))[D("2025-09-30")][1] == 999


def test_tag_preferida_vale_no_mesmo_documento_e_reapresentacao_vence_tag_antiga():
    fs = FactSet("US", "x")
    fs.add("cash", Fact(None, D("2025-12-31"), 45, D("2026-01-15"), rank=1))
    fs.add("cash", Fact(None, D("2025-12-31"), 40, D("2026-01-15"), rank=0))
    assert fs.instant_at("cash", D("2025-12-31"), D("2026-01-20")) == 40       # mesmo documento: tag preferida
    fs.add("cash", Fact(None, D("2025-12-31"), 50, D("2026-02-01"), rank=1))
    assert fs.instant_at("cash", D("2025-12-31"), D("2026-03-01")) == 50       # publicado depois: vence


def test_documento_ausente_na_fonte_recupera_o_trimestre_do_meio():
    # URI: a SEC não tem o 10-Q do 2T. 9M − 1T − 3T = 2T, e o TTM fecha.
    fs = FactSet("US", "x")
    for s_, e_, v, f_ in (("2025-01-01", "2025-12-31", 400, "2026-01-28"), ("2025-01-01", "2025-09-30", 300, "2025-10-20"),
                          ("2026-01-01", "2026-03-31", 110, "2026-04-22"), ("2026-01-01", "2026-09-30", 360, "2026-10-21"),
                          ("2026-07-01", "2026-09-30", 130, "2026-10-21")):
        fs.add("revenue", Fact(D(s_), D(e_), v, D(f_)))
    q = fs.quarters("revenue", D("2026-11-01"))
    assert q[D("2026-06-30")][1] == 120 and q[D("2026-06-30")][0] == D("2026-04-01")
    assert fs.ttm("revenue", D("2026-09-30"), D("2026-11-01")) == 100 + 110 + 120 + 130


def test_trimestre_com_fato_extra_no_meio_dos_acumulados():
    # Um acumulado com fim deslocado (10-KT, fim 3 dias depois) não quebra o 4º trimestre.
    fs = FactSet("US", "x")
    for e_, v in (("2025-09-30", 300), ("2025-10-03", 305), ("2025-12-31", 400)):
        fs.add("revenue", Fact(D("2025-01-01"), D(e_), v, D("2026-02-01")))
    assert fs.quarters("revenue", D("2026-03-01"))[D("2025-12-31")][1] == 95   # 400 − 305 (par mais próximo)


def test_desdobramento_nao_vira_emissao_de_acoes():
    fs = _company()
    fs.add("shares", Fact(None, D("2024-12-31"), 100.0, D("2025-03-10")))
    fs.add("shares", Fact(None, D("2025-12-31"), 510.0, D("2026-03-10")))
    fs.splits = [(D("2025-04-29"), 5.0)]
    m = fs.metrics(D("2025-12-31"), D("2026-04-01"))
    assert abs(m["shares_yoy"] - 0.02) < 1e-12 and "acoes_salto_sem_evento" not in m["flags"]
    fs.splits = []
    assert "acoes_salto_sem_evento" in fs.metrics(D("2025-12-31"), D("2026-04-01"))["flags"]


def test_ebitda_negativo_vai_para_revisao_e_nao_vira_numero():
    fs = _company()
    for y in (2024, 2025):
        _year(fs, "operating_income", y, [-50, -50, -50, -50], [f"{y}-05-10", f"{y}-08-10", f"{y}-11-10"], f"{y + 1}-03-10")
        _year(fs, "da", y, [5, 5, 5, 5], [f"{y}-05-10", f"{y}-08-10", f"{y}-11-10"], f"{y + 1}-03-10", ytd_only=True)
    for c, v in (("debt_total", 300.0), ("cash", 100.0)):
        fs.add(c, Fact(None, D("2025-12-31"), v, D("2026-03-10")))
    m = fs.metrics(D("2025-12-31"), D("2026-04-01"))
    assert m["ebitda_ttm"] == -180 and m["net_debt"] == 200
    assert m["net_debt_ebitda"] is None and "ebitda_nao_positivo" in m["flags"]
    assert facts.kill_action("net_debt_ebitda", m["flags"]) == "REVISAR"


def test_metrica_com_aviso_vai_para_revisao():
    k = facts.kill_action
    assert k("operating_margin", ["ebit_aprox_lair"]) == k("roic", ["ebit_aprox_lair_mais_juros"]) == "REVISAR"
    assert k("shares_yoy", ["acoes_salto_sem_evento"]) == "REVISAR"
    assert k("gross_margin", ["ebit_aprox_lair"]) == "VENDER"            # aviso que não afeta a métrica
    assert k("operating_margin", []) == k("shares_yoy", ["ebitda_nao_positivo"]) == "VENDER"
    for metric in facts.REVIEW_TRIGGERS:
        assert metric in facts.KILL_METRICS


def test_predicado_de_alavancagem_bloqueado_sem_divida():
    ok = facts.predicate_allowed
    cat = {"net_debt": None, "net_debt_ebitda": None, "roic": None, "gross_margin": 0.35, "flags": []}
    assert not ok("net_debt_ebitda", cat)[0] and not ok("roic", cat)[0]
    assert ok("gross_margin", cat)[0]                                   # segue no universo com o resto
    gild = {"net_debt": 2e10, "net_debt_ebitda": None, "flags": ["ebitda_nao_positivo"]}
    assert ok("net_debt_ebitda", gild)[0]                               # dívida existe: caso de revisão
    assert not ok("pe_ratio", {"pe_ratio": 10})[0]                      # fora do vocabulário fechado


def test_acoes_em_milhares_sao_levadas_a_mesma_escala():
    fs = FactSet("BR", "x")
    fs.add("shares", Fact(None, D("2025-03-31"), 1_238_661_686, D("2025-05-10")))
    fs.add("shares", Fact(None, D("2025-06-30"), 1_235_909, D("2025-08-10")))
    fs.add("shares", Fact(None, D("2025-09-30"), 1_235_000_000, D("2025-11-10")))
    fs.add("shares_on", Fact(None, D("2025-06-30"), 1_000_000, D("2025-08-10")))
    cvm._harmonize_shares(fs)
    vals = sorted(f.value for f in fs.facts["shares"])
    assert vals[0] > 1e9
    assert fs.facts["shares_on"][0].value == 1e9                         # ON do mesmo documento, mesmo fator


def test_ancora_na_b3_fixa_a_escala_absoluta():
    orig = cvm.b3_share_counts
    try:
        fs = FactSet("BR", "x")
        fs.add("shares", Fact(None, D("2026-09-30"), 2_821_966, D("2026-11-10")))
        fs.add("shares_on", Fact(None, D("2026-09-30"), 2_372_787, D("2026-11-10")))
        cvm.b3_share_counts = lambda root: {"on": 2.4e9, "pn": 0.45e9, "total": 2.9e9}
        cvm.anchor_shares(fs, "AXIA")
        assert fs.facts["shares"][0].value == 2_821_966_000 and fs.facts["shares_on"][0].value == 2_372_787_000
        fs2 = FactSet("BR", "y")
        fs2.add("shares", Fact(None, D("2026-09-30"), 5e8, D("2026-11-10")))
        cvm.anchor_shares(fs2, "XXXX")                                    # 5,8× não é escala: avisa e não mexe
        assert fs2.facts["shares"][0].value == 5e8 and any("acoes_divergem_b3" in n for n in fs2.notes)
    finally:
        cvm.b3_share_counts = orig


def _priced(prices):
    orig = valuation.price_at
    valuation.price_at = lambda market, sym, as_of: prices.get(sym)
    return orig


def test_valor_de_mercado_por_classe_e_classe_parada():
    fs = FactSet("BR", "x")
    for c, v in (("shares", 3e9), ("shares_on", 2.5e9), ("shares_pn", 0.5e9)):
        fs.add(c, Fact(None, D("2026-09-30"), v, D("2026-11-10")))
    orig = _priced({"ABCD3": (D("2026-12-03"), 10.0), "ABCD4": (D("2026-12-03"), 8.0)})
    try:
        assert valuation.market_cap(fs, "ABCD4", D("2026-12-04"))["market_cap"] == 2.5e9 * 10 + 0.5e9 * 8
        valuation.price_at = lambda m, s, a: {"ABCD3": (D("2026-12-03"), 10.0), "ABCD6": (D("2026-06-05"), 12.0)}.get(s)
        mc = valuation.market_cap(fs, "ABCD3", D("2026-12-04"))           # PN parou em junho: usa o preço da ON
        assert mc["market_cap"] == 3e9 * 10 and "preco_pn_substituido_pela_on" in mc["flags"]
        fs.facts["shares_pn"] = [Fact(None, D("2026-09-30"), 1.0, D("2026-11-10"))]   # golden share
        assert valuation.market_cap(fs, "ABCD3", D("2026-12-04"))["flags"] == []
    finally:
        valuation.price_at = orig


def test_preco_do_yahoo_volta_ao_bruto_antes_do_desdobramento():
    fs = FactSet("US", "x")
    fs.add("shares", Fact(None, D("2024-04-20"), 2.5e9, D("2024-05-01")))   # antes do desdobramento de 10:1
    fs.splits = [(D("2024-06-10"), 10.0)]
    orig = _priced({"NVX": (D("2024-05-31"), 110.0)})                     # Yahoo já divide o preço de maio por 10
    try:
        mc = valuation.market_cap(fs, "NVX", D("2024-06-01"))
        assert mc["price"] == 1100.0 and mc["market_cap"] == 2.5e9 * 1100.0
        valuation.price_at = lambda m, s, a: (D("2024-06-28"), 120.0)    # depois do desdobramento
        assert valuation.market_cap(fs, "NVX", D("2024-07-01"))["market_cap"] == 2.5e9 * 10 * 120.0
    finally:
        valuation.price_at = orig


def test_fcf_descolado_da_operacao_vai_para_revisao():
    fs = _company()
    for y in (2024, 2025):
        _year(fs, "operating_income", y, [20, 20, 20, 20], [f"{y}-05-10", f"{y}-08-10", f"{y}-11-10"], f"{y + 1}-03-10")
        _year(fs, "da", y, [5, 5, 5, 5], [f"{y}-05-10", f"{y}-08-10", f"{y}-11-10"], f"{y + 1}-03-10", ytd_only=True)
        _year(fs, "net_income", y, [10, 10, 10, 10], [f"{y}-05-10", f"{y}-08-10", f"{y}-11-10"], f"{y + 1}-03-10")
    m = fs.metrics(D("2025-12-31"), D("2026-04-01"))                     # caixa op. 100 / EBITDA 100 = 1,0×
    assert "fcf_descolado_do_lucro" not in m["flags"]
    fs.add("cfo", Fact(D("2025-01-01"), D("2025-12-31"), 900, D("2026-03-10"), rank=-1))   # 9× o EBITDA
    m = fs.metrics(D("2025-12-31"), D("2026-04-01"))
    assert "fcf_descolado_do_lucro" in m["flags"] and facts.kill_action("fcf_ttm", m["flags"]) == "REVISAR"


def test_capex_cvm_por_descricao():
    vals = {"6.02": -2049, "6.02.01": -2207, "6.02.02": -56, "6.02.03": 9, "6.02.05": -33, "6.02.10": 264}
    desc = {"6.02": "caixa liquido atividades de investimento", "6.02.01": "imobilizado", "6.02.02": "intangivel",
            "6.02.03": "recebimento na venda de ativo imobilizado", "6.02.05": "aplicacoes financeiras",
            "6.02.10": "resgate de aplicacoes financeiras"}
    assert cvm._capex(vals, desc) == -2263
    vals2 = {"6.02.01": -10, "6.02.01.01": -7, "6.02.01.02": -3}
    desc2 = {"6.02.01": "aquisicao de imobilizado e intangivel", "6.02.01.01": "aquisicao de imobilizado",
             "6.02.01.02": "aquisicao de intangivel"}
    assert cvm._capex(vals2, desc2) == -10                          # soma só as folhas, sem contar o pai


def test_dre_comparativa_zerada_e_lacuna():
    fs = FactSet("BR", "x")
    rows = [{"DT_INI_EXERC": "2023-01-01", "DT_FIM_EXERC": "2023-03-31", "CD_CONTA": c, "DS_CONTA": "x",
             "VL_CONTA": "0", "ESCALA_MOEDA": "MIL"} for c in ("3.01", "3.05", "3.11")]
    cvm._map_statement(fs, "DRE", rows, D("2024-05-10"), "teste")
    assert not fs.facts.get("revenue") and not fs.facts.get("net_income")


def _row(sym, **kw):
    base = {"symbol": sym, "status": "ok", "roic": 0.1, "revenue_ttm_yoy": 0.05, "margin_stability": -0.01,
            "fcf_yield": 0.05, "earnings_yield": 0.05, "net_debt_ebitda": 1.0, "net_income_ttm": 1.0, "value_trap": False}
    base.update(kw)
    return base


def test_percentil_com_empate_e_ausente():
    rows = [_row("A", roic=0.3), _row("B", roic=0.1), _row("C", roic=0.1), _row("D", roic=None)]
    p = screens.pct_ranks(rows, "roic")
    assert p["A"] == 3 / 3 - 0.5 / 3 and p["B"] == p["C"] and "D" not in p
    q = screens.pct_ranks(rows, "roic", higher_better=False)
    assert q["A"] < q["B"]


def test_pool_c_filtros_e_componentes():
    rows = [_row("BOM", fcf_yield=0.2, earnings_yield=0.2, roic=0.3, net_debt_ebitda=-1.0),
            _row("PREJ", net_income_ttm=-5.0, fcf_yield=0.5, earnings_yield=-0.1),
            _row("TRAP", value_trap=True, fcf_yield=0.4, earnings_yield=0.4),
            _row("SEMVAL", fcf_yield=None, earnings_yield=None),
            _row("EBNEG", net_debt_ebitda=math.inf),
            _row("SEMDIV", net_debt_ebitda=None), _row("SEMLUCRO", net_income_ttm=None), _row("IPO", value_trap=None),
            _row("UMEVENTO", flags=["receita_concentrada"], fcf_yield=0.9, earnings_yield=0.9)] + [_row(f"X{i}") for i in range(4)]
    out = {r["symbol"]: r for r in screens.score(rows)}
    assert out["PREJ"]["score_c"] is None and out["PREJ"]["c_excluded"] == "prejuizo"
    assert out["SEMLUCRO"]["c_excluded"] == "sem_lucro_ttm"              # dado ausente não é prejuízo
    assert out["IPO"]["score_c"] is None and out["IPO"]["c_excluded"] == "sem_historico"
    assert out["UMEVENTO"]["score_c"] is None and out["UMEVENTO"]["c_excluded"] == "receita_concentrada"
    assert out["TRAP"]["score_c"] is None and out["TRAP"]["c_excluded"] == "value_trap"
    assert out["SEMVAL"]["score_c"] is None                              # valor é obrigatório no Pool C
    assert out["SEMDIV"]["score_c"] is not None                          # alavancagem ausente: mediana, 2 de 3
    assert out["EBNEG"]["score_c"] < out["X0"]["score_c"]                # EBITDA <= 0 é a pior alavancagem
    assert out["BOM"]["pool_c"] and sum(r["pool_c"] for r in out.values()) == math.ceil(8 * 0.2)


def test_pool_w_exige_dois_de_tres_e_pega_o_quintil():
    rows = [_row(f"S{i}", roic=i / 10, revenue_ttm_yoy=i / 20) for i in range(11)]
    rows.append(_row("UM", roic=0.9, revenue_ttm_yoy=None, margin_stability=None))
    out = {r["symbol"]: r for r in screens.score(rows)}
    assert out["UM"]["score_w"] is None
    pool = sorted(s for s, r in out.items() if r["pool_w"])
    assert pool == ["S10", "S9"]                                         # S0 (ROIC 0) fora; ceil(10 × 0,2) = 2


def test_teto_setorial_pula_o_excesso_e_pega_o_proximo():
    # 20 pontuados → pool de 4, teto 35% → no máximo 1 por setor (floor 1,4). Os 3 melhores são do mesmo setor.
    rows = [_row(f"S{i:02d}", roic=1 - i / 100, revenue_ttm_yoy=1 - i / 100) for i in range(20)]
    for r in rows:
        r["sector"] = "Cons" if r["symbol"] in ("S00", "S01", "S02") else ("" if r["symbol"] == "S05" else f"X{r['symbol']}")
    out = {r["symbol"]: r for r in screens.score(rows)}
    pool = sorted(s for s, r in out.items() if r["pool_w"])
    assert pool == ["S00", "S03", "S04", "S05"]                          # S01 e S02 pulados; sem setor não tem teto


def test_recorte_do_pacote_sao_os_50_maiores_do_pool_com_teto():
    rows = [_row(f"S{i:03d}", roic=1 - i / 1000, revenue_ttm_yoy=1 - i / 1000) for i in range(400)]
    for i, r in enumerate(rows):
        r["sector"] = "Tech" if i < 40 else f"X{i % 7}"
    out = screens.score(rows)
    pool = [r for r in out if r["pool_w"]]
    pacote = [r for r in out if r["pacote_w"]]
    assert len(pool) == 80 and len(pacote) == 50 and all(r["pool_w"] for r in pacote)
    assert sum(r["sector"] == "Tech" for r in pacote) == 17                # floor(0,35 × 50)
    small = screens.score([_row(f"B{i}") for i in range(10)])
    assert [r["pacote_w"] for r in small] == [r["pool_w"] for r in small]  # pool < 50: o pacote é o pool todo


def test_componente_ausente_vale_a_mediana_e_nao_sobe_o_score():
    # Antes: sem FCF e sem dívida, o score era só EY e ROIC altos (IRWD 1º do Pool C dos EUA).
    rows = [_row(f"X{i}", fcf_yield=i / 100, earnings_yield=i / 100, roic=i / 100, net_debt_ebitda=3 - i / 10)
            for i in range(10)]
    rows.append(_row("FURO", fcf_yield=None, earnings_yield=0.095, roic=0.095, net_debt_ebitda=None))
    out = {r["symbol"]: r for r in screens.score(rows)}
    assert out["FURO"]["score_c"] < out["X9"]["score_c"]
    assert abs(out["FURO"]["score_c"] - ((0.5 + 10.5 / 11) / 2 + 10.5 / 11 + 0.5) / 3) < 1e-9


def test_pool_w_exige_roic_positivo():
    rows = [_row(f"S{i}", roic=i / 10, revenue_ttm_yoy=i / 20) for i in range(1, 11)]
    rows.append(_row("BIOTECH", roic=-0.52, revenue_ttm_yoy=2.0, margin_stability=0.0))   # KYMR
    out = {r["symbol"]: r for r in screens.score(rows)}
    assert out["BIOTECH"]["score_w"] is None and out["BIOTECH"]["w_excluded"] == "roic_negativo"


def _metrics_company(market="US", tax=None, debt_current=None, parent=None, total=None):
    fs = FactSet(market, "x")
    for i, (s_, e_) in enumerate((("2025-01-01", "2025-03-31"), ("2025-04-01", "2025-06-30"),
                                  ("2025-07-01", "2025-09-30"), ("2025-10-01", "2025-12-31"))):
        for c, v in (("revenue", 1000), ("operating_income", 100), ("pretax_income", 100), ("net_income", 80),
                     ("da", 10), ("cfo", 90), ("capex", 20)):
            fs.add(c, Fact(D(s_), D(e_), v, D("2026-02-01")))
        if tax is not None:
            fs.add("income_tax", Fact(D(s_), D(e_), tax, D("2026-02-01")))
        if parent is not None:
            fs.add("net_income_parent", Fact(D(s_), D(e_), parent, D("2026-02-01")))
        if total is not None:
            fs.add("net_income_total", Fact(D(s_), D(e_), total, D("2026-02-01")))
    for c, v in (("total_assets", 2000), ("current_liabilities", 500), ("cash", 100)):
        fs.add(c, Fact(None, D("2025-12-31"), v, D("2026-02-01")))
    if debt_current is not None:
        fs.add("debt_current", Fact(None, D("2025-12-31"), debt_current, D("2026-02-01")))
    return fs.metrics(D("2025-12-31"), D("2026-03-01"))


def test_credito_fiscal_nao_vira_despesa():
    assert _metrics_company("US", tax=25)["tax_rate_used"] == 0.25
    assert _metrics_company("US", tax=-25)["tax_rate_used"] == 0.21          # crédito: alíquota padrão
    assert _metrics_company("BR", tax=-25)["tax_rate_used"] == 0.25          # CVM: despesa é negativa


def test_divida_de_curto_prazo_e_capital_empregado():
    sem = _metrics_company(tax=21)["roic"]                                    # 400×0,79 / (2000−500−100)
    com = _metrics_company(tax=21, debt_current=200)["roic"]                  # / (2000−300−100)
    assert abs(sem - 316 / 1400) < 1e-9 and abs(com - 316 / 1600) < 1e-9


def test_minoritarios_relevantes_reduzem_lucro_e_fcf_do_controlador():
    m = _metrics_company(parent=30, total=80)
    assert "minoritarios_relevantes" in m["flags"] and abs(m["parent_share"] - 0.375) < 1e-9
    mult = valuation.multiples(m, 1000.0)
    assert mult["earnings_yield"] == 120 / 1000 and abs(mult["fcf_yield"] - 280 * 0.375 / 1000) < 1e-9


def test_universo_um_emissor_sem_financeiras():
    import tempfile
    orig = screens.UNIVERSE_DIR
    with tempfile.TemporaryDirectory() as d:
        header = "symbol,class,name,sector,price,adtv20,market_cap,first_seen"
        body = ["PETR3,ACAO,P,Petróleo,40,5e8,,2018-01-01", "PETR4,ACAO,P,Petróleo,41,2e9,,2018-01-01",
                "ITUB4,ACAO,I,Financeiro,30,1e9,,2018-01-01", "KLBN11,UNIT,K,Materiais,20,1e8,,2018-01-01",
                "AAPL34,BDR,A,Tecnologia,50,1e8,,2018-01-01", "BOVA11,ETF,B,ETF,100,1e9,,2018-01-01"]
        Path(d, "BR_2026-12-03.csv").write_text("\n".join([header] + body) + "\n", encoding="utf-8")
        Path(d, "BR_2026-12-10.csv").write_text(header + "\n", encoding="utf-8")   # depois da data: ignorado
        screens.UNIVERSE_DIR = Path(d)
        try:
            assert [r["symbol"] for r in screens.eligible("BR", D("2026-12-04"))] == ["KLBN11", "PETR4"]
        finally:
            screens.UNIVERSE_DIR = orig



# ---------------------------------------------------------------- pré-requisitos das base rates (2026-12-04)
def test_fsds_inicio_estimado_pelo_mes():
    from desk.fundamental import fsds
    assert fsds._month_start(D("2026-06-30"), 2) == D("2026-01-01")
    assert fsds._month_start(D("2026-06-27"), 1) == D("2026-04-01")          # 52/53 semanas: mesmo mês
    assert fsds._month_start(D("2026-01-03"), 4) == D("2025-01-01")          # ano que avançou para janeiro
    assert fsds._month_start(D("2025-09-27"), 4) == D("2024-10-01")


def _fsds_db(tmp):
    from desk.fundamental import fsds
    orig = fsds.DB_PATH
    fsds.DB_PATH = Path(tmp) / "fsds.sqlite"
    con = fsds.connect()
    subs = [("A-1", 7, "X", 4911, "10-Q", "20260331", "2026", "Q1", "2026-05-05", "1231", 0, 1, "", "US", "", "q"),
            ("A-2", 7, "X", 4911, "10-Q", "20260630", "2026", "Q2", "2026-08-04", "1231", 0, 8, "", "US", "", "q")]
    con.executemany("INSERT INTO sub VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", subs)
    nums = [(7, "A-1", "us-gaap", "Revenues", "2026-03-31", 1, "USD", 100.0),
            (7, "A-2", "us-gaap", "Revenues", "2026-06-30", 1, "USD", 110.0),
            (7, "A-2", "us-gaap", "Revenues", "2026-06-30", 2, "USD", 210.0),
            (7, "A-2", "us-gaap", "Assets", "2026-06-30", 0, "USD", 1000.0)]
    con.executemany("INSERT INTO num VALUES (?,?,?,?,?,?,?,?)", nums)
    con.commit()
    con.close()
    return orig


def test_fsds_completa_so_o_filing_que_falta():
    import tempfile
    from desk.fundamental import fsds
    with tempfile.TemporaryDirectory() as tmp:
        orig = _fsds_db(tmp)
        try:
            cf = {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [
                {"start": "2025-12-28", "end": "2026-03-31", "val": 100.0, "accn": "A-1", "form": "10-Q",
                 "filed": "2026-05-05"}]}}}}}
            raw = fsds.supplement(cf, 7)
            rev = raw["facts"]["us-gaap"]["Revenues"]["units"]["USD"]
            assert sorted(r["accn"] for r in rev) == ["A-1", "A-2", "A-2"]      # A-1 já estava: não repete
            six = next(r for r in rev if r["accn"] == "A-2" and r["val"] == 210.0)
            assert six["start"] == "2025-12-28"                                   # encaixa no início conhecido
            q2 = next(r for r in rev if r["accn"] == "A-2" and r["val"] == 110.0)
            assert q2["start"] == "2026-04-01" and q2["filed"] == "2026-08-04"
            assert raw["facts"]["us-gaap"]["Assets"]["units"]["USD"][0].get("start") is None
        finally:
            fsds.DB_PATH = orig


def test_antecessor_so_ate_a_nova_registrante():
    import tempfile
    from desk.fundamental import edgar, fsds
    with tempfile.TemporaryDirectory() as tmp:
        orig = _fsds_db(tmp)                                     # CIK 7 = antecessor (filings de 2026-05 e 2026-08)
        orig_p, orig_cf = dict(fsds.PREDECESSORS), edgar.company_facts
        try:
            fsds.PREDECESSORS[99] = (7,)
            edgar.company_facts = lambda cik, h=0: {"facts": {}}
            new = {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [
                {"start": "2026-04-01", "end": "2026-06-30", "val": 111.0, "accn": "N-1", "form": "10-Q",
                 "filed": "2026-07-01"}]}}}}}
            raw = fsds.supplement(new, 99)
            accns = sorted(r["accn"] for r in raw["facts"]["us-gaap"]["Revenues"]["units"]["USD"])
            assert accns == ["A-1", "N-1"]                       # A-2 (2026-08, já subsidiária) não entra
        finally:
            fsds.DB_PATH, fsds.PREDECESSORS, edgar.company_facts = orig, orig_p, orig_cf


def test_raiz_reaproveitada_usa_o_ticker_do_fca():
    orig = (cvm.b3_issuers, cvm.filer_cnpjs, cvm.ticker_map)
    try:
        cvm.b3_issuers = lambda: {"EMBR": {"cnpj": "04.310.364/0001-29", "name": "EMBRAST", "status": "A"},
                                  "PETR": {"cnpj": "33.000.167/0001-01", "name": "PETROBRAS", "status": "A"}}
        cvm.filer_cnpjs = lambda y: {"07.689.002": "07.689.002/0001-89", "33.000.167": "33.000.167/0001-01"}
        cvm.ticker_map = lambda y: ({"EMBR3": {"cnpj": "07.689.002/0001-89", "name": "EMBRAER"}} if y == 2020 else {})
        cvm._FCA_YEARS.clear()
        res = cvm.resolve(["EMBR3", "PETR4"], 2022)                              # FCA de 2022 falho: acha em 2020
        assert res["EMBR3"]["cnpj"] == "07.689.002/0001-89"                    # Embraer, não a Embrast
        assert res["PETR4"]["cnpj"] == "33.000.167/0001-01"
    finally:
        cvm.b3_issuers, cvm.filer_cnpjs, cvm.ticker_map = orig
        cvm._FCA_YEARS.clear()


def test_ancora_historica_janela_larga_e_pvpa():
    orig_b3, orig_p = cvm.b3_share_counts, valuation.price_at
    try:
        cvm.b3_share_counts = lambda root: {"on": 1.5e9, "pn": 0, "total": 1.5e9}
        fs = FactSet("BR", "x")
        fs.add("shares", Fact(None, D("2021-03-31"), 1_000_000, D("2021-05-10")))    # milhares; emitiu 50% depois
        cvm.anchor_shares(fs, "ABCD", live=False)
        assert fs.facts["shares"][0].value == 1e9                                     # unidade decidida (1,5× cabe)
        fs = FactSet("BR", "y")
        fs.add("shares", Fact(None, D("2021-03-31"), 1_000_000, D("2021-05-10")))
        cvm.anchor_shares(fs, "ABCD", live=True)                                      # screen de hoje: estrita
        assert fs.facts["shares"][0].value == 1_000_000 and any("acoes_divergem_b3" in n for n in fs.notes)
        # grupamento fora da tabela de eventos (40×): cai no P/VPA na data do documento
        cvm.b3_share_counts = lambda root: {"on": 2.5e7, "pn": 0, "total": 2.5e7}
        valuation.price_at = lambda m, s, d: (d, 2.0) if s == "VIIA3" and d <= D("2023-06-30") else None
        fs = FactSet("BR", "z")
        fs.add("shares", Fact(None, D("2023-06-30"), 1_000_000, D("2023-08-10")))
        fs.add("shares", Fact(None, D("2023-09-30"), 1_000_000, D("2023-11-08")))    # sem preço: ticker mudou
        fs.add("equity", Fact(None, D("2023-06-30"), 4e9, D("2023-08-10")))
        cvm.anchor_shares(fs, "BHIA", live=False, symbol="VIIA3")
        assert all(f.value == 1e9 for f in fs.facts["shares"]) and "acoes_ancora_pl" in fs.notes
    finally:
        cvm.b3_share_counts, valuation.price_at = orig_b3, orig_p


def test_sem_ancora_tira_o_valor_de_mercado():
    orig = _priced({"ABCD3": (D("2023-06-30"), 10.0)})
    try:
        fs = FactSet("BR", "x")
        fs.add("shares", Fact(None, D("2023-03-31"), 1e8, D("2023-05-10")))
        fs.notes.append("acoes_sem_ancora_b3")                    # ativa sem contagem na B3: segue como antes
        assert valuation.market_cap(fs, "ABCD3", D("2023-06-30"))["market_cap"] == 1e9
        fs.notes.append("acoes_sem_ancora")                       # deslistada sem P/VPA possível: sem valor
        assert valuation.market_cap(fs, "ABCD3", D("2023-06-30"))["market_cap"] is None
    finally:
        valuation.price_at = orig


def test_universo_historico_b3_com_deslistadas():
    import sqlite3
    from desk.fundamental import history
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE bars (source, symbol, date, close, value_traded)")
    con.execute("CREATE TABLE b3_instruments (symbol, date, codbdi, especi, name, tpmerc)")
    sess = [f"2023-01-{d:02d}" for d in range(2, 32)][:22]
    for s, adtv, codbdi in (("OLDC3", 2e7, "02"), ("RJUD3", 9e7, "08"), ("THIN3", 1e7, "02")):
        con.execute("INSERT INTO b3_instruments VALUES (?,?,?,?,?,?)", (s, sess[-1], codbdi, "ON NM", s, "010"))
        for d in sess:
            con.execute("INSERT INTO bars VALUES ('b3',?,?,?,?)", (s, d, 10.0, adtv))
    for d in sess:   # fracionário soma no ADTV: 1e7 + 6e6 passa de R$15 mi
        con.execute("INSERT INTO bars VALUES ('b3','THIN3F',?,10.0,6e6)", (d,))
    first = {"OLDC3": "2020-01-02", "RJUD3": "2020-01-02", "THIN3": "2020-01-02"}
    rows, why = history.build_br(D(sess[-1]), con, sess, first, {"OLDC": "Bens Industriais"})
    assert [r["symbol"] for r in rows] == ["OLDC3", "THIN3"]       # RJUD3 (codbdi 08, recuperação judicial) fora
    assert rows[0]["sector"] == "Bens Industriais"
    first["THIN3"] = "2022-06-01"                                              # menos de 1 ano de histórico
    rows, _ = history.build_br(D(sess[-1]), con, sess, first, {})
    assert [r["symbol"] for r in rows] == ["OLDC3"]
    assert history.month_ends(["2023-01-30", "2023-01-31", "2023-02-27", "2023-02-28"], D("2023-01-01"),
                              D("2023-02-28")) == [D("2023-01-31"), D("2023-02-28")]


# ---------------------------------------------------------------- base rates (desenho aprovado, decisões 14 a 20)
def _days(n, start="2024-01-02"):
    from datetime import timedelta
    d0 = D(start)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def test_retorno_total_com_desdobramento_e_provento():
    from desk.fundamental import baserates as br
    d = _days(5)
    # dia 2: desdobramento 2:1 (preço cai à metade); dia 3: provento de 1 com fechamento 10 → reinveste 10%
    s = br.Series("X", d, [20, 20, 10, 10, 11], [20, 20, 10, 10, 11], splits={d[2]: 2.0}, divs={d[3]: 1.0})
    w, last = br.growth(s, d[0], d[4])
    assert abs(w - 2 * 1.1 * 11 / 20) < 1e-12 and last == d[4]
    w, _ = br.growth(s, d[2], d[4])                     # comprado no dia do desdobramento: já no preço
    assert abs(w - 1.1 * 11 / 10) < 1e-12


def test_saida_da_bolsa_congela_o_excesso():
    from desk.fundamental import baserates as br
    d = _days(30)
    bench = br.Series("B", d, [100.0] * 30, [100.0 + i for i in range(30)])
    ativo = br.Series("X", d[:10], [50.0] * 10, [50.0] * 9 + [60.0])        # OPA: último fechamento 60, some no dia 9
    r = br.outcome(ativo, bench, d, 0, 25)
    assert r["exited"] and r["last_price_day"] == d[9]
    esperado = 60 / 50 * (124 / 109) - 1                                    # depois da saída rende o índice
    assert abs(r["ret"] - esperado) < 1e-12 and abs(r["bench"] - 0.24) < 1e-12
    assert r["o"] == int(r["ret"] - 0.24 >= 0.05)


def _price_db(rows, events=()):
    import sqlite3
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE bars (source, symbol, date, open, close)")
    con.execute("CREATE TABLE events (source, symbol, date, kind, value)")
    con.executemany("INSERT INTO bars VALUES ('b3',?,?,?,?)", rows)
    con.executemany("INSERT INTO events VALUES ('yahoo',?,?,?,?)", events)
    return con


def test_ticker_renomeado_e_emendado_so_se_continuo():
    from desk.fundamental import baserates as br
    d = _days(6)
    rows = [("OLDX3", x, 10.0, 10.0) for x in d[:3]] + [("NEWX3", x, 10.5, 10.5) for x in d[3:]]
    # provento do Yahoo no ticker novo, numa data do ticker antigo, e desdobramento 2:1 depois: provento × 2
    ev = [("NEWX3", d[1], "dividend", 0.25), ("NEWX3", d[5], "split", 2.0)]
    s = br.b3_series(_price_db(rows, ev), "OLDX3", "NEWX3")
    assert s.chained_to == "NEWX3" and len(s.dates) == 6 and s.divs[d[1]] == 0.5
    rows = [("OLDX3", x, 10.0, 10.0) for x in d[:3]] + [("NEWX3", x, 13.0, 13.0) for x in d[3:]]
    s = br.b3_series(_price_db(rows), "OLDX3", "NEWX3")                     # 30% de salto: não emenda
    assert s.chained_to is None and len(s.dates) == 3 and any("descontinuo" in n for n in s.notes)


def test_media_por_mes_bootstrap_e_haircut():
    from desk.fundamental import baserates as br
    e = [{"month": "2020-01", "o": 1}] * 10 + [{"month": "2020-02", "o": 0}] * 30 + [{"month": "2020-03", "o": 1}] * 9
    assert br.monthly_rates(e) == {"2020-01": 1.0, "2020-02": 0.0}          # mês com 9 fica fora; meses pesam igual
    a, b = br.block_bootstrap([0.3, 0.4, 0.5, 0.6] * 6), br.block_bootstrap([0.3, 0.4, 0.5, 0.6] * 6)
    assert a == b and a[0] <= 0.45 <= a[1]
    assert abs(br.haircut(0.40, 0.43) + 0.03) < 1e-12 and br.haircut(0.45, 0.43) == 0.0

def test_proventos_da_controladora_e_composicao_da_unit():
    from desk.fundamental import dividends
    fs = FactSet("BR", "x")
    rows = [{"DT_INI_EXERC": "2024-01-01", "DT_FIM_EXERC": "2024-06-30", "CD_CONTA": c, "DS_CONTA": t, "VL_CONTA": v,
             "ESCALA_MOEDA": "MIL"} for c, t, v in (
        ("6.03", "Caixa Liquido Atividades de Financiamento", "-900"),
        ("6.03.04", "Dividendos e JCP pagos", "-300"),
        ("6.03.05", "Dividendos pagos a nao controladores", "-500"),
        ("6.01.02.03", "Dividendos recebidos de controladas", "200"))]
    cvm._map_parent_dividends(fs, rows, D("2024-08-10"), "ITR")
    f = fs.facts["dividends_paid_parent"][0]
    assert f.value == 300_000 and f.start == D("2024-01-01")      # só o que a controladora pagou, positivo
    d = _days(30)
    rows = [("ABCD11", x, 30.0, 30.3) for x in d] + [("ABCD4", x, 10.0, 10.1) for x in d]
    assert dividends.unit_factor(_price_db(rows), "ABCD11") == 3.0 and dividends.unit_factor(_price_db(rows), "ABCD4") == 1.0
    r = dividends.validate([({"2024-03-01": 1.0}, {}, {"2024-06-28": 10.0}, ["2024-06-28"])])
    assert r["n"] == 0                                            # sem proventos no Yahoo: não há referência


def test_emenda_em_outra_classe_da_mesma_companhia():
    from desk.fundamental import baserates as br
    d = _days(6)
    assert br.successors("CPLE6", "CPLE")[:2] == ["CPLE6", "CPLE3"] and br.successors("ELET3", "AXIA")[0] == "AXIA3"
    rows = ([("ABCD6", x, 10.0, 10.0) for x in d[:3]] + [("ABCD3", x, 10.2, 10.2) for x in d[3:]]
            + [("ABCD4", x, 10.0, 10.0) for x in d])                              # PN seguiu negociando: não emenda
    s = br.b3_series(_price_db(rows, [("ABCD4", d[1], "dividend", 1.0)]), "ABCD6", br.successors("ABCD6", "ABCD"))
    assert s.chained_to == "ABCD3" and len(s.dates) == 6 and not s.divs               # sem proventos de outra classe


def test_nome_do_pregao_contra_denominacao_da_cvm():
    from desk.fundamental import history
    assert history.name_matches("ALL AMER LAT", "ALL - AMÉRICA LATINA LOGISTICA S.A.")
    assert history.name_matches("HRT PETROLEO", "HRT PARTICIPAÇÕES EM PETRÓLEO S.A.")
    assert history.name_matches("TAM S/A", "TAM S.A.")
    assert not history.name_matches("TRACTEBEL", "ENGIE BRASIL ENERGIA S.A.")
    assert not history.name_matches("IMC HOLDINGS", "INTERNATIONAL MEAL COMPANY HOLDINGS S/A")


def test_acoes_do_fre_pela_data_de_recebimento_e_sem_escala():
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("fre_cia_aberta_2013.csv", "CNPJ_CIA;DT_REFER;VERSAO;DT_RECEB\n11.111.111/0001-11;2013-01-01;3;2013-05-20\n")
        z.writestr("fre_cia_aberta_capital_social_2013.csv",
                   "CNPJ_Companhia;Data_Referencia;Versao;Tipo_Capital;Data_Autorizacao_Aprovacao;"
                   "Quantidade_Acoes_Ordinarias;Quantidade_Acoes_Preferenciais;Quantidade_Total_Acoes\n"
                   "11.111.111/0001-11;2013-01-01;3;Capital Integralizado;2009-04-01;100;50;150\n"
                   "11.111.111/0001-11;2013-01-01;3;Capital Integralizado;2012-04-01;200;100;300\n"
                   "11.111.111/0001-11;2013-01-01;3;Capital Emitido;2012-04-01;999;999;1998\n")
    old = cvm.download
    cvm.download = lambda kind, y: zipfile.ZipFile(io.BytesIO(buf.getvalue()))
    try:
        out = {"11.111.111/0001-11": FactSet("BR", "x")}
        cvm._load_fre(2013, set(out), out)
    finally:
        cvm.download = old
    fs = out["11.111.111/0001-11"]
    f = fs.facts["shares"]
    assert len(f) == 1 and f[0].value == 300 and f[0].end == D("2013-05-20")    # aprovação mais recente, na data da CVM
    assert fs.facts["shares_pn"][0].value == 100
    cvm._harmonize_shares(fs)
    assert fs.facts["shares"][0].value == 300                                     # FRE fica fora da harmonização


def test_salto_do_mercado_inteiro_nao_e_desdobramento():
    from desk.fundamental import baserates as br
    d = _days(40)
    rows = [("BOVA11", x, 100.0, 100.0) for x in d[:20]] + [("BOVA11", x, 84.0, 84.0) for x in d[20:]]
    rows += [("ABCD3", x, 10.0, 10.0) for x in d[:20]] + [("ABCD3", x, 4.6, 4.6) for x in d[20:]]
    con = _price_db(rows)
    assert d[20] in br._market_moves(con)
    s = br.b3_series(con, "ABCD3")
    assert not s.splits and "desdobramento_detectado" not in s.notes     # queda de 54% com o mercado: não é 2:1


def test_salto_sem_evento_deixa_a_entrada_sem_desfecho():
    from desk.fundamental import baserates as br
    d = _days(30)
    rows = [("BOVA11", x, 100.0, 100.0) for x in d]
    rows += [("ABCD3", x, 6.0, 6.0) for x in d[:10]] + [("ABCD3", x, 235.0, 235.0) for x in d[10:]]   # ×39, sem evento
    con = _price_db(rows)
    s, b = br.b3_series(con, "ABCD3"), br.b3_series(con, "BOVA11")
    assert s.jumps == [d[10]]
    assert br.outcome(s, b, d, 2, 20)["status"] == "salto_sem_evento"
    assert br.outcome(s, b, d, 12, 10)["o"] == 0                       # entrada depois do salto: mede normalmente


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
