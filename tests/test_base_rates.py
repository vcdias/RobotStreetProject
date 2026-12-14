"""Testes do simulador de trades e do ajuste de desdobramentos. Rodar: python tests/test_base_rates.py"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from desk.base_rates import TIME_STOP, Series, _apply_splits, _detect_splits, _simulate, atr, prev_max, sma  # noqa: E402


def mk(bars):
    """bars: lista de (o, h, l, c). Índice 0 = dia do sinal."""
    a = np.array(bars, float)
    return Series("T", [f"2026-01-{i + 1:02d}" for i in range(len(bars))], a[:, 0].copy(), a[:, 1].copy(),
                  a[:, 2].copy(), a[:, 3].copy(), np.ones(len(bars)), {})


LAST = "2099-12-31"  # séries de teste "terminam" antes do fim dos dados → nunca ficam 'open'


def test_target_first():
    s = mk([(100, 100, 100, 100), (100, 101, 99, 100), (100, 111, 100, 110)])
    st, out, r, kind, _ = _simulate(s, 0, 95, 110, 90, 105, 0.0, LAST)
    assert (st, out, kind) == ("done", 1, "target") and abs(r - 2.0) < 1e-9


def test_stop_wins_tie():
    s = mk([(100, 100, 100, 100), (100, 111, 94, 100)])
    st, out, r, kind, _ = _simulate(s, 0, 95, 110, 90, 105, 0.0, LAST)
    assert (out, kind) == (0, "stop") and abs(r + 1.0) < 1e-9


def test_gap_through_stop_exits_at_open():
    s = mk([(100, 100, 100, 100), (100, 101, 99, 100), (90, 91, 89, 90)])
    st, out, r, kind, _ = _simulate(s, 0, 95, 110, 90, 105, 0.0, LAST)
    assert kind == "stop" and abs(r - (-2.0)) < 1e-9  # saiu a 90 com risco de 5


def test_band_skip():
    s = mk([(100, 100, 100, 100), (106, 107, 105, 106)])
    assert _simulate(s, 0, 95, 110, 90, 105, 0.0, LAST)[0] == "skip"


def test_time_stop():
    bars = [(100, 100, 100, 100)] + [(100, 101, 99, 100.5)] * (TIME_STOP + 5)
    s = mk(bars)
    st, out, r, kind, ex = _simulate(s, 0, 95, 110, 90, 105, 0.0, LAST)
    assert (out, kind, ex) == (0, "time", TIME_STOP) and abs(r - 0.1) < 1e-9


def test_open_trade_at_end_of_data():
    s = mk([(100, 100, 100, 100), (100, 101, 99, 100)])
    assert _simulate(s, 0, 95, 110, 90, 105, 0.0, s.dates[-1])[0] == "open"


def test_costs():
    s = mk([(100, 100, 100, 100), (100, 111, 100, 110)])
    _, _, r, _, _ = _simulate(s, 0, 95, 110, 90, 105, 0.001, LAST)
    assert abs(r - (2.0 - 0.001 * 210 / 5)) < 1e-9


def test_split_detection_and_adjust():
    s = mk([(100, 100, 100, 100), (100, 101, 99, 100), (50, 51, 49, 50.5)])
    sp = _detect_splits(s.dates, s.o, s.c)
    assert sp == [("2026-01-03", 2)]
    _apply_splits(s, sp)
    assert s.c[0] == 50 and s.c[2] == 50.5


def test_reverse_split_and_no_false_positive():
    s = mk([(1, 1, 1, 1), (10, 10, 10, 10), (7, 7, 7, 7)])  # grupamento 10:1, depois queda de 30% (não é split)
    assert _detect_splits(s.dates, s.o, s.c) == [("2026-01-02", 0.1)]


def test_split_detector_ignores_index_crash_dates():
    # Queda de 50% em dia de crash sistêmico do índice (ignore_dates) não vira split 2:1
    s = mk([(100, 100, 100, 100), (100, 101, 99, 100), (50, 51, 49, 50.5)])
    assert _detect_splits(s.dates, s.o, s.c, ignore_dates={"2026-01-03"}) == []


def test_indicators():
    x = np.arange(1, 11, dtype=float)
    assert sma(x, 3)[2] == 2 and np.isnan(sma(x, 3)[1])
    assert prev_max(x, 3)[3] == 3 and np.isnan(prev_max(x, 3)[2])
    h, l, c = np.full(20, 11.0), np.full(20, 9.0), np.full(20, 10.0)
    assert abs(atr(h, l, c, 14)[-1] - 2.0) < 1e-9


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} testes ok")
