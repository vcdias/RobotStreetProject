"""Testes da regra de admissão (EV empírico com travas). Rodar: python tests/test_admission.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from desk import admission  # noqa: E402


def _rows(l_avg):
    return [{"setup": "W", "regime": "all", "tier": "all", "m": "2.0", "k": "2.0", "loss_avg_r": str(l_avg),
             "p": "0.2", "ci90_lo": "0.15", "ci90_hi": "0.25", "n": "500"}]


def test_grid_point():
    assert admission.grid_point(2.2, 2.5) == (2.0, 2.0)   # k = maior ponto ≤ R:R
    assert admission.grid_point(2.8, 3.0) == (2.0, 3.0)   # m = maior ponto ≤ m do ticket (não o mais próximo)
    assert admission.grid_point(1.4, 0.8) == (1.5, 1.0)   # abaixo da grade → menor ponto (e L̄ = −1R no evaluate)


def test_ev_empirico():
    orig = admission._load
    admission._load = lambda market: _rows(-0.6)
    try:
        out = admission.evaluate("BR", "W", 0.33, 2.0, 2.0)
        assert abs(out["ev_empirical"] - (0.33 * 2 + 0.67 * -0.6)) < 1e-3 and out["admitted"]
        assert abs(out["ev_conservative_old_rule"] - (0.33 * 2 - 0.67)) < 1e-3
    finally:
        admission._load = orig


def test_teto_de_L():
    orig = admission._load
    admission._load = lambda market: _rows(-0.2)   # L observado melhor que −0,5R → usa −0,5R
    try:
        out = admission.evaluate("BR", "W", 0.25, 2.0, 2.0)
        assert out["loss_avg_r_used"] == -0.5
        assert abs(out["ev_empirical"] - (0.25 * 2 + 0.75 * -0.5)) < 1e-3 and not out["admitted"]
        assert abs(out["p_min_for_admission"] - 0.7 / 2.5) < 1e-3
    finally:
        admission._load = orig


def test_interpolacao_sem_degrau():
    rows = []
    for m, k, l in ((1.5, 1.5, -1.0), (1.5, 2.0, -0.9), (2.0, 1.5, -0.8), (2.0, 2.0, -0.6),
                    (3.0, 1.5, -0.6), (3.0, 2.0, -0.2)):
        rows.append({"setup": "W", "regime": "all", "tier": "all", "m": str(m), "k": str(k), "loss_avg_r": str(l),
                     "p": "0.2", "ci90_lo": "0.15", "ci90_hi": "0.25", "n": "500"})
    orig = admission._load
    admission._load = lambda market: rows
    try:
        L = lambda m, rr: admission.evaluate("BR", "W", 0.3, rr, m)["loss_avg_r_used"]  # noqa: E731
        assert L(2.0, 2.0) == -0.6
        assert abs(L(1.998, 2.0) - -0.6) < 0.002 and abs(L(2.0, 1.997) - -0.6) < 0.002   # 1 centavo não derruba o EV
        assert abs(L(2.5, 2.0) - (-0.6 - 0.5) / 2) < 1e-3     # teto de −0,5R aplicado no ponto (3, 2) antes de interpolar
        assert abs(L(2.49, 2.0) - L(2.51, 2.0)) < 0.01         # sem salto entre 2,49 e 2,51 ATR
        assert L(1.49, 2.0) == -1.0                            # abaixo da grade continua −1R
        assert L(4.0, 2.0) == -0.5                             # acima da grade: último ponto (3, 2), com teto
    finally:
        admission._load = orig


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
