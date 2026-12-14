"""Releases de resultado da B3 (texto para o pacote): CVM IPE → PDF → texto.

Índice: IPE/DADOS/ipe_cia_aberta_AAAA.zip, linhas com Categoria "Dados Econômico-Financeiros" e Tipo "Press-release".
`Data_Entrega` é a data point-in-time. O PDF vem do RAD da CVM (Link_Download) e o texto sai com `pypdf`
(Python puro: não depende de DLL, então passa pelo Smart App Control). PDFs ficam em raw/ipe (regeneráveis).
"""
from __future__ import annotations

import io
import re
import time
from datetime import date

import requests

from . import cvm

PDF_DIR = cvm.RAW_DIR.parent / "ipe"
KEYWORDS = ("receita", "ebitda", "lucro", "margem")


_RESULT = re.compile(r"resultad|release|desempenho", re.I)


def index(year: int) -> list[dict]:
    """Press-releases (prioridade 0) e, para quem não usa essa categoria, apresentações/comunicados cujo assunto
    fala de resultado (prioridade 1)."""
    z = cvm.download("IPE", year)
    out = []
    for r in cvm._rows(z, f"ipe_cia_aberta_{year}.csv"):
        if r.get("Categoria") == "Dados Econômico-Financeiros" and r.get("Tipo") == "Press-release":
            r["prio"] = 0
        elif (r.get("Categoria") == "Comunicado ao Mercado" and _RESULT.search(r.get("Assunto", ""))
              and "transcri" not in r.get("Assunto", "").lower()):
            r["prio"] = 1
        else:
            continue
        out.append(r)
    return out


def latest(cnpj: str, as_of: date, idx: list[dict] | None = None) -> dict | None:
    rows = idx if idx is not None else index(as_of.year) + index(as_of.year - 1)
    mine = [r for r in rows if r["CNPJ_Companhia"] == cnpj and r["Data_Entrega"] <= as_of.isoformat()]
    if not mine:
        return None
    best = min(r["prio"] for r in mine)
    return max((r for r in mine if r["prio"] == best), key=lambda r: (r["Data_Entrega"], r["Versao"]))


def fetch(row: dict) -> bytes:
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    key = re.sub(r"[^A-Za-z0-9-]", "_", row["Protocolo_Entrega"]) + f"_v{row['Versao']}"
    p = PDF_DIR / f"{key}.bin"
    if p.exists():
        return p.read_bytes()
    # O RAD às vezes devolve a casca HTML da página de download; na tentativa seguinte vem o arquivo.
    content = b""
    for attempt in range(4):
        r = requests.get(row["Link_Download"], headers=cvm.UA, timeout=120)
        r.raise_for_status()
        content = r.content
        if content.startswith((b"%PDF", b"PK")):
            p.write_bytes(content)
            break
        time.sleep(2 * (attempt + 1))
    time.sleep(0.5)
    return content


def extract(blob: bytes) -> dict:
    """Texto e indicadores de qualidade da extração."""
    if not blob.startswith(b"%PDF"):
        return {"ok": False, "why": f"não é PDF (começa com {blob[:8]!r})", "text": ""}
    from pypdf import PdfReader
    t0 = time.perf_counter()
    try:
        reader = PdfReader(io.BytesIO(blob))
        pages = [(pg.extract_text() or "") for pg in reader.pages]
    except Exception as e:  # PDF corrompido ou criptografado
        return {"ok": False, "why": f"{type(e).__name__}: {e}", "text": ""}
    text = "\n".join(pages)
    low = text.lower()
    letters = sum(c.isalpha() for c in text)
    return {
        "ok": letters > 2000,
        "pages": len(pages),
        "empty_pages": sum(1 for p in pages if len(p.strip()) < 50),
        "chars": len(text),
        "alpha_ratio": letters / max(len(text), 1),
        "keywords": [k for k in KEYWORDS if k in low],
        "secs": time.perf_counter() - t0,
        "text": text,
    }
