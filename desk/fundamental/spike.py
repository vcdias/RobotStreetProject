"""Spike de dados do Portão 2: 20 empresas por mercado, cobertura das métricas e conferências internas.

Nenhum número é conferido contra a memória de um modelo. As conferências são internas às fontes oficiais:
1. Soma de 4 trimestres = valor anual publicado (receita, EBIT, lucro, caixa operacional), tolerância 0,5%.
2. Point-in-time: um dia antes da divulgação do último trimestre, ele não pode aparecer.
3. Sanidade: receita trimestral positiva; margem bruta entre −100% e 100%.
4. Histórico: >= 8 trimestres com margem bruta TTM (para `consecutive_quarters`).
"""
from __future__ import annotations

import time
from datetime import date, timedelta

from . import cvm, edgar, valuation
from .facts import FactSet, KILL_METRICS

US_SPIKE = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "KO", "PG", "JNJ", "XOM", "CAT",
            "HD", "NKE", "COST", "ADBE", "INTC", "F", "DIS", "GILD", "ALKS", "CAR"]
BR_SPIKE = ["PETR4", "VALE3", "EMBJ3", "SBSP3", "AXIA3", "PRIO3", "MGLU3", "ABEV3", "WEGE3", "SUZB3",
            "RENT3", "GGBR4", "RDOR3", "LREN3", "VIVT3", "RADL3", "TOTS3", "CYRE3", "CSNA3", "MBRF3"]

CHECK_CONCEPTS = ("revenue", "operating_income", "net_income", "cfo")
REPORT_METRICS = KILL_METRICS + ("ebitda_ttm", "net_income_ttm", "market_cap", "earnings_yield", "fcf_yield")


def annual_check(fs: FactSet, as_of: date, years: int = 3) -> tuple[int, int, list[str]]:
    ok = tot = 0
    bad = []
    cutoff = as_of - timedelta(days=365 * years + 30)
    for c in CHECK_CONCEPTS:
        q = fs.quarters(c, as_of)
        for (s, e), f in fs._pit(c, as_of).items():
            if s is None or e < cutoff or not (350 <= (e - s).days + 1 <= 380):
                continue
            t = fs.ttm(c, e, as_of, q)
            tot += 1
            if t is None:
                bad.append(f"{c} {e}: sem 4 trimestres")
                continue
            ref = f.value
            if abs(t - ref) <= 0.005 * max(abs(ref), 1.0):
                ok += 1
            else:
                bad.append(f"{c} {e}: soma {t:,.0f} × anual {ref:,.0f}")
    return ok, tot, bad


def pit_check(fs: FactSet, as_of: date) -> str:
    m = fs.latest(as_of)
    if not m or not m["known_since"]:
        return "sem dado"
    before = date.fromisoformat(m["known_since"]) - timedelta(days=1)
    ends = fs.quarter_ends(before)
    if ends and ends[-1].isoformat() >= m["period_end"]:
        return f"FALHA: {m['period_end']} visível em {before}"
    return "ok"


