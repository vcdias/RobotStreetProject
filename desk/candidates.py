"""Candidatos do domingo: os mesmos sinais do base_rates (SETUPS.md v1), rodados no universo da semana
com dados até o último fechamento antes do ciclo. Nada aqui é decisão: é o ponto de partida dos tickets.
"""
from __future__ import annotations

import csv
import math
from collections import defaultdict
from datetime import date, timedelta

import numpy as np

from . import admission, calendars, earnings, issuers
from .base_rates import (DEFAULT_M, INDEX_PROXY, K_GRID, M_GRID, TIER_CUT, Series, _apply_splits, _detect_splits,
                         _yahoo_splits, index_crash_dates, indicators, regime_map, setup_signals, sma, atr)
from .store import connect
from .universe import UNIVERSE_DIR

HISTORY_DAYS = 460          # cobre MM200 + ATR14 com folga
TRADER_SETUP = {"WB": "W", "CM": "C"}
NO_BASE_RATE_CLASSES = {"FII"}   # sem série ajustada por rendimentos ainda: base rate não se aplica


def universe_rows(market: str, cycle: date, allow_future: bool = False) -> tuple[list[dict], str, bool]:
    """Universo mais recente com data < domingo do ciclo. `allow_future` só para ensaio (marca lookahead)."""
    dated = sorted((f.stem.split("_")[1], f) for f in UNIVERSE_DIR.glob(f"{market}_*.csv"))
    past = [x for x in dated if x[0] < cycle.isoformat()]
    lookahead = False
    if past:
        asof, f = past[-1]
    elif allow_future and dated:
        asof, f = dated[0]
        lookahead = True
    else:
        raise LookupError(f"nenhum universo {market} anterior a {cycle}: rode `desk.py universe --market {market}`")
    with open(f, encoding="utf-8") as fh:
        return list(csv.DictReader(fh)), asof, lookahead


def load_series(market: str, symbols: list[str], asof: date) -> dict[str, Series]:
    """Barras até `asof` (inclusive). B3: COTAHIST bruto + fracionário, ajustado por desdobramentos."""
    start = (asof - timedelta(days=HISTORY_DAYS)).isoformat()
    src = "b3" if market == "BR" else "yahoo"
    out = {}
    ysplits = _yahoo_splits(symbols) if market == "BR" else {}
    crash_dates = index_crash_dates("BR") if market == "BR" else set()
    with connect() as con:
        for sym in symbols:
            if market == "BR":
                rows = con.execute("SELECT date, open, high, low, close, value_traded v FROM bars WHERE source='b3' "
                                   "AND symbol=? AND date>=? AND date<=? ORDER BY date", (sym, start, asof.isoformat())).fetchall()
                frac = {r["date"]: r["value_traded"] or 0.0 for r in con.execute(
                    "SELECT date, value_traded FROM bars WHERE source='b3' AND symbol=? AND date>=? AND date<=?",
                    (sym + "F", start, asof.isoformat()))}
                value = [(r["v"] or 0.0) + frac.get(r["date"], 0.0) for r in rows]
            else:
                rows = con.execute("SELECT date, open, high, low, close, volume v FROM bars WHERE source='yahoo' "
                                   "AND symbol=? AND date>=? AND date<=? ORDER BY date", (sym, start, asof.isoformat())).fetchall()
                value = [(r["v"] or 0.0) * r["close"] for r in rows]
            if len(rows) < 210:
                continue
            s = Series(sym, [r["date"] for r in rows],
                       np.array([r["open"] for r in rows], float), np.array([r["high"] for r in rows], float),
                       np.array([r["low"] for r in rows], float), np.array([r["close"] for r in rows], float),
                       np.array(value, float), {})
            if market == "BR":
                ys = ysplits.get(sym, [])
                near = {date.fromisoformat(d) for d, _ in ys}
                det = [(d, r) for d, r in _detect_splits(s.dates, s.o, s.c, ignore_dates=crash_dates)
                       if all(abs((date.fromisoformat(d) - x).days) > 5 for x in near)]
                _apply_splits(s, sorted(ys + det))
            out[sym] = s
    return out


