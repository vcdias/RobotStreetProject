"""CDI diário pela API SGS do Banco Central (série 12, % ao dia)."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import requests

from . import calendars
from .config import BCB_CDI_SERIES, HTTP_HEADERS, HTTP_TIMEOUT
from .store import connect

SGS_URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{n}/dados"
MAX_SPAN_DAYS = 3600  # a API limita consultas diárias a 10 anos


def fetch(start: date, end: date) -> list[dict]:
    out = []
    cur = start
    while cur <= end:
        stop = min(end, cur + timedelta(days=MAX_SPAN_DAYS))
        r = requests.get(
            SGS_URL.format(n=BCB_CDI_SERIES),
            params={"formato": "json", "dataInicial": f"{cur:%d/%m/%Y}", "dataFinal": f"{stop:%d/%m/%Y}"},
            headers=HTTP_HEADERS, timeout=HTTP_TIMEOUT,
        )
        r.raise_for_status()
        for row in r.json():
            d = datetime.strptime(row["data"], "%d/%m/%Y").date()
            out.append({"date": d.isoformat(), "rate_pct_day": float(row["valor"])})
        cur = stop + timedelta(days=1)
    return out


def sync(start: date, end: date | None = None) -> dict:
    rows = fetch(start, end or date.today())
    with connect() as con:
        con.executemany("INSERT OR REPLACE INTO cdi VALUES (:date, :rate_pct_day)", rows)
    return {"rows": len(rows), "first_date": rows[0]["date"] if rows else None,
            "last_date": rows[-1]["date"] if rows else None,
            "last_rate_pct_day": rows[-1]["rate_pct_day"] if rows else None}


def factor(start: date, end: date) -> float:
    """Fator acumulado do CDI entre start (exclusive) e end (inclusive), a partir do cache.

    Falha alto se faltar algum pregão da B3 no cache, em vez de devolver 1,0 em silêncio.
    """
    with connect() as con:
        rows = con.execute("SELECT date, rate_pct_day FROM cdi WHERE date > ? AND date <= ? ORDER BY date",
                           (start.isoformat(), end.isoformat())).fetchall()
    have = {r["date"] for r in rows}
    expected = {d.isoformat() for d in calendars.sessions("BR", start + timedelta(days=1), end)}
    missing = sorted(expected - have)
    if missing:
        raise LookupError(f"CDI ausente no cache para {len(missing)} pregão(ões): {missing[:5]}... rode sync-cdi")
    f = 1.0
    for r in rows:
        f *= 1 + r["rate_pct_day"] / 100
    return f
