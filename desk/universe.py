"""Universo elegível (Rulebook v1.2, Seção 4): todos os ativos da B3 e das bolsas americanas
que passam no filtro de liquidez, preço, histórico e classe.

B3: COTAHIST oficial (13 meses em cache). EUA: screener público da Nasdaq como pré-filtro e
um ano de barras do Yahoo para os candidatos.
"""
from __future__ import annotations

import csv
import json
import re
import time as time_mod
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone

import requests

from . import b3_official, calendars, yahoo
from .config import HTTP_HEADERS, HTTP_TIMEOUT, LOCAL_DIR, REPO_ROOT
from .store import connect

UNIVERSE_DIR = REPO_ROOT / "universe"

# Parâmetros † do rulebook (Seção 4).
RULES = {
    "BR": {"min_price": 2.0, "min_adtv": 15_000_000, "lookback": 20, "min_history_days": 365},
    "US": {"min_price": 5.0, "min_adtv": 15_000_000, "lookback": 20, "min_history_days": 365,
           "min_mcap": 300_000_000},
}
# Pré-filtro EUA: só vai ao Yahoo quem tem volume do dia ≥ 1/5 do mínimo (folga para dia fraco).
US_PREFILTER_DOLLAR_VOLUME = 3_000_000
# ETFs que ficaram abaixo de 1/3 do mínimo na última checagem só são rechecados a cada 28 dias.
US_ETF_RECHECK_DAYS = 28


@dataclass
class Asset:
    market: str
    symbol: str
    asset_class: str
    name: str = ""
    sector: str = ""
    price: float | None = None
    adtv20: float | None = None
    sessions_traded: int = 0
    first_seen: str | None = None
    market_cap: float | None = None
    eligible: bool = False
    reasons: list[str] = field(default_factory=list)


def last_closed_session(market: str, now: datetime | None = None) -> date:
    from zoneinfo import ZoneInfo
    from .config import MARKET_TZ
    now = now or datetime.now(ZoneInfo(MARKET_TZ[market]))
    d = now.date()
    if calendars.is_session(market, d) and now.time() >= yahoo.CLOSE_CUTOFF[market]:
        return d
    d -= timedelta(days=1)
    while not calendars.is_session(market, d):
        d -= timedelta(days=1)
    return d


def _prev_sessions(market: str, asof: date, n: int) -> list[date]:
    out, d = [], asof
    while len(out) < n:
        if calendars.is_session(market, d):
            out.append(d)
        d -= timedelta(days=1)
    return sorted(out)


# --------------------------------------------------------------------------- B3

B3_VETO_CODBDI = {
    "05": "sancionada", "06": "concordatária", "07": "recuperação extrajudicial",
    "08": "recuperação judicial", "09": "RAET", "10": "direitos e recibos", "22": "bônus",
}


def b3_class(codbdi: str, especi: str) -> str | None:
    e = especi.strip().upper()
    if codbdi == "02":
        if e.startswith("UNT"):
            return "UNIT"
        if e.startswith(("ON", "PN")):
            return "ACAO"
        return None
    if codbdi in ("12", "13"):
        return "FII"          # 13 = Fiagro
    if codbdi == "14":
        return "ETF" if e.startswith("CI") else None  # FIDC (FID) e outros ficam de fora
    if codbdi in ("34", "35", "36"):
        return "BDR"          # 36 = BDR de ETF
    return None


def ensure_b3_history(asof: date, months: int = 13) -> list[str]:
    """Garante no cache os COTAHIST mensais dos últimos `months` meses e os diários do mês corrente."""
    done = []
    with connect() as con:
        have = {r["key"] for r in con.execute("SELECT key FROM fetch_log WHERE source='b3'")}
    y, m = asof.year, asof.month
    for i in range(1, months + 1):
        mm = (m - 1 - i) % 12 + 1
        yy = y + (m - 1 - i) // 12
        key = f"COTAHIST_M{mm:02d}{yy}.ZIP"
        if key not in have:
            b3_official.sync("M", date(yy, mm, 1))
            done.append(key)
    d = date(y, m, 1)
    while d <= asof:
        if calendars.is_session("BR", d):
            key = f"COTAHIST_D{d:%d%m%Y}.ZIP"
            if key not in have:
                try:
                    b3_official.sync("D", d)
                    done.append(key)
                except FileNotFoundError:
                    if d == asof:
                        raise
        d += timedelta(days=1)
    return done


