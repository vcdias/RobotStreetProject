"""Checagens de integridade dos dados antes do Trade #1 (Rulebook v1.2, Seção 13)."""
from __future__ import annotations

from datetime import date, timedelta

import requests

from . import b3_official, calendars, cdi, yahoo
from .config import HTTP_HEADERS, HTTP_TIMEOUT
from .store import connect

BR_SAMPLE = ["PETR4", "VALE3", "ITUB4", "BBAS3", "WEGE3", "BOVA11", "PETR4F"]
TOLERANCE = 0.005  # 0,5%


def _prev(market: str, d: date) -> date:
    d -= timedelta(days=1)
    while not calendars.is_session(market, d):
        d -= timedelta(days=1)
    return d


def b3_vs_yahoo(day: date) -> dict:
    """Fechamento oficial da B3 (COTAHIST) contra o Yahoo e a Brapi no mesmo pregão."""
    b3_official.sync("D", day)
    out = []
    for sym in BR_SAMPLE:
        with connect() as con:
            row = con.execute("SELECT close FROM bars WHERE source='b3' AND symbol=? AND date=?",
                              (sym, day.isoformat())).fetchone()
        b3_close = row["close"] if row else None
        ysym = sym[:-1] if sym.endswith("F") and sym[:-1][-1].isdigit() else sym  # PETR4F → PETR4 no Yahoo
        y = yahoo.fetch(ysym, "BR", day - timedelta(days=7), day)
        y_close = next((b["close"] for b in y["bars"] if b["date"] == day.isoformat()), None)
        diff = abs(y_close / b3_close - 1) if (b3_close and y_close) else None
        out.append({"symbol": sym, "b3_close": b3_close, "yahoo_close": y_close and round(y_close, 4),
                    "diff_pct": diff and round(diff * 100, 3),
                    "ok": diff is not None and diff <= TOLERANCE})
    brapi = None
    try:
        r = requests.get("https://brapi.dev/api/quote/PETR4", headers=HTTP_HEADERS, timeout=HTTP_TIMEOUT)
        res = r.json()["results"][0]
        brapi = {"symbol": "PETR4", "brapi_price": res.get("regularMarketPrice"),
                 "brapi_time": res.get("regularMarketTime")}
    except Exception as e:  # Brapi é só conferência extra; sem token, pode falhar
        brapi = {"error": str(e)}
    return {"session": day.isoformat(), "checks": out, "brapi_spot": brapi,
            "ok": all(c["ok"] for c in out if not c["symbol"].endswith("F")) and all(
                c["b3_close"] is not None for c in out)}


def calendar_vs_data(market: str, proxy: str, years: int = 4) -> dict:
    """Dias de pregão pelas regras do calendário contra os dias com volume > 0 no Yahoo."""
    end = _prev(market, date.today())
    start = date(end.year - years, 1, 1)
    yahoo.sync(proxy, market, start, end)
    with connect() as con:
        rows = con.execute("SELECT date FROM bars WHERE source='yahoo' AND symbol=? AND date BETWEEN ? AND ? "
                           "AND volume > 0", (proxy, start.isoformat(), end.isoformat())).fetchall()
    data_days = {r["date"] for r in rows}
    rule_days = {d.isoformat() for d in calendars.sessions(market, start, end)}
    missing = sorted(rule_days - data_days)
    # Buracos no Yahoo são conferidos no arquivo oficial da B3: se houve negócio, o calendário está certo.
    confirmed_by_b3 = []
    if market == "BR":
        for d in missing:
            try:
                b3_official.sync("D", date.fromisoformat(d))
                with connect() as con:
                    hit = con.execute("SELECT 1 FROM bars WHERE source='b3' AND symbol=? AND date=?",
                                      (proxy, d)).fetchone()
                if hit:
                    confirmed_by_b3.append(d)
            except FileNotFoundError:
                pass
    unexplained = [d for d in missing if d not in confirmed_by_b3]
    extra = sorted(data_days - rule_days)
    return {"market": market, "proxy": proxy, "from": start.isoformat(), "to": end.isoformat(),
            "rule_sessions": len(rule_days), "data_sessions": len(data_days),
            "yahoo_gaps_confirmed_by_b3": confirmed_by_b3,
            "in_rules_not_in_data": unexplained, "in_data_not_in_rules": extra,
            "ok": not unexplained and not extra}


def cdi_check(days: int = 60) -> dict:
    end = date.today()
    start = end - timedelta(days=days)
    s = cdi.sync(start, end)
    br = {d.isoformat() for d in calendars.sessions("BR", start, _prev("BR", end))}
    with connect() as con:
        have = {r["date"] for r in con.execute("SELECT date FROM cdi WHERE date BETWEEN ? AND ?",
                                               (start.isoformat(), end.isoformat()))}
    return {**s, "ok": not (br - have), "b3_sessions_without_cdi": sorted(br - have),
            "cdi_days_not_b3_sessions": sorted(have - br),
            "annualized_pct": round(((1 + s["last_rate_pct_day"] / 100) ** 252 - 1) * 100, 2)
            if s["last_rate_pct_day"] else None}


def run_all() -> dict:
    day = _prev("BR", date.today() + timedelta(days=1))
    try:
        b3 = b3_vs_yahoo(day)
    except FileNotFoundError:  # arquivo do dia ainda não publicado pela B3
        b3 = b3_vs_yahoo(_prev("BR", day))
    return {
        "b3_vs_yahoo": b3,
        "calendar_BR": calendar_vs_data("BR", "BOVA11"),
        "calendar_US": calendar_vs_data("US", "SPY"),
        "cdi": cdi_check(),
    }