def _micro(s: Series, ind: dict, i: int) -> dict:
    """Bloco padronizado de microestrutura congelado no pacote (simetria Wharlie × Carren, 2026-12-08)."""
    c = float(s.c[i])

    def dist(ma_arr):
        v = ma_arr[i]
        return None if (v is None or math.isnan(v) or v <= 0) else round((c / float(v) - 1) * 100, 2)

    def win_hl(n: int):
        lo_i = max(0, i - n + 1)
        hs, ls = s.h[lo_i:i + 1], s.l[lo_i:i + 1]
        hi_k, lo_k = int(np.argmax(hs)), int(np.argmin(ls))
        return (round(float(hs[hi_k]), 4), s.dates[lo_i + hi_k],
                round(float(ls[lo_k]), 4), s.dates[lo_i + lo_k])

    hi20, hi20_d, lo20, lo20_d = win_hl(20)
    hi60, hi60_d, lo60, lo60_d = win_hl(60)
    c60 = s.c[max(0, i - 60):i + 1]
    rets = np.diff(c60) / c60[:-1] if len(c60) > 1 else np.array([], float)
    std60 = round(float(np.std(rets, ddof=1) * 100), 2) if len(rets) > 1 else None
    ret5 = round((c / float(s.c[i - 5]) - 1) * 100, 2) if i >= 5 and s.c[i - 5] > 0 else None
    ret20 = round((c / float(s.c[i - 20]) - 1) * 100, 2) if i >= 20 and s.c[i - 20] > 0 else None
    last15 = [round(float(x), 2) for x in s.c[max(0, i - 14):i + 1]]
    return {
        "dist_mm20_pct": dist(ind["m20"]), "dist_mm50_pct": dist(ind["m50"]), "dist_mm200_pct": dist(ind["m200"]),
        "hi20": hi20, "hi20_date": hi20_d, "lo20": lo20, "lo20_date": lo20_d,
        "hi60": hi60, "hi60_date": hi60_d, "lo60": lo60, "lo60_date": lo60_d,
        "std60_pct": std60, "ret5_pct": ret5, "ret20_pct": ret20, "last15_closes": last15,
    }


def _macro_series(con, source: str, symbol: str, asof: date, br_splits: bool = False) -> dict | None:
    start = (asof - timedelta(days=HISTORY_DAYS)).isoformat()
    rows = con.execute("SELECT date, open, high, low, close FROM bars WHERE source=? AND symbol=? "
                       "AND date>=? AND date<=? ORDER BY date", (source, symbol, start, asof.isoformat())).fetchall()
    if len(rows) < 20:
        return None
    s = Series(symbol, [r["date"] for r in rows],
               np.array([r["open"] for r in rows], float), np.array([r["high"] for r in rows], float),
               np.array([r["low"] for r in rows], float), np.array([r["close"] for r in rows], float),
               np.zeros(len(rows)), {})
    if br_splits:
        _apply_splits(s, _detect_splits(s.dates, s.o, s.c))
    i = len(s.c) - 1
    c = float(s.c[i])
    m200 = sma(s.c, 200)[i]
    a14 = atr(s.h, s.l, s.c, 14)[i]
    c60 = s.c[max(0, i - 60):i + 1]
    rets = np.diff(c60) / c60[:-1] if len(c60) > 1 else np.array([], float)
    std60 = round(float(np.std(rets, ddof=1) * 100), 2) if len(rets) > 1 else None
    vol60_ann = round(float(np.std(rets, ddof=1) * math.sqrt(252) * 100), 2) if len(rets) > 1 else None
    return {
        "symbol": symbol, "source": source, "date": s.dates[i], "close": round(c, 4),
        "mm200": None if math.isnan(m200) else round(float(m200), 4),
        "dist_mm200_pct": None if (math.isnan(m200) or m200 <= 0) else round((c / float(m200) - 1) * 100, 2),
        "std60_pct": std60, "vol60_ann_pct": vol60_ann,
        "atr14": None if math.isnan(a14) else round(float(a14), 4),
        "ret5_pct": round((c / float(s.c[i - 5]) - 1) * 100, 2) if i >= 5 and s.c[i - 5] > 0 else None,
        "ret20_pct": round((c / float(s.c[i - 20]) - 1) * 100, 2) if i >= 20 and s.c[i - 20] > 0 else None,
    }