def build_b3(asof: date) -> list[Asset]:
    r = RULES["BR"]
    window = _prev_sessions("BR", asof, r["lookback"])
    w0, w1 = window[0].isoformat(), window[-1].isoformat()
    hist_cut = (asof - timedelta(days=r["min_history_days"])).isoformat()
    with connect() as con:
        inst = {row["symbol"]: dict(row) for row in con.execute(
            "SELECT symbol, codbdi, especi, name FROM b3_instruments WHERE date=? AND tpmerc='010'",
            (asof.isoformat(),))}
        val = {}
        for row in con.execute(
                "SELECT symbol, date, close, value_traded FROM bars WHERE source='b3' AND date BETWEEN ? AND ?",
                (w0, w1)):
            val.setdefault(row["symbol"], {})[row["date"]] = (row["close"], row["value_traded"] or 0.0)
        first = {row["symbol"]: row["d"] for row in con.execute(
            "SELECT symbol, MIN(date) d FROM bars WHERE source='b3' GROUP BY symbol")}
    out = []
    for sym, info in inst.items():
        a = Asset("BR", sym, b3_class(info["codbdi"], info["especi"]) or "OUTRO", name=info["name"])
        if info["codbdi"] in B3_VETO_CODBDI:
            a.reasons.append(f"vetado: {B3_VETO_CODBDI[info['codbdi']]}")
        elif a.asset_class == "FII":
            a.reasons.append("vetado: FII fora do universo até graduação (decisão 2026-12-08)")
        elif a.asset_class in ("ETF", "BDR") and _CRYPTO.search(info["name"]):
            a.reasons.append("vetado: cripto")
        elif a.asset_class == "OUTRO":
            a.reasons.append(f"classe não mapeada (codbdi {info['codbdi']}, {info['especi'].strip()})")
        lot = val.get(sym, {})
        frac = val.get(sym + "F", {})
        days = [d.isoformat() for d in window]
        a.sessions_traded = sum(1 for d in days if d in lot)
        a.adtv20 = sum(lot.get(d, (0, 0))[1] + frac.get(d, (0, 0))[1] for d in days) / len(days)
        a.price = lot.get(w1, (None, 0))[0]
        a.first_seen = first.get(sym)
        if a.price is None or a.price < r["min_price"]:
            a.reasons.append(f"preço < R${r['min_price']:.2f}")
        if a.adtv20 < r["min_adtv"]:
            a.reasons.append(f"ADTV20 < R${r['min_adtv'] / 1e6:.0f} mi")
        if a.sessions_traded < len(days):
            a.reasons.append(f"negociado em {a.sessions_traded}/{len(days)} pregões")
        if not a.first_seen or a.first_seen > hist_cut:
            a.reasons.append("histórico < 1 ano")
        a.eligible = not a.reasons
        out.append(a)
    return out


# --------------------------------------------------------------------------- EUA

NASDAQ_STOCKS = "https://api.nasdaq.com/api/screener/stocks?tableonly=true&download=true"
NASDAQ_ETFS = "https://api.nasdaq.com/api/screener/etf?download=true"

# ETFs alavancados ou inversos (vetados). "Short" só conta quando não é prazo de título.
_LEV_INV = re.compile(
    r"inverse|ultrashort|ultrapro|\bultra\b(?![\s-]*short[\s-]*(term|duration|maturity|income|bond|treasury|muni))|"
    r"\bbear\b|\bbull\b|leveraged|\b-?\d+(\.\d+)?x\b|"
    r"\bshort\b(?!\s*(-|\s)?\s*(term|duration|maturity|dated|treasury|bond|tips|muni|income|corporate|high yield))",
    re.I,
)
# Cripto é vetado (Seção 4), inclusive via ETF. "Blockchain" fica de fora: esses ETFs têm ações.
_CRYPTO = re.compile(r"bitcoin|\bbtc\b|\bether(eum)?\b|\beth\b|crypto|cripto|hashdex|solana|\bxrp\b|"
                     r"\bdoge|litecoin|cardano|avalanche|polkadot|chainlink", re.I)
