"""Testes do dossiê (sem rede). Rodar: python tests/test_dossier.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from desk.fundamental import dossier  # noqa: E402


def test_html_vira_texto_sem_script():
    raw = b"<html><style>x{}</style><p>Revenue&nbsp;up <b>12%</b></p><table><tr><td>Q3</td><td>1,234</td></tr></table>" \
          b"<script>var a=1</script></html>"
    t = dossier.html_to_text(raw)
    assert "Revenue up 12%" in t and "Q3 | 1,234" in t and "var a" not in t and "x{}" not in t


def test_anexo_99_1():
    for n in ("ex99-1.htm", "ex991.htm", "a2026q3ex991.htm", "exhibit991.htm", "ex99_01.htm", "d123ex99.htm"):
        assert dossier._EX99.search(n), n
    for n in ("ex99-2.htm", "ex10-1.htm", "form8-k.htm"):
        assert not dossier._EX99.search(n), n


def test_base_rate_e_linha_de_admissao():
    br, us = dossier.base_rates("BR"), dossier.base_rates("US")
    assert set(br) >= {"W", "C", "universo"} and set(us) >= {"W", "C", "universo"}
    for b in (br, us):
        for k in ("W", "C", "universo"):
            assert abs(b[k]["admissao"] - b[k]["p12"] - 0.05) < 1e-9 and b[k]["ic90"][0] < b[k]["p12"] < b[k]["ic90"][1]
    assert br["W"]["p12"] == 0.3719          # tabela gerada em 2026-12-04
    assert us["W"]["p12"] < 0.401            # EUA: com haircut


def test_marcos_padronizados_do_dossie():
    """Decisão 29: o desk monta os 2 marcos padronizados ("a métrica TTM no próximo balanço > a de hoje") do dossiê."""
    cur = {"revenue_ttm_yoy": 0.12, "operating_margin": 0.18, "gross_margin": 0.4, "fcf_ttm": 1.5e9}
    std = dossier.standard_milestones(cur)
    assert [(x["key"], x["metric"], x["op"], x["value"], x["kind"]) for x in std] == [
        ("std_rev_yoy", "revenue_ttm_yoy", ">", 0.12, "standard"), ("std_op_margin", "operating_margin", ">", 0.18, "standard")]
    assert std[0]["text"].startswith("Receita TTM a/a no próximo balanço > receita TTM a/a atual")
    assert [x["metric"] for x in dossier.standard_milestones(dict(cur, revenue_ttm_yoy=None))] == ["operating_margin", "gross_margin"]
    d = {"symbol": "AAA", "name": "AAA Inc", "market": "US", "as_of": "2026-12-31", "screen": {}, "base_rates": {},
         "current": cur, "flags": [], "history": [], "multiples_history": [], "multiples_median_5y": {}, "kill_metrics": {},
         "release": None}
    md = dossier.markdown(d)
    assert "## Marcos padronizados do ticket (decisão 29)" in md and "| 2 | operating_margin |" in md
    assert "Nenhuma métrica disponível" in dossier.markdown(dict(d, current={}))


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"ok   {name}")
            except Exception as e:  # noqa: BLE001
                fails += 1
                print(f"FAIL {name}: {type(e).__name__}: {e}")
    print(f"\n{fails} falha(s)")
    sys.exit(1 if fails else 0)