def _sync_macro_yahoo(market: str, asof: date) -> None:
    """Atualiza no cache as séries macro do Yahoo (^VIX nos EUA, USDBRL=X no BR). Melhor esforço: falha de rede não
    derruba o scan nem os testes offline."""
    from . import yahoo
    start = asof - timedelta(days=HISTORY_DAYS)
    syms = [("USDBRL=X", "US")] if market == "BR" else [("^VIX", "US")]
    for sym, mkt in syms:
        try:
            yahoo.sync(sym, mkt, start, asof)
        except Exception:
            pass


def macro_snapshot(market: str, asof: date, sync_macro: bool = False) -> dict:
    """Bloco congelado 'Macro e Mercado' para o pacote do domingo (Item 2, 2026-12-08)."""
    if sync_macro:
        _sync_macro_yahoo(market, asof)
    out = {}
    with connect() as con:
        if market == "BR":
            bova = _macro_series(con, "b3", "BOVA11", asof, br_splits=True)
            if bova:
                out["BOVA11"] = bova
            for src, sym in (("yahoo", "USDBRL=X"), ("yahoo", "BRL=X")):
                fx = _macro_series(con, src, sym, asof)
                if fx:
                    out["USDBRL"] = fx
                    break
            row = con.execute("SELECT date, rate_pct_day FROM cdi WHERE date<=? ORDER BY date DESC LIMIT 1",
                              (asof.isoformat(),)).fetchone()
            if row and row["rate_pct_day"] is not None:
                ann = round(((1 + float(row["rate_pct_day"]) / 100) ** 252 - 1) * 100, 2)
                out["CDI"] = {"date": row["date"], "rate_pct_day": float(row["rate_pct_day"]), "annualized_pct": ann}
        else:
            spy = _macro_series(con, "yahoo", "SPY", asof)
            if spy:
                out["SPY"] = spy
            vix = _macro_series(con, "yahoo", "^VIX", asof)
            if vix:
                out["^VIX"] = vix
    return out


def base_rate_table(market: str, setup: str, regime: str) -> list[dict]:
    """Todas as células (tier × m × k) do setup no regime atual, mais a agregada usada para L̄."""
    rows = admission._load(market)
    keep = []
    for r in rows:
        if r["setup"] == setup and r["regime"] in (regime, "all"):
            keep.append({k: r[k] for k in ("regime", "tier", "m", "k", "n", "p", "ci90_lo", "ci90_hi", "loss_avg_r")})
    return keep


def default_cell(market: str, setup: str, regime: str, tier: str) -> dict | None:
    rows = admission._load(market)
    m = DEFAULT_M[setup]
    return admission._cell(rows, setup, regime, tier, m, 2.0)


