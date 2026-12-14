"""Setor das empresas da B3 pela Classificação Setorial oficial (API pública de empresas listadas da B3).

Usa o primeiro nível da classificação (setor econômico, ~11 setores), na mesma granularidade dos setores da Nasdaq
usados nos EUA, para o limite de posições por setor (Seção 5). O mapa fica em `universe/b3_setores.json` (no repo,
auditável), por raiz de 4 letras do código (PETR3 e PETR4 → PETR). ETFs ficam no setor "ETF" (como nos EUA) e FIIs
em "Imobiliário" (Seção 5). Raiz sem classificação na B3 fica sem setor e aparece em "sem_setor" no comando `universe`.
"""
from __future__ import annotations

import base64
import json
import time
from datetime import date

import requests

from .config import HTTP_HEADERS, HTTP_TIMEOUT, REPO_ROOT

API = "https://sistemaswebb3-listados.b3.com.br/listedCompaniesProxy/CompanyCall/"
MAP_PATH = REPO_ROOT / "universe" / "b3_setores.json"
CLASS_SECTOR = {"ETF": "ETF", "FII": "Imobiliário"}   # Seção 5: FIIs contam como setor "Imobiliário"


def _call(path: str, payload: dict) -> dict:
    url = API + path + "/" + base64.b64encode(json.dumps(payload).encode()).decode()
    for i in range(3):
        try:
            r = requests.get(url, headers=HTTP_HEADERS, timeout=HTTP_TIMEOUT)
            r.raise_for_status()
            r.encoding = "utf-8"
            return r.json()
        except (requests.RequestException, ValueError):
            if i == 2:
                raise
            time.sleep(2 * (i + 1))
    return {}


def _company_index() -> dict[str, list[str]]:
    """raiz de 4 letras → códigos CVM (uma raiz pode ter mais de um registro, ex. cancelados)."""
    idx: dict[str, list[str]] = {}
    page, pages = 1, 1
    while page <= pages:
        d = _call("GetInitialCompanies", {"language": "pt-br", "pageNumber": page, "pageSize": 120})
        pages = d["page"]["totalPages"]
        for c in d["results"]:
            if c.get("status") == "A":
                idx.setdefault(c["issuingCompany"], []).append(c["codeCVM"])
        page += 1
        time.sleep(0.2)
    return idx


def _sector_of(code_cvm: str) -> tuple[str | None, str | None]:
    d = _call("GetDetail", {"codeCVM": code_cvm, "language": "pt-br"})
    full = (d or {}).get("industryClassification") or ""
    top = full.split("/")[0].strip()
    return (top or None), (full or None)


def load_map() -> dict:
    if MAP_PATH.exists():
        return json.loads(MAP_PATH.read_text(encoding="utf-8"))
    return {"source": API, "updated": None, "roots": {}}


def ensure(roots: set[str]) -> dict:
    """Garante setor para as raízes pedidas, consultando a B3 só para as que faltam. Grava o mapa."""
    m = load_map()
    todo = sorted(r for r in roots if r not in m["roots"])
    if todo:
        idx = _company_index()
        for root in todo:
            sector = full = None
            for code in idx.get(root, []):
                sector, full = _sector_of(code)
                time.sleep(0.2)
                if sector:
                    break
            m["roots"][root] = {"sector": sector, "classification": full}
        m["updated"] = date.today().isoformat()
        MAP_PATH.write_text(json.dumps(m, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    return m