def run_one(symbol: str, fs: FactSet, as_of: date) -> dict:
    t0 = time.perf_counter()
    m = fs.latest(as_of) or {}
    if m:
        m = valuation.valuation(fs, symbol, as_of, m)
    hist = fs.history(as_of, 8)
    ok, tot, bad = annual_check(fs, as_of)
    q = fs.quarters("revenue", as_of)
    recent = sorted((e, v) for e, (_s, v, _f) in q.items() if e > as_of - timedelta(days=3 * 365))
    neg_rev = sum(1 for _e, v in recent if v <= 0)
    jumps = []
    for i, (e, v) in enumerate(recent):
        nb = [x for _d, x in recent[max(0, i - 2):i] + recent[i + 1:i + 3]]
        if len(nb) >= 2:
            med = sorted(nb)[len(nb) // 2]
            if med > 0 and not (0.55 <= v / med <= 1.8):
                jumps.append(f"{e} ({v / med:.2f}× vizinhos)")
    gm = m.get("gross_margin")
    return {
        "symbol": symbol,
        "name": fs.name,
        "period_end": m.get("period_end"),
        "known_since": m.get("known_since"),
        "lag_days": (date.fromisoformat(m["known_since"]) - date.fromisoformat(m["period_end"])).days if m.get("known_since") else None,
        "missing": [k for k in REPORT_METRICS if m.get(k) is None],
        "annual_ok": ok, "annual_tot": tot, "annual_bad": bad,
        "pit": pit_check(fs, as_of),
        "neg_rev_q": neg_rev,
        "jumps": jumps,
        "flags": list(dict.fromkeys(m.get("flags") or [])),
        "gm_sane": gm is None or -1 <= gm <= 1,
        "hist_gm": sum(1 for h in hist if h.get("gross_margin") is not None),
        "metrics": m,
        "secs": time.perf_counter() - t0,
    }


def run(market: str, as_of: date, symbols: list[str] | None = None) -> tuple[list[dict], float]:
    t0 = time.perf_counter()
    out = []
    if market == "US":
        for s in symbols or US_SPIKE:
            try:
                out.append(run_one(s, edgar.load(s), as_of))
            except Exception as e:  # o spike registra a falha e segue
                out.append({"symbol": s, "error": f"{type(e).__name__}: {e}"})
    else:
        syms = symbols or BR_SPIKE
        loaded = cvm.load(syms, as_of)
        for s in syms:
            try:
                out.append(run_one(s, loaded[s], as_of))
            except Exception as e:
                out.append({"symbol": s, "error": f"{type(e).__name__}: {e}"})
    return out, time.perf_counter() - t0


def _fmt(v, pct=False):
    if v is None:
        return "—"
    if pct:
        return f"{v * 100:.1f}%"
    if abs(v) >= 1e9:
        return f"{v / 1e9:,.1f} bi"
    if abs(v) >= 1e6:
        return f"{v / 1e6:,.1f} mi"
    return f"{v:.2f}"


def report(market: str, rows: list[dict], secs: float, as_of: date) -> str:
    cur = "US$" if market == "US" else "R$"
    lines = [f"### {market} — {len(rows)} empresas, as_of {as_of} ({secs:.0f} s)", ""]
    lines.append("| Ativo | Trim. | Lag (d) | Anual = Σ trim. | PIT | Hist. | Receita TTM a/a | Mg bruta | Mg op. | FCF TTM | DL/EBITDA | ROIC | Ações a/a | Valor de mercado | EY | FCF yield | EV/EBITDA | Faltando | Avisos |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        if "error" in r:
            lines.append(f"| {r['symbol']} | ERRO: {r['error']} |" + "|" * 17)
            continue
        m = r["metrics"]
        lines.append(
            f"| {r['symbol']} | {r['period_end']} | {r['lag_days']} | {r['annual_ok']}/{r['annual_tot']} | {r['pit']} | {r['hist_gm']}/8 "
            f"| {_fmt(m.get('revenue_ttm_yoy'), True)} | {_fmt(m.get('gross_margin'), True)} | {_fmt(m.get('operating_margin'), True)} "
            f"| {cur} {_fmt(m.get('fcf_ttm'))} | {_fmt(m.get('net_debt_ebitda'))} | {_fmt(m.get('roic'), True)} "
            f"| {_fmt(m.get('shares_yoy'), True)} | {cur} {_fmt(m.get('market_cap'))} | {_fmt(m.get('earnings_yield'), True)} "
            f"| {_fmt(m.get('fcf_yield'), True)} | {_fmt(m.get('ev_ebitda'))} | {', '.join(r['missing']) or '—'} | {', '.join(r['flags']) or '—'} |")
    probs = [(r["symbol"], b) for r in rows if "error" not in r for b in r["annual_bad"]]
    if probs:
        lines += ["", "Divergências soma × anual:", ""] + [f"- {s}: {b}" for s, b in probs]
    jj = [(r["symbol"], j) for r in rows if "error" not in r for j in r["jumps"]]
    if jj:
        lines += ["", "Receita trimestral fora de 0,55–1,8× os vizinhos (conferir na fonte):", ""] + [f"- {a}: {j}" for a, j in jj]
    neg = [r["symbol"] for r in rows if "error" not in r and r["neg_rev_q"]]
    if neg:
        lines += ["", f"Receita trimestral ≤ 0 em: {', '.join(neg)}"]
    return "\n".join(lines)