# Não são ações ordinárias: warrants, rights (mas não o "right to receive" dos ADRs), preferenciais,
# notas e papéis com taxa fixa no nome ("9.875% Notes"), SPACs e suas units.
# "Common Units" de MLPs são ações ordinárias de partnership e ficam.
_NON_COMMON = re.compile(r"\bwarrants?\b|\brights?\b(?!\s+to\s+receive)|preferred(?!\s+bank)|\bnotes?\b|debentures?|"
                         r"\d+(\.\d+)?\s*%|acquisition (corp|company|holdings)|\bspac\b|"
                         r"(?<!common )\bunits?\b(?=.*acquisition)", re.I)
# ETPs de volatilidade (futuros de VIX) perdem valor no rolamento como os alavancados: vetados (hotfix).
_VOL = re.compile(r"\bvix\b|volatility", re.I)


def _money(s: str | None) -> float | None:
    if not s:
        return None
    try:
        return float(s.replace("$", "").replace(",", ""))
    except ValueError:
        return None


def _get_json(url: str, tries: int = 3) -> dict:
    """API da Nasdaq: tenta de novo com espera crescente se falhar."""
    h = {**HTTP_HEADERS, "Accept": "application/json"}
    for i in range(tries):
        try:
            r = requests.get(url, headers=h, timeout=90)
            r.raise_for_status()
            return r.json()
        except (requests.Timeout, requests.ConnectionError, requests.HTTPError):
            if i == tries - 1:
                raise
            time_mod.sleep(15 * (i + 1))
    raise RuntimeError("inalcançável")


def nasdaq_snapshot() -> dict:
    stocks = _get_json(NASDAQ_STOCKS)["data"]["rows"]
    etfs_d = _get_json(NASDAQ_ETFS)["data"]
    etfs = etfs_d.get("rows") or etfs_d["data"]["rows"]
    return {"stocks": stocks, "etfs": etfs}


def _us_symbol(nasdaq_sym: str) -> str | None:
    if "^" in nasdaq_sym:  # ações preferenciais
        return None
    return nasdaq_sym.replace("/", ".")


def _etf_skip_list() -> set[str]:
    """ETFs claramente ilíquidos na última checagem recente: não precisam ir ao Yahoo toda semana."""
    cut = (datetime.now(timezone.utc) - timedelta(days=US_ETF_RECHECK_DAYS)).isoformat()
    with connect() as con:
        con.execute("CREATE TABLE IF NOT EXISTS us_liquidity (symbol TEXT PRIMARY KEY, checked_at TEXT, adtv20 REAL)")
        return {r["symbol"] for r in con.execute(
            "SELECT symbol FROM us_liquidity WHERE checked_at >= ? AND adtv20 < ?",
            (cut, RULES["US"]["min_adtv"] / 3))}


def _sync_yahoo_many(symbols: list[str], start: date, end: date, workers: int = 6,
                     lookback_days: int = 7) -> dict[str, str]:
    """Baixa em paralelo e grava em série (SQLite com um escritor).

    `lookback_days`: folga do incremental. 45 dias pega proventos que o Yahoo publica com atraso.
    """
    errors: dict[str, str] = {}
    with connect() as con:
        cached = {r["symbol"]: (r["f"], r["d"]) for r in con.execute(
            "SELECT symbol, MAX(date) d, MIN(date) f FROM bars WHERE source='yahoo' GROUP BY symbol")}
        known_splits = {(r["symbol"], r["date"]) for r in con.execute(
            "SELECT symbol, date FROM events WHERE source='yahoo' AND kind='split'")}
    last = {s: d for s, (f, d) in cached.items() if f <= start.isoformat()}

    def job(sym):
        # Incremental: se o histórico já cobre o início, baixa só a partir da última barra (com folga).
        s = max(start, date.fromisoformat(last[sym]) - timedelta(days=lookback_days)) if sym in last else start
        try:
            res = yahoo.fetch(sym, "US", s, end)
            if s > start and any(e["kind"] == "split" and (sym, e["date"]) not in known_splits for e in res["events"]):
                # Desdobramento novo: o Yahoo reajusta o passado, então rebaixa desde a primeira barra do cache
                # (não só desde `start`), para nenhuma barra antiga ficar na escala velha.
                first = min(start, date.fromisoformat(cached[sym][0]))
                res = yahoo.fetch(sym, "US", first, end)
            return sym, res
        except Exception as e:  # ativo sem dados, ticker trocado etc.
            return sym, e

    with ThreadPoolExecutor(workers) as ex:
        for sym, res in ex.map(job, symbols):
            if isinstance(res, Exception):
                errors[sym] = str(res)[:120]
                continue
            with connect() as con:
                con.executemany(
                    """INSERT OR REPLACE INTO bars (source, symbol, date, open, high, low, close, adjclose,
                           volume, value_traded, trades)
                       VALUES ('yahoo', :symbol, :date, :open, :high, :low, :close, :adjclose, :volume, NULL, NULL)""",
                    res["bars"])
                con.executemany("INSERT OR REPLACE INTO events VALUES ('yahoo', :symbol, :date, :kind, :value)",
                                res["events"])
    return errors


