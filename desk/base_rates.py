"""Taxas históricas dos setups (base_rates), conforme base_rates/SETUPS.md v1.

Para cada sinal semanal elegível na época, simula o trade com a mesma mecânica do Rulebook
(níveis fixos a partir do fechamento do sinal, entrada na abertura seguinte, stop vence empate,
time stop de 15 pregões) e mede com que frequência o alvo veio antes do stop.
"""
from __future__ import annotations

import csv
import json
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from . import calendars, universe, yahoo
from .config import LOCAL_DIR, REPO_ROOT
from .store import connect

OUT_DIR = REPO_ROOT / "base_rates"

M_GRID = (1.5, 2.0, 3.0)
K_GRID = (1.0, 1.5, 2.0, 3.0)
DEFAULT_M = {"W": 2.0, "C": 2.0}
TIME_STOP = 25  # decisão do Vitor, 2026-12-02 (antes: 15)
INDEX_PROXY = {"BR": "BOVA11", "US": "SPY"}
TIER_CUT = {"BR": 50e6, "US": 100e6}          # abaixo = tier "baixo", acima = tier "alto"
TIER_LABEL = {"BR": ("R$15–50 mi", "≥ R$50 mi"), "US": ("US$15–100 mi", "≥ US$100 mi")}
SETUP_NAME = {"W": "Wharlie — rompimento", "C": "Carren — recuo em tendência"}
START = {"BR": date(2021, 1, 1), "US": date(2021, 1, 1)}   # sinais a partir daqui (1 ano de histórico antes)


def cost_per_side(market: str, adtv: float) -> float:
    if market == "BR":
        return 0.0015 if adtv >= 50e6 else 0.0035
    return 0.0005 if adtv >= 100e6 else 0.0015


# ----------------------------------------------------------------------------- indicadores