def scan(market: str, cycle: date, allow_future_universe: bool = False, sync_earnings: bool = True) -> dict:
    """Sinais W e C no fechamento do último pregão antes do domingo `cycle`."""
    asof = calendars.next_session(market, cycle - timedelta(days=7))
    while calendars.next_session(market, asof) < cycle:
        asof = calendars.next_session(market, asof)
    rows, uni_asof, lookahead = universe_rows(market, cycle, allow_future_universe)
    reg = regime_map(market)
    regime_on = reg.get(asof.isoformat())
    if regime_on is None:
        raise LookupError(f"regime de {market} indisponível em {asof} (falta barra de {INDEX_PROXY[market]})")
    regime = "acima_MM200" if regime_on else "abaixo_MM200"
    series = load_series(market, [r["symbol"] for r in rows], asof)
    bw = earnings.blackout_window(market, cycle)
    synced = False
    if market == "US" and sync_earnings:
        earnings.sync_us(*bw)
        synced = True
    earn = _earnings_in(bw) if market == "US" else {}
    cands, stale, uni = [], [], {}
    for r in rows:
        s = series.get(r["symbol"])
        if s is None:
            continue
        if s.dates[-1] != asof.isoformat():
            stale.append(r["symbol"])
            continue
        i = len(s.c) - 1
        ind = indicators(s)
        A = ind["a14"][i]
        if not A or math.isnan(A) or A <= 0:
            continue
        adtv = float(r["adtv20"] or 0)
        tier = "alto" if adtv >= TIER_CUT[market] else "baixo"
        c = float(s.c[i])
        sec = issuers.sector(market, r["symbol"], r["class"], r["sector"])
        iss = issuers.issuer(market, r["symbol"], r["class"])
        # Microestrutura só entra nos candidatos (mantém packet.json enxuto; universo inteiro tem ~2.950 nomes)
        uni[r["symbol"]] = {"cls": r["class"], "sector": sec, "issuer": iss, "name": r["name"], "close": round(c, 4),
                            "atr14": round(float(A), 4), "adtv20": round(adtv), "tier": tier}
        sig = setup_signals(s, ind, i)
        if not sig:
            continue
        micro = _micro(s, ind, i)
        for setup, (lo, hi) in sig.items():
            m = DEFAULT_M[setup]
            A = float(A)
            stop, target = c - m * A, c + 2.0 * m * A
            cell = default_cell(market, setup, regime, tier)
            cand = {"market": market, "symbol": r["symbol"], "cls": r["class"], "name": r["name"], "sector": sec,
                    "issuer": iss,
                    "setup": setup, "close": round(c, 4), "atr14": round(float(A), 4), "adtv20": round(adtv),
                    "tier": tier, "regime": regime, "band": [round(float(lo), 4), round(float(hi), 4)],
                    "default_stop": round(stop, 4), "default_target": round(target, 4), "default_m": m, "default_rr": 2.0,
                    "micro": micro,
                    "base_rate_default": ({"p": float(cell["p"]), "n": int(cell["n"]),
                                           "ci90": [float(cell["ci90_lo"]), float(cell["ci90_hi"])]} if cell else None),
                    "base_rate_applies": r["class"] not in NO_BASE_RATE_CLASSES}
            if market == "US":
                cand["earnings"] = earn.get(r["symbol"])
                cand["earnings_blackout"] = r["symbol"] in earn
            else:
                cand["earnings"], cand["earnings_blackout"] = None, None   # B3: não verificado
            cands.append(cand)
    cands.sort(key=lambda x: (x["setup"], -x["adtv20"]))
    if not uni:
        raise LookupError(f"universo {market} vazio em {asof}: {len(stale)} ativos sem barra do dia")
    return {"market": market, "cycle": cycle.isoformat(), "asof": asof.isoformat(), "universe_asof": uni_asof,
            "universe_lookahead": lookahead, "universe_size": len(rows), "regime": regime,
            "regime_label": f"{INDEX_PROXY[market]} {'acima' if regime_on else 'abaixo'} da MM200",
            "macro": macro_snapshot(market, asof, sync_macro=sync_earnings),
            "blackout_window": [bw[0].isoformat(), bw[1].isoformat()], "stale_symbols": len(stale), "stale_list": stale[:50],
            "earnings_synced": synced if market == "US" else None,
            "candidates": cands, "universe": uni,
            "earnings_us": earn,
            "base_rates": {st: base_rate_table(market, st, regime) for st in ("W", "C")}}


def _earnings_in(bw: tuple[date, date]) -> dict[str, str]:
    """Primeiro resultado de cada ativo que conta para o blackout (no último pregão, só o de depois do fechamento)."""
    win = (bw[0].isoformat(), bw[1].isoformat())
    with connect() as con:
        con.execute(earnings._SCHEMA)
        rows = con.execute("SELECT symbol, date, time FROM earnings WHERE market='US' AND date>=? AND date<=? ORDER BY date",
                           win).fetchall()
    out = {}
    for r in rows:
        if r["symbol"] not in out and earnings.counts_in_window(r["date"], r["time"], win):
            out[r["symbol"]] = r["date"]
    return out
