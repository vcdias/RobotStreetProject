"""Calendário de resultados para o blackout (Rulebook v1.2, Seção 6): 5 pregões† sem abrir trade antes de resultado.

- EUA: calendário público da Nasdaq (api.nasdaq.com/api/calendar/earnings?date=AAAA-MM-DD), em cache no SQLite.
- B3: ainda sem fonte automática. O ticket pode declarar a data com a fonte; sem isso, o blackout fica
  "não verificado" no relatório.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import requests

from . import calendars
from .config import HTTP_HEADERS, HTTP_TIMEOUT
from .store import connect

BLACKOUT_SESSIONS = 5
URL = "https://api.nasdaq.com/api/calendar/earnings"

_SCHEMA = """CREATE TABLE IF NOT EXISTS earnings (
    market TEXT NOT NULL, date TEXT NOT NULL, symbol TEXT NOT NULL, time TEXT,
    PRIMARY KEY (market, date, symbol))"""


def _fetch_us_day(d: date) -> list[dict]:
    for attempt in range(3):
        try:
            r = requests.get(URL, params={"date": d.isoformat()}, headers=HTTP_HEADERS, timeout=HTTP_TIMEOUT)
            r.raise_for_status()
            rows = ((r.json() or {}).get("data") or {}).get("rows") or []
            return [{"symbol": x["symbol"].replace("/", "-").replace(".", "-"), "time": x.get("time")} for x in rows]
        except Exception:
            if attempt == 2:
                raise
    return []


def sync_us(start: date, end: date, refresh: bool = False) -> dict:
    """Baixa os dias do intervalo (inclusive). Dias já baixados há menos de 1 dia são pulados."""
    out, now = {"days": 0, "rows": 0}, datetime.now(timezone.utc)
    with connect() as con:
        con.execute(_SCHEMA)
        done = {r["key"]: r["fetched_at"] for r in con.execute("SELECT key, fetched_at FROM fetch_log WHERE source='earnings-us'")}
    d = start
    while d <= end:
        if d.weekday() < 5:
            key = d.isoformat()
            fresh = key in done and now - datetime.fromisoformat(done[key]) < timedelta(days=1)
            if refresh or not fresh:
                rows = _fetch_us_day(d)
                with connect() as con:
                    con.execute("DELETE FROM earnings WHERE market='US' AND date=?", (key,))
                    con.executemany("INSERT OR REPLACE INTO earnings VALUES ('US', ?, ?, ?)",
                                    [(key, r["symbol"], r["time"]) for r in rows])
                    con.execute("INSERT OR REPLACE INTO fetch_log VALUES ('earnings-us', ?, ?)",
                                (key, now.isoformat(timespec="seconds")))
                out["days"] += 1
                out["rows"] += len(rows)
        d += timedelta(days=1)
    return out


def blackout_window(market: str, cycle: date) -> tuple[date, date]:
    """Do último pregão antes do domingo até o 5º pregão depois da entrada. No último pregão só conta resultado
    divulgado depois do fechamento (o de antes da abertura já está no preço): ver `counts_in_window`."""
    entry = calendars.next_session(market, cycle)
    asof = cycle - timedelta(days=1)
    while not calendars.is_session(market, asof):
        asof -= timedelta(days=1)
    return asof, calendars.add_sessions(market, entry, BLACKOUT_SESSIONS)


def counts_in_window(d: str, time: str | None, window: tuple[str, str]) -> bool:
    if not window[0] <= d <= window[1]:
        return False
    return not (d == window[0] and time == "time-pre-market")


def us_reports(symbol: str, start: date, end: date) -> list[dict]:
    with connect() as con:
        con.execute(_SCHEMA)
        return [dict(r) for r in con.execute(
            "SELECT date, time FROM earnings WHERE market='US' AND symbol=? AND date>=? AND date<=? ORDER BY date",
            (symbol.replace(".", "-"), start.isoformat(), end.isoformat()))]