def sma(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        c = np.cumsum(np.insert(x, 0, 0.0))
        out[n - 1:] = (c[n:] - c[:-n]) / n
    return out


def prev_max(x: np.ndarray, n: int) -> np.ndarray:
    """Máximo dos n valores ANTERIORES a cada índice (exclui o próprio dia)."""
    out = np.full(len(x), np.nan)
    if len(x) > n:
        out[n:] = sliding_window_view(x, n).max(axis=1)[:-1]
    return out


def prev_mean(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    if len(x) > n:
        out[n:] = sliding_window_view(x, n).mean(axis=1)[:-1]
    return out


def atr(h, l, c, n=14) -> np.ndarray:
    pc = np.roll(c, 1)
    pc[0] = c[0]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    return sma(tr, n)


# ----------------------------------------------------------------------------- dados

@dataclass
class Series:
    symbol: str
    dates: list[str]
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    value: np.ndarray          # volume financeiro em moeda local
    meta: dict


_SPLIT_RATIOS = (2, 3, 4, 5, 6, 8, 10, 20, 25, 50, 100)
CRASH_THRESHOLD = 0.08     # |retorno do índice| >= 8%: queda sistêmica não é desdobramento (hotfix 2026-12-08)


def _detect_splits(dates, o, c, ignore_dates: set[str] | None = None) -> list[tuple[str, float]]:
    """Desdobramento/grupamento por salto de abertura ≥ 40% próximo de uma fração simples.
    Datas em `ignore_dates` (ex.: crash sistêmico do índice ≥ 8%) são ignoradas."""
    out = []
    for i in range(1, len(o)):
        if ignore_dates and dates[i] in ignore_dates:
            continue
        if c[i - 1] <= 0:
            continue
        x = o[i] / c[i - 1]
        if 0.6 <= x <= 1.6:
            continue
        for r in _SPLIT_RATIOS:
            for target, ratio in ((1 / r, r), (r, 1 / r)):
                if abs(x - target) / target < 0.05:
                    out.append((dates[i], ratio))
                    break
            else:
                continue
            break
    return out


def index_crash_dates(market: str = "BR", threshold: float = CRASH_THRESHOLD) -> set[str]:
    """Datas em que o índice de referência (BOVA11 / SPY) variou ≥ `threshold` (ex.: crash de 26/10/2026).
    Ignora saltos do próprio índice com razão de desdobramento (fora de [0,6; 1,6])."""
    proxy = INDEX_PROXY[market]
    src = "b3" if market == "BR" else "yahoo"
    with connect() as con:
        rows = con.execute("SELECT date, open, close FROM bars WHERE source=? AND symbol=? ORDER BY date",
                           (src, proxy)).fetchall()
    crash = set()
    for i in range(1, len(rows)):
        pc, op, cl = rows[i - 1]["close"], rows[i]["open"], rows[i]["close"]
        if not pc or pc <= 0 or not op or not cl:
            continue
        xo = op / pc
        if not (0.6 <= xo <= 1.6):
            continue
        if abs(xo - 1.0) >= threshold or abs(cl / pc - 1.0) >= threshold:
            crash.add(rows[i]["date"])
    return crash


def _apply_splits(s: Series, splits: list[tuple[str, float]]) -> None:
    """Divide os preços anteriores a cada evento pela razão (novas ações por antiga)."""
    for d, ratio in splits:
        if ratio <= 0 or abs(ratio - 1) < 1e-9:
            continue
        k = next((i for i, x in enumerate(s.dates) if x >= d), None)
        if k is None or k == 0:
            continue
        for arr in (s.o, s.h, s.l, s.c):
            arr[:k] /= ratio


def _yahoo_splits(symbols: list[str]) -> dict[str, list[tuple[str, float]]]:
    with connect() as con:
        rows = con.execute("SELECT symbol, date, value FROM events WHERE source='yahoo' AND kind='split'").fetchall()
    out: dict[str, list] = defaultdict(list)
    wanted = set(symbols)
    for r in rows:
        if r["symbol"] in wanted:
            out[r["symbol"]].append((r["date"], r["value"]))
    return out


def ensure_b3_split_events(symbols: list[str]) -> int:
    """Baixa do Yahoo os eventos (desdobramento/bonificação) dos ativos B3 que ainda existem."""
    with connect() as con:
        done = {r["key"] for r in con.execute("SELECT key FROM fetch_log WHERE source='yahoo-events-br'")}
    todo = [s for s in symbols if s not in done]
    for s in todo:
        try:
            yahoo.sync(s, "BR", date(2019, 11, 1))
        except Exception:
            pass
        with connect() as con:
            con.execute("INSERT OR REPLACE INTO fetch_log VALUES ('yahoo-events-br', ?, datetime('now'))", (s,))
    return len(todo)


def load_b3() -> tuple[list[Series], str]:
    with connect() as con:
        con.execute("CREATE INDEX IF NOT EXISTS inst_by_symbol ON b3_instruments (symbol, date)")
        last = con.execute("SELECT MAX(date) d FROM bars WHERE source='b3'").fetchone()["d"]
        frac: dict[str, dict[str, float]] = defaultdict(dict)
        for r in con.execute("SELECT symbol, date, value_traded FROM bars WHERE source='b3' AND symbol LIKE '%F'"):
            if len(r["symbol"]) >= 2 and r["symbol"][-2].isdigit():
                frac[r["symbol"][:-1]][r["date"]] = r["value_traded"] or 0.0
        # Só ativos com algum dia ≥ R$15 mi e ≥ 260 pregões: o resto nunca seria elegível.
        cand = [r["symbol"] for r in con.execute(
            "SELECT symbol FROM bars WHERE source='b3' AND NOT (symbol LIKE '%F' AND substr(symbol, -2, 1) GLOB '[0-9]') "
            "GROUP BY symbol HAVING MAX(value_traded) >= 15e6 AND COUNT(*) >= 260")]
        survivors = [s for s in cand if con.execute(
            "SELECT 1 FROM bars WHERE source='b3' AND symbol=? AND date=?", (s, last)).fetchone()]
    ensure_b3_split_events(survivors)
    ysplits = _yahoo_splits(survivors)
    crash_dates = index_crash_dates("BR")
    out = []
    with connect() as con:
        for sym in cand:
            # Cobertura contínua começa em 2020 (arquivos anuais); dias avulsos anteriores criariam saltos falsos.
            rows = con.execute("SELECT date, open, high, low, close, value_traded FROM bars "
                               "WHERE source='b3' AND symbol=? AND date >= '2020-01-01' ORDER BY date",
                               (sym,)).fetchall()
            if len(rows) < 260:
                continue
            inst = {r["date"]: (r["codbdi"], r["especi"], r["name"]) for r in con.execute(
                "SELECT date, codbdi, especi, name FROM b3_instruments WHERE symbol=? AND tpmerc='010'", (sym,))}
            dates = [r["date"] for r in rows]
            fr = frac.get(sym, {})
            s = Series(sym, dates,
                       np.array([r["open"] for r in rows], float), np.array([r["high"] for r in rows], float),
                       np.array([r["low"] for r in rows], float), np.array([r["close"] for r in rows], float),
                       np.array([(r["value_traded"] or 0.0) + fr.get(r["date"], 0.0) for r in rows], float),
                       {"inst": inst, "survivor": sym in survivors})
            # Eventos do Yahoo (cobrem bonificações) + detector para saltos que o Yahoo não registrou,
            # ignorando detecções a até 5 dias de um evento do Yahoo (evita ajustar duas vezes).
            ys = ysplits.get(sym, [])
            near = {date.fromisoformat(d) for d, _ in ys}
            det = [(d, r) for d, r in _detect_splits(dates, s.o, s.c, ignore_dates=crash_dates)
                   if all(abs((date.fromisoformat(d) - x).days) > 5 for x in near)]
            _apply_splits(s, sorted(ys + det))
            out.append(s)
    return out, last


def load_us() -> tuple[list[Series], str, dict]:
    syms = json.loads((LOCAL_DIR / "us_history_symbols.json").read_text())
    snap = {}
    snaps = sorted((LOCAL_DIR / "universe").glob("US_*_full.json"))
    if snaps:
        snap = {a["symbol"]: a for a in json.loads(snaps[-1].read_text(encoding="utf-8"))}
    out = []
    with connect() as con:
        last = con.execute("SELECT MAX(date) d FROM bars WHERE source='yahoo' AND symbol='SPY'").fetchone()["d"]
        for sym in syms:
            rows = con.execute("SELECT date, open, high, low, close, volume FROM bars WHERE source='yahoo' "
                               "AND symbol=? ORDER BY date", (sym,)).fetchall()
            if len(rows) < 260:
                continue
            c = np.array([r["close"] for r in rows], float)
            out.append(Series(sym, [r["date"] for r in rows],
                              np.array([r["open"] for r in rows], float), np.array([r["high"] for r in rows], float),
                              np.array([r["low"] for r in rows], float), c,
                              c * np.array([r["volume"] or 0 for r in rows], float),
                              {"class": snap.get(sym, {}).get("asset_class", "ACAO"), "survivor": True}))
    return out, last, snap


def regime_map(market: str) -> dict[str, bool]:
    proxy = INDEX_PROXY[market]
    src = "b3" if market == "BR" else "yahoo"
    with connect() as con:
        rows = con.execute("SELECT date, open, close FROM bars WHERE source=? AND symbol=? AND date >= '2020-01-01' "
                           "ORDER BY date", (src, proxy)).fetchall()
    dates = [r["date"] for r in rows]
    c = np.array([r["close"] for r in rows], float)
    if market == "BR":  # COTAHIST é bruto: ajusta desdobramentos do próprio BOVA11
        o = np.array([r["open"] for r in rows], float)
        s = Series(proxy, dates, o, o.copy(), o.copy(), c, np.zeros(len(c)), {})
        _apply_splits(s, _detect_splits(dates, o, c))
        c = s.c
    m200 = sma(c, 200)
    return {r["date"]: bool(c[i] > m200[i]) for i, r in enumerate(rows) if not math.isnan(m200[i])}


# ----------------------------------------------------------------------------- sinais e simulação

def _b3_allowed(meta: dict, d: str) -> bool:
    info = meta["inst"].get(d)
    if not info:
        return False
    codbdi, especi, name = info
    if codbdi in universe.B3_VETO_CODBDI:
        return False
    cls = universe.b3_class(codbdi, especi)
    if cls in (None, "FII"):          # FIIs fora até haver série ajustada por rendimentos
        return False
    if cls in ("ETF", "BDR") and universe._CRYPTO.search(name or ""):
        return False
    return True


def _simulate(s: Series, i: int, stop: float, target: float, lo: float, hi: float,
              cost: float, last_date: str):
    """Devolve (status, outcome, R, exit_kind, exit_index)."""
    j = i + 1
    n = len(s.c)
    if j >= n:
        return ("open", None, None, None, None)
    op = s.o[j]
    if op < lo or op > hi or op <= stop or op >= target:
        return ("skip", None, None, None, None)
    entry, risk = op, op - stop
    for d in range(TIME_STOP):
        k = j + d
        if k >= n:
            if s.dates[-1] >= last_date:
                return ("open", None, None, None, None)      # trade ainda em andamento no fim dos dados
            ex, out, kind = s.c[-1], 0, "delist"
            break
        if d > 0 and s.o[k] <= stop:
            ex, out, kind = s.o[k], 0, "stop"
            break
        if d > 0 and s.o[k] >= target:
            ex, out, kind = s.o[k], 1, "target"
            break
        if s.l[k] <= stop:
            ex, out, kind = stop, 0, "stop"
            break
        if s.h[k] >= target:
            ex, out, kind = target, 1, "target"
            break
        if d == TIME_STOP - 1:
            ex, out, kind = s.c[k], 0, "time"
            break
    r = (ex - entry) / risk - cost * (entry + ex) / risk
    return ("done", out, r, kind, k)


def indicators(s: Series) -> dict:
    """Indicadores usados pelos setups (SETUPS.md v1). Compartilhado com os candidatos do domingo."""
    n = len(s.c)
    hi20_incl = np.full(n, np.nan)
    if n >= 20:
        hi20_incl[19:] = sliding_window_view(s.h, 20).max(axis=1)
    return {"m20": sma(s.c, 20), "m50": sma(s.c, 50), "m200": sma(s.c, 200), "a14": atr(s.h, s.l, s.c, 14),
            "hi20_prev": prev_max(s.h, 20), "hi20_incl": hi20_incl, "val_prev20": prev_mean(s.value, 20),
            "adtv20": sma(s.value, 20)}


def setup_signals(s: Series, ind: dict, i: int) -> dict[str, tuple[float, float]]:
    """Setups que dispararam no fechamento do pregão i → banda de entrada (SETUPS.md v1)."""
    A = ind["a14"][i]
    m20, m50, m200 = ind["m20"], ind["m50"], ind["m200"]
    hi20_prev, val_prev20 = ind["hi20_prev"], ind["val_prev20"]
    c, h, l = s.c[i], s.h[i], s.l[i]
    sig = {}
    # Setup W — rompimento
    for j in (i - 2, i - 1, i):
        lvl = hi20_prev[j]
        if (not math.isnan(lvl) and s.c[j] > lvl and not math.isnan(val_prev20[j])
                and s.value[j] >= 1.5 * val_prev20[j] and c > lvl):
            if (c > m50[i] and h > l and (c - l) / (h - l) >= 0.67 and c - m20[i] <= 3 * A):
                sig["W"] = (c - 0.5 * A, c + 0.5 * A)
            break
    # Setup C — recuo em tendência
    if (c > m200[i] and m50[i] > m200[i] and c < m20[i] and ind["hi20_incl"][i] - c >= 1.5 * A
            and m50[i] - A <= c <= m50[i] + 1.5 * A and c < s.c[i - 5]
            and s.value[i] <= 2.0 * ind["adtv20"][i]):
        sig["C"] = (c - 0.5 * A, c + 0.3 * A)
    return sig


def scan(market: str, series: list[Series], last_date: str) -> list[tuple]:
    reg = regime_map(market)
    rules = universe.RULES[market]
    start = START[market].isoformat()
    sess = calendars.sessions(market, date(2019, 1, 1), date.fromisoformat(last_date))
    sidx = {d.isoformat(): i for i, d in enumerate(sess)}
    week_end = set()
    for a, b in zip(sess, sess[1:] + [None]):
        if b is None or b.isocalendar()[:2] != a.isocalendar()[:2]:
            week_end.add(a.isoformat())
    records = []
    for s in series:
        n = len(s.c)
        if n < 260:
            continue
        ind = indicators(s)
        a14, adtv20 = ind["a14"], ind["adtv20"]
        first = date.fromisoformat(s.dates[0])
        busy_until = {"W": -1, "C": -1}
        for i in range(260, n):
            d = s.dates[i]
            if d < start or d not in week_end or d not in reg:
                continue
            # elegibilidade point-in-time
            if date.fromisoformat(d) - first < timedelta(days=rules["min_history_days"]):
                continue
            if s.c[i] < rules["min_price"] or adtv20[i] < rules["min_adtv"]:
                continue
            if d not in sidx or s.dates[i - 19] not in sidx or sidx[d] - sidx[s.dates[i - 19]] != 19:
                continue
            if market == "BR" and not _b3_allowed(s.meta, d):
                continue
            A = a14[i]
            if not A or math.isnan(A) or A <= 0:
                continue
            c = s.c[i]
            sig = setup_signals(s, ind, i)
            if not sig:
                continue
            tier = 1 if adtv20[i] >= TIER_CUT[market] else 0
            cost = cost_per_side(market, adtv20[i])
            week = sidx[d] // 5
            for setup, (lo, hi) in sig.items():
                if i <= busy_until[setup]:
                    continue
                default_exit = None
                for m in M_GRID:
                    for k in K_GRID:
                        stop, target = c - m * A, c + k * m * A
                        st, out, r, kind, ex_i = _simulate(s, i, stop, target, lo, hi, cost, last_date)
                        records.append((setup, d, s.symbol, int(reg[d]), tier, m, k, st, out, r, kind,
                                        int(s.meta.get("survivor", True)), week))
                        if m == DEFAULT_M[setup] and k == 2.0 and st == "done":
                            default_exit = ex_i
                if default_exit is not None:
                    busy_until[setup] = default_exit
    return records


# ----------------------------------------------------------------------------- estatística

def _boot_ci(weeks: np.ndarray, outs: np.ndarray, B: int = 1000, block: int = 3, seed: int = 7):
    """IC 90% por bootstrap em blocos de `block` semanas."""
    if len(outs) == 0:
        return (None, None)
    blocks = weeks // block
    ub, inv = np.unique(blocks, return_inverse=True)
    hits = np.bincount(inv, weights=outs, minlength=len(ub))
    cnt = np.bincount(inv, minlength=len(ub)).astype(float)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(ub), size=(B, len(ub)))
    p = hits[idx].sum(axis=1) / np.maximum(cnt[idx].sum(axis=1), 1)
    return (float(np.quantile(p, 0.05)), float(np.quantile(p, 0.95)))


def aggregate(records: list[tuple], survivors_only: bool = False) -> dict:
    cells: dict[tuple, list] = defaultdict(list)
    skips: dict[tuple, int] = defaultdict(int)
    for (setup, d, sym, regime, tier, m, k, st, out, r, kind, surv, week) in records:
        if survivors_only and not surv:
            continue
        for rg in (regime, "all"):
            for tr in (tier, "all"):
                key = (setup, rg, tr, m, k)
                if st == "done":
                    cells[key].append((out, r, kind, week))
                elif st == "skip":
                    skips[key] += 1
    res = {}
    for key, rows in cells.items():
        outs = np.array([x[0] for x in rows], float)
        rs = np.array([x[1] for x in rows], float)
        weeks = np.array([x[3] for x in rows], int)
        ts = [x[1] for x in rows if x[2] == "time"]
        nt = [x[1] for x in rows if x[0] == 0]
        lo, hi = _boot_ci(weeks, outs)
        res[key] = {"n": len(rows), "weeks": int(len(set(weeks.tolist()))), "p": float(outs.mean()),
                    "ci_lo": lo, "ci_hi": hi, "exp_r": float(rs.mean()),
                    "loss_avg_r": float(np.mean(nt)) if nt else None,
                    "time_stop_share": len(ts) / len(rows), "time_stop_avg_r": float(np.mean(ts)) if ts else None,
                    "skip_share": skips[key] / (skips[key] + len(rows))}
    return res


# ----------------------------------------------------------------------------- saída

def _fmt_cell(c: dict | None) -> str:
    if not c:
        return "—"
    warn = " ⚠" if c["n"] < 30 else ""
    return f"{c['p'] * 100:.0f}% [{c['ci_lo'] * 100:.0f}–{c['ci_hi'] * 100:.0f}] (N={c['n']}){warn}"


def write_outputs(market: str, res: dict, extra: dict, haircut: dict | None = None) -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = OUT_DIR / f"base_rates_{market}.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["setup", "regime", "tier", "m", "k", "n", "weeks", "p", "ci90_lo", "ci90_hi", "p_adj",
                    "exp_r_net", "loss_avg_r", "time_stop_share", "time_stop_avg_r", "skip_share"])
        for (setup, rg, tr, m, k), c in sorted(res.items(), key=lambda kv: tuple(map(str, kv[0]))):
            hc = (haircut or {}).get((setup, tr, m, k), 0.0)
            w.writerow([setup, {1: "acima_MM200", 0: "abaixo_MM200"}.get(rg, rg),
                        {1: "alto", 0: "baixo"}.get(tr, tr), m, k, c["n"], c["weeks"], round(c["p"], 4),
                        round(c["ci_lo"], 4), round(c["ci_hi"], 4), round(min(c["p"] + min(hc, 0.0), 1), 4),
                        round(c["exp_r"], 3),
                        None if c["loss_avg_r"] is None else round(c["loss_avg_r"], 3),
                        round(c["time_stop_share"], 3),
                        None if c["time_stop_avg_r"] is None else round(c["time_stop_avg_r"], 3),
                        round(c["skip_share"], 3)])

    L = [f"# Base rates — {'B3' if market == 'BR' else 'EUA'}", ""]
    if TIME_STOP != 25:
        L.append(f"> **Variante de estudo: time stop de {TIME_STOP} pregões.** Não é a tabela oficial.")
        L.append("")
    L.append(f"Gerado por `desk.py base-rates --market {market}` em {date.today().isoformat()}. "
             f"Setups: `base_rates/SETUPS.md` v1. Sinais de {START[market].isoformat()} a {extra['last_date']}.")
    L.append("")
    L.append("**Como ler:** p = frequência com que o alvo veio antes do stop e do time stop; entre colchetes, "
             "intervalo de 90% (bootstrap em blocos de 3 semanas); N = trades simulados. ⚠ = N < 30, não usar "
             "sem justificativa. Use a célula do seu regime e tier no ticket e declare o ajuste.")
    L.append("")
    if market == "US":
        L.append("**Viés de sobrevivência:** os EUA só têm ativos listados hoje. A coluna *p ajustado* aplica o "
                 "haircut medido na B3 (todos os ativos × só sobreviventes), apenas quando ele reduz a taxa.")
        L.append("")
    for setup in ("W", "C"):
        m = DEFAULT_M[setup]
        L.append(f"## Setup {setup} — {SETUP_NAME[setup]} (m = {m} ATR)")
        L.append("")
        L.append("| Regime | Tier | " + " | ".join(f"R:R {k:g}" for k in K_GRID) + " |")
        L.append("|---|---|" + "---|" * len(K_GRID))
        for rg, rgl in ((1, "Índice > MM200"), (0, "Índice < MM200"), ("all", "Todos")):
            for tr, trl in ((1, TIER_LABEL[market][1]), (0, TIER_LABEL[market][0]), ("all", "Todos")):
                cells = [_fmt_cell(res.get((setup, rg, tr, m, k))) for k in K_GRID]
                L.append(f"| {rgl} | {trl} | " + " | ".join(cells) + " |")
        L.append("")
        if market == "US" and haircut:
            L.append("p ajustado por sobrevivência (todos os regimes):")
            L.append("")
            L.append("| Tier | " + " | ".join(f"R:R {k:g}" for k in K_GRID) + " |")
            L.append("|---|" + "---|" * len(K_GRID))
            for tr, trl in ((1, TIER_LABEL[market][1]), (0, TIER_LABEL[market][0])):
                vals = []
                for k in K_GRID:
                    c = res.get((setup, "all", tr, m, k))
                    hc = haircut.get((setup, tr, m, k), 0.0)
                    vals.append("—" if not c else f"{(c['p'] + min(hc, 0)) * 100:.0f}% (haircut {min(hc, 0) * 100:+.1f} pp)")
                L.append(f"| {trl} | " + " | ".join(vals) + " |")
            L.append("")
        L.append("Expectancy líquida de custos (R médio por trade), todos os regimes e tiers:")
        L.append("")
        L.append("| m | " + " | ".join(f"R:R {k:g}" for k in K_GRID) + " | time stops (R:R 2) |")
        L.append("|---|" + "---|" * len(K_GRID) + "---|")
        for mm in M_GRID:
            vals = []
            for k in K_GRID:
                c = res.get((setup, "all", "all", mm, k))
                vals.append("—" if not c else f"{c['exp_r']:+.2f}R")
            c2 = res.get((setup, "all", "all", mm, 2.0))
            tsv = "—" if not c2 or c2["time_stop_avg_r"] is None else \
                f"{c2['time_stop_share'] * 100:.0f}% saem no tempo, média {c2['time_stop_avg_r']:+.2f}R"
            L.append(f"| {mm:g} | " + " | ".join(vals) + f" | {tsv} |")
        L.append("")
        L.append(f"Admissão (EV ≥ +0,2R), m = {m:g}, todos os regimes e tiers. *Conservadora* = regra atual "
                 "(todo não-alvo = −1R); *empírica* = não-alvo vale o R médio observado (L̄).")
        L.append("")
        L.append("| R:R | p histórico | L̄ (R médio do não-alvo) | p mínimo conservadora | p mínimo empírica |")
        L.append("|---|---|---|---|---|")
        for k in K_GRID:
            c = res.get((setup, "all", "all", m, k))
            if not c or c["loss_avg_r"] is None:
                continue
            lb = c["loss_avg_r"]
            p_cons = 1.2 / (k + 1)
            p_emp = (0.2 - lb) / (k - lb)
            L.append(f"| {k:g} | {c['p'] * 100:.0f}% | {lb:+.2f}R | {p_cons * 100:.0f}% "
                     f"(+{(p_cons - c['p']) * 100:.0f} pp) | {p_emp * 100:.0f}% (+{(p_emp - c['p']) * 100:.0f} pp) |")
        L.append("")
    if extra.get("notes"):
        L.append("## Notas")
        L.append("")
        L.extend(f"- {n}" for n in extra["notes"])
        L.append("")
    L.append(f"Tabela completa (todas as combinações de m, k, regime e tier): `base_rates/base_rates_{market}.csv`.")
    md_path = OUT_DIR / f"base_rates_{market}.md"
    md_path.write_text("\n".join(L) + "\n", encoding="utf-8")
    return {"md": str(md_path), "csv": str(csv_path)}