def build_us(asof: date, snapshot: dict | None = None) -> tuple[list[Asset], dict]:
    r = RULES["US"]
    snap = snapshot or nasdaq_snapshot()
    assets: dict[str, Asset] = {}
    for row in snap["stocks"]:
        sym = _us_symbol(row["symbol"])
        if not sym:
            continue
        name = row.get("name", "")
        a = Asset("US", sym, "ADR" if "depositary" in name.lower() else "ACAO", name=name,
                  sector=row.get("sector", ""), price=_money(row.get("lastsale")),
                  market_cap=_money(row.get("marketCap")))
        assets[sym] = a
        if _NON_COMMON.search(a.name):
            a.reasons.append("vetado: warrant, unit, right, preferencial, nota ou SPAC")
        if _CRYPTO.search(a.name) and re.search(r"\btrust\b|\betf\b|\bfund\b", a.name, re.I):
            a.reasons.append("vetado: cripto")  # trusts de cripto listados como ação; mineradoras seguem liberadas
        if a.price is None or a.price < r["min_price"]:
            a.reasons.append(f"preço < US${r['min_price']:.0f}")
        if a.market_cap is None or a.market_cap < r["min_mcap"]:
            a.reasons.append("market cap < US$300 mi")
        vol = _money(row.get("volume")) or 0
        if a.price and a.price * vol < US_PREFILTER_DOLLAR_VOLUME and not a.reasons:
            a.reasons.append("pré-filtro: volume do dia muito baixo")
    for row in snap["etfs"]:
        sym = _us_symbol(row["symbol"])
        if not sym or sym in assets:
            continue
        a = Asset("US", sym, "ETF", name=row.get("companyName", ""), sector="ETF",
                  price=_money(row.get("lastSalePrice")))
        assets[sym] = a
        if _LEV_INV.search(a.name):
            a.reasons.append("vetado: ETF alavancado ou inverso")
        elif _VOL.search(a.name) and "low volatility" not in a.name.lower() and "min vol" not in a.name.lower():
            a.reasons.append("vetado: ETF de volatilidade (futuros de VIX)")
        if _CRYPTO.search(a.name):
            a.reasons.append("vetado: cripto")
        if a.price is None or a.price < r["min_price"]:
            a.reasons.append(f"preço < US${r['min_price']:.0f}")

    skip = _etf_skip_list()
    to_fetch = [s for s, a in assets.items() if not a.reasons and s not in skip]
    for s in skip:
        if s in assets and not assets[s].reasons:
            assets[s].reasons.append("ETF ilíquido na última checagem (recheca em até 28 dias)")

    start = asof - timedelta(days=r["min_history_days"] + 40)
    errors = _sync_yahoo_many(to_fetch, start, asof)

    window = [d.isoformat() for d in _prev_sessions("US", asof, r["lookback"])]
    hist_cut = (asof - timedelta(days=r["min_history_days"])).isoformat()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    liq_rows = []
    with connect() as con:
        for sym in to_fetch:
            a = assets[sym]
            if sym in errors:
                a.reasons.append(f"sem dados no Yahoo: {errors[sym]}")
                continue
            bars = {row["date"]: row for row in con.execute(
                "SELECT date, close, volume FROM bars WHERE source='yahoo' AND symbol=? AND date BETWEEN ? AND ?",
                (sym, window[0], window[-1]))}
            first = con.execute("SELECT MIN(date) d FROM bars WHERE source='yahoo' AND symbol=?", (sym,)).fetchone()["d"]
            a.first_seen = first
            a.sessions_traded = sum(1 for d in window if d in bars and (bars[d]["volume"] or 0) > 0)
            a.adtv20 = sum((bars[d]["close"] * (bars[d]["volume"] or 0)) if d in bars else 0 for d in window) / len(window)
            if window[-1] in bars:
                a.price = bars[window[-1]]["close"]
            if a.price is None or a.price < r["min_price"]:
                a.reasons.append(f"preço < US${r['min_price']:.0f}")
            if a.adtv20 < r["min_adtv"]:
                a.reasons.append("ADTV20 < US$15 mi")
            if a.sessions_traded < len(window):
                a.reasons.append(f"negociado em {a.sessions_traded}/{len(window)} pregões")
            if not first or first > hist_cut:
                a.reasons.append("histórico < 1 ano")
            if a.asset_class == "ETF":
                liq_rows.append((sym, now, a.adtv20))
        con.execute("CREATE TABLE IF NOT EXISTS us_liquidity (symbol TEXT PRIMARY KEY, checked_at TEXT, adtv20 REAL)")
        con.executemany("INSERT OR REPLACE INTO us_liquidity VALUES (?, ?, ?)", liq_rows)
    for a in assets.values():
        a.eligible = not a.reasons
    return list(assets.values()), {"yahoo_fetched": len(to_fetch), "yahoo_errors": len(errors),
                                   "etf_skipped_illiquid": len(skip)}


