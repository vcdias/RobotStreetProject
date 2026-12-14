"""Preços diários e eventos corporativos pela API de gráfico do Yahoo (a mesma que o yfinance usa).

OHLC vêm ajustados por desdobramento, não por proventos; `adjclose` vem ajustado por proventos.
Dividendos e desdobramentos são guardados em `events`.
"""
from __future__ import annotations

import time as time_mod
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

from .config import HTTP_HEADERS, HTTP_TIMEOUT, MARKET_TZ
from .store import connect

CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}"

# Barra do dia só é considerada fechada depois destes horários locais.
CLOSE_CUTOFF = {"BR": time(18, 30), "US": time(16, 30)}


def yahoo_symbol(symbol: str, market: str) -> str:
    if market == "BR":
        return f"{symbol}.SA"
    return symbol.replace(".", "-")


def fetch(symbol: str, market: str, start: date, end: date | None = None) -> dict:
    tz = ZoneInfo(MARKET_TZ[market])
    end = end or datetime.now(tz).date()
    p1 = int(datetime.combine(start, time(0), tz).timestamp())
    p2 = int(datetime.combine(end + timedelta(days=1), time(0), tz).timestamp())
    for attempt in range(5):
        r = requests.get(
            CHART_URL.format(sym=yahoo_symbol(symbol, market)),
            params={"period1": p1, "period2": p2, "interval": "1d", "events": "div,splits",
                    "includeAdjustedClose": "true"},
            headers=HTTP_HEADERS, timeout=HTTP_TIMEOUT,
        )
        if r.status_code != 429:
            break
        time_mod.sleep(2 ** attempt * 2)  # limite de requisições: espera 2, 4, 8, 16 s
    r.raise_for_status()
    chart = r.json()["chart"]
    if chart.get("error"):
        raise RuntimeError(f"Yahoo: {chart['error']}")
    res = chart["result"][0]
    ts = res.get("timestamp") or []
    q = res["indicators"]["quote"][0]
    adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose") or [None] * len(ts)

    now_local = datetime.now(tz)
    bars = []
    for i, t in enumerate(ts):
        d = datetime.fromtimestamp(t, timezone.utc).astimezone(tz).date()
        if any(q[k][i] is None for k in ("open", "high", "low", "close")):
            continue  # barra incompleta não entra no cache
        if d == now_local.date() and now_local.time() < CLOSE_CUTOFF[market]:
            continue  # barra do dia ainda aberta
        bars.append({
            "symbol": symbol, "date": d.isoformat(),
            "open": q["open"][i], "high": q["high"][i], "low": q["low"][i], "close": q["close"][i],
            "adjclose": adj[i], "volume": q["volume"][i],
        })

    events, warnings = [], []
    ev = res.get("events") or {}
    bar_ts = set(ts)
    for e in list((ev.get("dividends") or {}).values()) + list((ev.get("splits") or {}).values()):
        # O timestamp do evento deve ser o da abertura do pregão da data-ex; se não for, a data pode
        # ter escorregado de dia na conversão de fuso.
        if e["date"] not in bar_ts:
            warnings.append(f"evento em {datetime.fromtimestamp(e['date'], timezone.utc).isoformat()} "
                            "não coincide com nenhuma barra: conferir data-ex")
    # Dois proventos na mesma data-ex (dividendo + JCP na B3) somam; dois desdobramentos multiplicam.
    # A tabela events tem uma linha por (símbolo, data, tipo), então o segundo sobrescreveria o primeiro.
    agg: dict[tuple[str, str], float] = {}
    for e in (ev.get("dividends") or {}).values():
        d = datetime.fromtimestamp(e["date"], timezone.utc).astimezone(tz).date().isoformat()
        agg[(d, "dividend")] = agg.get((d, "dividend"), 0.0) + e["amount"]
    for e in (ev.get("splits") or {}).values():
        d = datetime.fromtimestamp(e["date"], timezone.utc).astimezone(tz).date().isoformat()
        agg[(d, "split")] = agg.get((d, "split"), 1.0) * (e["numerator"] / e["denominator"])
    for (d, kind), v in sorted(agg.items()):
        events.append({"symbol": symbol, "date": d, "kind": kind, "value": v})
    return {"meta": {"currency": res["meta"].get("currency"), "exchange": res["meta"].get("exchangeName")},
            "bars": bars, "events": events, "warnings": warnings}


def sync(symbol: str, market: str, start: date, end: date | None = None) -> dict:
    data = fetch(symbol, market, start, end)
    with connect() as con:
        con.executemany(
            """INSERT OR REPLACE INTO bars (source, symbol, date, open, high, low, close, adjclose,
                   volume, value_traded, trades)
               VALUES ('yahoo', :symbol, :date, :open, :high, :low, :close, :adjclose, :volume, NULL, NULL)""",
            data["bars"],
        )
        con.executemany(
            "INSERT OR REPLACE INTO events VALUES ('yahoo', :symbol, :date, :kind, :value)",
            data["events"],
        )
    b = data["bars"]
    return {"symbol": symbol, "market": market, "bars": len(b), "events": len(data["events"]),
            "first_date": b[0]["date"] if b else None, "last_date": b[-1]["date"] if b else None,
            "warnings": data["warnings"], **data["meta"]}


def save_events(events: list[dict]) -> None:
    with connect() as con:
        con.executemany("INSERT OR REPLACE INTO events VALUES ('yahoo', :symbol, :date, :kind, :value)", events)
