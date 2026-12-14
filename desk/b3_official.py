"""Arquivo oficial de cotações históricas da B3 (COTAHIST).

Fonte de verdade para preços da B3: traz todos os ativos negociados no dia, inclusive o
mercado fracionário e ativos que depois foram deslistados (sem viés de sobrevivência).
Preços são brutos (sem ajuste de proventos ou desdobramentos).

Layout (posições 1-based): https://www.b3.com.br — "Layout do arquivo de cotações históricas".
"""
from __future__ import annotations

import io
import zipfile
from datetime import date, datetime, timezone

import requests

from .config import HTTP_HEADERS
from .store import connect

BASE_URL = "https://bvmf.bmfbovespa.com.br/InstDados/SerHist/"

# TPMERC que interessam: 010 = mercado à vista (lote padrão), 020 = fracionário.
KEEP_TPMERC = {"010", "020"}

# (nome, início 1-based, fim 1-based)
_FIELDS = {
    "tipreg": (1, 2), "data": (3, 10), "codbdi": (11, 12), "codneg": (13, 24),
    "tpmerc": (25, 27), "nomres": (28, 39), "especi": (40, 49),
    "preabe": (57, 69), "premax": (70, 82), "premin": (83, 95), "preult": (109, 121),
    "totneg": (148, 152), "quatot": (153, 170), "voltot": (171, 188),
    "fatcot": (211, 217), "codisi": (231, 242),
}


def _f(line: str, name: str) -> str:
    s, e = _FIELDS[name]
    return line[s - 1:e]


def url_for(kind: str, d: date | int) -> str:
    """kind: 'D' (dia), 'M' (mês) ou 'A' (ano; d = ano inteiro)."""
    if kind == "D":
        return f"{BASE_URL}COTAHIST_D{d:%d%m%Y}.ZIP"
    if kind == "M":
        return f"{BASE_URL}COTAHIST_M{d:%m%Y}.ZIP"
    return f"{BASE_URL}COTAHIST_A{int(d)}.ZIP"


def download(url: str):
    """Devolve um iterador de linhas do TXT dentro do ZIP, lido em streaming (arquivo anual ≈ 1 GB de texto)."""
    r = requests.get(url, headers=HTTP_HEADERS, timeout=600)
    if r.status_code == 404 or not r.content.startswith(b"PK"):
        raise FileNotFoundError(f"COTAHIST indisponível: {url} (HTTP {r.status_code})")
    r.raise_for_status()
    z = zipfile.ZipFile(io.BytesIO(r.content))
    return io.TextIOWrapper(z.open(z.namelist()[0]), encoding="latin-1", newline="")


def parse(lines) -> list[dict]:
    rows = []
    for line in lines:
        line = line.rstrip("\r\n")
        if _f(line, "tipreg") != "01" or _f(line, "tpmerc") not in KEEP_TPMERC:
            continue
        fat = int(_f(line, "fatcot")) or 1
        px = lambda n: int(_f(line, n)) / 100 / fat  # noqa: E731
        d = _f(line, "data")
        rows.append({
            "date": f"{d[:4]}-{d[4:6]}-{d[6:]}",
            "symbol": _f(line, "codneg").strip(),
            "codbdi": _f(line, "codbdi"),
            "tpmerc": _f(line, "tpmerc"),
            "especi": _f(line, "especi").strip(),
            "name": _f(line, "nomres").strip(),
            "isin": _f(line, "codisi").strip(),
            "open": px("preabe"), "high": px("premax"), "low": px("premin"), "close": px("preult"),
            "volume": int(_f(line, "quatot")),
            "value_traded": int(_f(line, "voltot")) / 100,
            "trades": int(_f(line, "totneg")),
        })
    return rows


def ingest(rows: list[dict]) -> int:
    with connect() as con:
        con.executemany(
            """INSERT OR REPLACE INTO bars (source, symbol, date, open, high, low, close, adjclose,
                   volume, value_traded, trades)
               VALUES ('b3', :symbol, :date, :open, :high, :low, :close, NULL, :volume, :value_traded, :trades)""",
            rows,
        )
        con.executemany(
            """INSERT OR REPLACE INTO b3_instruments (date, symbol, codbdi, tpmerc, especi, name, isin)
               VALUES (:date, :symbol, :codbdi, :tpmerc, :especi, :name, :isin)""",
            rows,
        )
    return len(rows)


def sync(kind: str, d: date | int) -> dict:
    url = url_for(kind, d)
    rows = parse(download(url))
    n = ingest(rows)
    with connect() as con:
        con.execute(
            "INSERT OR REPLACE INTO fetch_log VALUES ('b3', ?, ?)",
            (url.rsplit("/", 1)[-1], datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )
    dates = sorted({r["date"] for r in rows})
    return {"url": url, "rows": n, "first_date": dates[0] if dates else None, "last_date": dates[-1] if dates else None}