# --------------------------------------------------------------------------- saída

def summarize(assets: list[Asset]) -> dict:
    elig = [a for a in assets if a.eligible]
    by_class: dict[str, int] = {}
    for a in elig:
        by_class[a.asset_class] = by_class.get(a.asset_class, 0) + 1
    reasons: dict[str, int] = {}
    for a in assets:
        for rsn in a.reasons:
            key = re.sub(r"\d+/\d+", "n/20", rsn.split(":")[0] if rsn.startswith("sem dados") else rsn)
            reasons[key] = reasons.get(key, 0) + 1
    return {"total": len(assets), "eligible": len(elig), "eligible_by_class": by_class,
            "rejections": dict(sorted(reasons.items(), key=lambda kv: -kv[1]))}


def write(market: str, asof: date, assets: list[Asset], extra: dict | None = None) -> dict:
    UNIVERSE_DIR.mkdir(exist_ok=True)
    elig = sorted((a for a in assets if a.eligible), key=lambda a: -(a.adtv20 or 0))
    path = UNIVERSE_DIR / f"{market}_{asof.isoformat()}.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "class", "name", "sector", "price", "adtv20", "market_cap", "first_seen"])
        for a in elig:
            w.writerow([a.symbol, a.asset_class, a.name, a.sector, round(a.price, 4) if a.price else "",
                        round(a.adtv20 or 0), round(a.market_cap) if a.market_cap else "", a.first_seen])
    full = LOCAL_DIR / "universe" / f"{market}_{asof.isoformat()}_full.json"
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(json.dumps([asdict(a) for a in assets], ensure_ascii=False), encoding="utf-8")
    return {"market": market, "asof": asof.isoformat(), "eligible_csv": str(path), "full_json": str(full),
            **summarize(assets), **(extra or {})}


def fill_br_sectors(assets: list[Asset]) -> dict:
    """Setor oficial da B3 (e o da empresa americana nos BDRs) para os elegíveis. Devolve o que ficou faltando."""
    from . import issuers, sectors_br
    elig = [a for a in assets if a.eligible]
    sectors_br.ensure({a.symbol[:4] for a in elig if a.asset_class in ("ACAO", "UNIT")})
    for a in elig:
        a.sector = issuers.sector("BR", a.symbol, a.asset_class) or ""
    return {"sem_setor": sorted(a.symbol for a in elig if not a.sector),
            "bdr_sem_emissor": issuers.bdr_unmapped([(a.symbol, a.asset_class) for a in elig])}


def run(market: str, asof: date | None = None) -> dict:
    asof = asof or last_closed_session(market)
    if market == "BR":
        try:
            fetched = ensure_b3_history(asof)
        except FileNotFoundError:  # arquivo do dia ainda não publicado pela B3: usa o pregão anterior
            asof = _prev_sessions("BR", asof - timedelta(days=1), 1)[0]
            fetched = ensure_b3_history(asof)
        assets = build_b3(asof)
        return write("BR", asof, assets, {"b3_files_downloaded": len(fetched), **fill_br_sectors(assets)})
    assets, extra = build_us(asof)
    return write("US", asof, assets, extra)
