"""Testes de emissor e setor (teto por emissor e limite por setor). Rodar: python tests/test_issuers.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from desk import issuers  # noqa: E402


def test_emissor_cruza_bdr_e_acao_americana():
    assert issuers.issuer("BR", "AAPL34", "BDR") == issuers.issuer("US", "AAPL", "ACAO") == "US:AAPL"
    assert issuers.issuer("BR", "GOGL34", "BDR") == issuers.issuer("US", "GOOG", "ACAO") == "US:GOOGL"
    assert issuers.issuer("BR", "PETR3", "ACAO") == issuers.issuer("BR", "PETR4", "ACAO") == "BR:PETR"
    assert issuers.issuer("BR", "BOVA11", "ETF") is None and issuers.issuer("BR", "ZZZZ34", "BDR") is None


def test_setor_b3_e_bdr_na_mesma_classificacao():
    assert issuers.sector("BR", "PETR4", "ACAO") == "Petróleo. Gás e Biocombustíveis"
    assert issuers.sector("BR", "AAPL34", "BDR") == issuers.sector("BR", "TOTS3", "ACAO") == "Tecnologia da Informação"
    assert issuers.sector("BR", "BOVA11", "ETF") == "ETF" and issuers.sector("BR", "HGLG11", "FII") == "Imobiliário"
    assert issuers.sector("US", "AAPL", "ACAO", "Technology") == "Technology"


def test_todo_bdr_do_mapa_tem_setor_traduzido():
    for bdr, r in issuers.bdr_map().items():
        assert r["us_sector"] in issuers.NASDAQ_TO_B3, (bdr, r["us_sector"])


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