def survivorship_haircut(res_all: dict, res_surv: dict) -> dict:
    """Δ = p(todos) − p(só sobreviventes), por setup, tier, m, k, em todos os regimes."""
    hc = {}
    for (setup, rg, tr, m, k), c in res_all.items():
        if rg != "all" or tr == "all":
            continue
        s = res_surv.get((setup, rg, tr, m, k))
        if s:
            hc[(setup, tr, m, k)] = c["p"] - s["p"]
    return hc


def run(market: str, time_stop: int = 25) -> dict:
    """time_stop ≠ 25 gera uma variante de estudo em base_rates/variantes/, sem tocar nos oficiais."""
    global TIME_STOP, OUT_DIR
    TIME_STOP = time_stop
    if time_stop != 25:
        OUT_DIR = REPO_ROOT / "base_rates" / "variantes" / f"time_stop_{time_stop}"
    if market == "BR":
        series, last = load_b3()
        recs = scan("BR", series, last)
        res = aggregate(recs)
        res_surv = aggregate(recs, survivors_only=True)
        hc = survivorship_haircut(res, res_surv)
        (LOCAL_DIR / f"survivorship_haircut{'' if time_stop == 25 else f'_ts{time_stop}'}.json").write_text(json.dumps(
            {"|".join(map(str, k)): v for k, v in hc.items()}), encoding="utf-8")
        n_delisted = sum(1 for s in series if not s.meta["survivor"])
        notes = [f"{len(series)} ativos analisados, dos quais {n_delisted} já não negociam hoje (deslistados, "
                 "incorporados ou trocaram de ticker): é isso que elimina o viés de sobrevivência.",
                 "Proventos em dinheiro não estão ajustados (viés conservador). FIIs fora por enquanto.",
                 "Haircut de sobrevivência medido aqui (p todos − p só sobreviventes, pp, m padrão, R:R 2): " +
                 ", ".join(f"{s}/{TIER_LABEL['BR'][t]}: {hc.get((s, t, DEFAULT_M[s], 2.0), 0) * 100:+.1f}"
                           for s in ("W", "C") for t in (1, 0))]
        paths = write_outputs("BR", res, {"last_date": last, "notes": notes})
        return {"market": "BR", "signals": len(recs) // (len(M_GRID) * len(K_GRID)), "series": len(series),
                "delisted": n_delisted, **paths}
    series, last, _ = load_us()
    recs = scan("US", series, last)
    res = aggregate(recs)
    hc_path = LOCAL_DIR / f"survivorship_haircut{'' if time_stop == 25 else f'_ts{time_stop}'}.json"
    hc = {}
    if hc_path.exists():
        for key, v in json.loads(hc_path.read_text(encoding="utf-8")).items():
            s, t, m, k = key.split("|")
            hc[(s, int(t), float(m), float(k))] = v
    notes = [f"{len(series)} ativos listados hoje (com viés de sobrevivência; ver p ajustado).",
             "Preço mínimo checado com preço ajustado por desdobramento."]
    paths = write_outputs("US", res, {"last_date": last, "notes": notes}, haircut=hc)
    return {"market": "US", "signals": len(recs) // (len(M_GRID) * len(K_GRID)), "series": len(series), **paths}
