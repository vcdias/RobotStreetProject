"""Regra de admissão do ticket (Rulebook v1.2, Seção 6): EV empírico com travas.

EV = p × R:R + (1 − p) × L, onde L é o R médio observado dos trades que NÃO bateram o alvo,
tirado da célula agregada do setup e do mercado (todos os regimes e tiers), nunca melhor que −0,5R.
Decisão do Vitor em 2026-12-02 (junto com time stop de 25 pregões).

L é interpolado (bilinear) entre os quatro pontos da grade (m, k) em volta do ticket, com o teto de −0,5R aplicado
em cada ponto antes de interpolar. Decisão do Vitor em 2026-12-04, depois do red team da Carren sobre o Baseline:
o degrau "maior ponto ≤" fazia 1 centavo de gap na abertura derrubar o EV em até 0,3R, porque os níveis padrão
ficam exatamente na quina (m = 2, k = 2). Fora da grade: m e R:R acima do último ponto usam o último ponto;
R:R abaixo de 1 usa k = 1; stop mais curto que 1,5 ATR continua L = −1R.
"""
from __future__ import annotations

import csv

from .base_rates import K_GRID, M_GRID, OUT_DIR

EV_MIN = 0.2
L_CAP = -0.5          # L nunca é melhor (menos negativo) que isto
N_WARN = 30


def _load(market: str) -> list[dict]:
    with open(OUT_DIR / f"base_rates_{market}.csv", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _cell(rows, setup, regime, tier, m, k):
    return next((r for r in rows if r["setup"] == setup and r["regime"] == regime and r["tier"] == tier
                 and float(r["m"]) == m and float(r["k"]) == k), None)


L_OFF_GRID = -1.0     # stop mais curto que o menor m da grade: sem célula comparável, vale a regra antiga


def grid_point(m: float, rr: float) -> tuple[float, float]:
    """Célula de referência do ticket (base rate exibida e gap): m = maior ponto da grade ≤ m do ticket (stop mais largo melhora L̄, então
    arredondar para cima seria inflar o EV — red team da Carren, 2026-12-02); k = maior ponto ≤ R:R."""
    below = [x for x in M_GRID if x <= m + 1e-9]
    gm = max(below) if below else min(M_GRID)
    lower = [k for k in K_GRID if k <= rr + 1e-9]
    gk = max(lower) if lower else min(K_GRID)
    return gm, gk


def _bracket(x: float, grid) -> tuple[float, float, float]:
    """(ponto de baixo, ponto de cima, peso do de cima), com x preso aos limites da grade."""
    g = sorted(grid)
    x = min(max(x, g[0]), g[-1])
    for lo, hi in zip(g, g[1:]):
        if x <= hi + 1e-12:
            return lo, hi, (x - lo) / (hi - lo)
    return g[-1], g[-1], 0.0


def interpolated_l(rows, setup: str, m: float, rr: float) -> dict | None:
    """L̄ da célula agregada, bilinear em (m, k), com o teto L_CAP em cada ponto. None se faltar um ponto."""
    m0, m1, wm = _bracket(m, M_GRID)
    k0, k1, wk = _bracket(rr, K_GRID)
    weights = {}
    for gm, a in ((m0, 1 - wm), (m1, wm)):
        for gk, c in ((k0, 1 - wk), (k1, wk)):
            if a * c > 1e-12:          # só os pontos com peso: um ticket em cima da grade usa uma célula só
                weights[(gm, gk)] = weights.get((gm, gk), 0.0) + a * c
    obs = used = 0.0
    for (gm, gk), w in weights.items():
        cell = _cell(rows, setup, "all", "all", gm, gk)
        if not cell or not cell["loss_avg_r"]:
            return None
        obs += w * float(cell["loss_avg_r"])
        used += w * min(float(cell["loss_avg_r"]), L_CAP)
    return {"observed": obs, "used": used, "m": [m0, m1], "k": [k0, k1], "w": [round(wm, 4), round(wk, 4)]}


def evaluate(market: str, setup: str, p: float, rr: float, m: float,
             regime: str = "all", tier: str = "all") -> dict:
    rows = _load(market)
    gm, gk = grid_point(m, rr)
    ref = _cell(rows, setup, regime, tier, gm, gk)
    li = interpolated_l(rows, setup, m, rr)
    if li is None:
        return {"error": "célula de base rate não encontrada", "market": market, "setup": setup, "m": gm, "k": gk}
    l_obs, l_used = li["observed"], li["used"]
    off_grid = m < min(M_GRID) - 1e-9
    if off_grid:
        l_used = min(l_used, L_OFF_GRID)
    ev = p * rr + (1 - p) * l_used
    ev_cons = p * rr - (1 - p)
    p_min = (EV_MIN - l_used) / (rr - l_used)
    out = {
        "market": market, "setup": setup, "p": p, "rr": rr, "m": m,
        "grid_cell": {"m": gm, "k": gk, "interp": {"m": li["m"], "k": li["k"], "w": li["w"]}},
        "loss_avg_r_observed": round(l_obs, 3), "loss_avg_r_used": round(l_used, 3),
        "ev_empirical": round(ev, 3), "ev_conservative_old_rule": round(ev_cons, 3),
        "p_min_for_admission": round(p_min, 4), "admitted": ev >= EV_MIN,
    }
    if off_grid:
        out["off_grid"] = f"m = {m:.2f} < {min(M_GRID)}: L̄ = {L_OFF_GRID}"
    if ref:
        pb = float(ref["p"])
        out["base_rate"] = {"regime": regime, "tier": tier, "p": pb, "ci90": [float(ref["ci90_lo"]), float(ref["ci90_hi"])],
                            "n": int(ref["n"]), "gap_pp": round((p - pb) * 100, 1)}
        if int(ref["n"]) < N_WARN:
            out["warning"] = f"célula com N = {ref['n']} < {N_WARN}: justificar o uso no ticket"
    return out
