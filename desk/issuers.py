"""Emissor e setor de cada ativo, para o teto por emissor e o limite por setor (Rulebook v1.2, Seções 4 e 5).

Emissor (chave comparável entre os books BR e US do mesmo trader):
- B3, ação ou unit: raiz de 4 letras ("BR:PETR"), então PETR3 e PETR4 são o mesmo emissor;
- BDR: a ação americana do mapa `universe/bdr_emissor.csv` ("US:AAPL"); BDR fora do mapa fica sem emissor (aviso);
- EUA, ação, ADR ou ETF: o próprio código ("US:AAPL"), com classes da mesma empresa unificadas (GOOG → GOOGL);
- ETF e FII da B3: sem emissor (não têm par do outro lado).

Setor: na B3, a Classificação Setorial oficial (desk/sectors_br.py); BDR herda o setor da empresa americana,
traduzido para a classificação da B3, porque o limite por setor compara ativos do mesmo book.
"""
from __future__ import annotations

import csv
from functools import lru_cache

from .config import REPO_ROOT
from .sectors_br import CLASS_SECTOR, load_map

BDR_MAP_PATH = REPO_ROOT / "universe" / "bdr_emissor.csv"
US_ALIAS = {"GOOG": "GOOGL", "BRK.A": "BRK.B", "FOX": "FOXA", "NWS": "NWSA"}
NASDAQ_TO_B3 = {
    "Technology": "Tecnologia da Informação", "Consumer Discretionary": "Consumo Cíclico",
    "Consumer Staples": "Consumo não Cíclico", "Finance": "Financeiro", "Real Estate": "Financeiro",
    "Health Care": "Saúde", "Industrials": "Bens Industriais", "Energy": "Petróleo. Gás e Biocombustíveis",
    "Utilities": "Utilidade Pública", "Basic Materials": "Materiais Básicos", "Telecommunications": "Comunicações",
    "Miscellaneous": "Não Classificados", "ETF": "ETF",
}


@lru_cache(maxsize=1)
def bdr_map() -> dict[str, dict]:
    if not BDR_MAP_PATH.exists():
        return {}
    with open(BDR_MAP_PATH, encoding="utf-8") as f:
        return {r["bdr"]: r for r in csv.DictReader(f)}


def issuer(market: str, symbol: str, cls: str) -> str | None:
    if market == "US":
        return "US:" + US_ALIAS.get(symbol, symbol)
    if cls == "BDR":
        r = bdr_map().get(symbol)
        return "US:" + US_ALIAS.get(r["us_symbol"], r["us_symbol"]) if r else None
    if cls in ("ACAO", "UNIT"):
        return "BR:" + symbol[:4]
    return None


def sector(market: str, symbol: str, cls: str, given: str | None = None) -> str | None:
    """Setor do ativo. Nos EUA vale o da Nasdaq (já no universo); na B3, o da classificação oficial."""
    if given:
        return given
    if market == "US":
        return None
    if cls in CLASS_SECTOR:
        return CLASS_SECTOR[cls]
    if cls == "BDR":
        r = bdr_map().get(symbol)
        return NASDAQ_TO_B3.get(r["us_sector"]) if r else None
    return (load_map()["roots"].get(symbol[:4]) or {}).get("sector")


def bdr_unmapped(symbols_cls: list[tuple[str, str]]) -> list[str]:
    return sorted(s for s, c in symbols_cls if c == "BDR" and s not in bdr_map())
