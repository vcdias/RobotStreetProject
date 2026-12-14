"""Testes dos benchmarks e do Random Book. Rodar: python tests/test_benchmarks.py"""
import random
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from desk import benchmarks, calendars  # noqa: E402
from desk.books import Book  # noqa: E402
from desk.engine import Bar  # noqa: E402

D = calendars.sessions("US", date(2026, 1, 5), date(2026, 1, 9))   # seg a sex


class Feed:
    def __init__(self, bars, divs=None, splits=None, rate=0.0):
        self.b, self.d, self.s, self.rate = bars, divs or {}, splits or {}, rate

    def bar(self, m, sym, d):
        return self.b.get(d)

    def dividend(self, m, sym, d):
        return self.d.get(d, 0.0)

    def split(self, m, sym, d):
        return self.s.get(d)

    def cdi_rates(self, start, end):
        return [(start.isoformat(), self.rate)]


def test_tr_index_with_dividend_and_split():
    bars = {D[0]: Bar(100, 101, 99, 100), D[1]: Bar(100, 101, 99, 99), D[2]: Bar(50, 51, 49, 50)}
    ix, op = benchmarks.tr_index(Feed(bars, divs={D[1]: 1.0}, splits={D[2]: 2.0}), "US", "X", D[:3])
    assert abs(ix[0] - 1.0) < 1e-12 and op[0] == 1.0
    assert abs(ix[1] - 1.0) < 1e-12              # caiu 1, pagou 1: retorno total zero
    assert abs(op[1] - 1.01) < 1e-12             # abriu a 100 (+1 de provento) sobre 100 de véspera
    assert abs(ix[2] - (100 / 99)) < 1e-12       # 2 × 50 = 100 contra 99 na véspera


def test_tr_index_carries_missing_bar():
    bars = {D[0]: Bar(10, 10, 10, 10), D[2]: Bar(11, 11, 11, 11)}
    ix, _ = benchmarks.tr_index(Feed(bars), "US", "X", D[:3])
    assert ix[1] == ix[0] and abs(ix[2] - 1.1) < 1e-12


def test_cdi_index():
    ix = benchmarks.cdi_index(Feed({}, rate=0.05), D)
    assert ix[0] == 1.0 and abs(ix[-1] - 1.0005 ** (len(D) - 1)) < 1e-12


def test_combined_unit_ignores_contributions():
    a = {"dates": ["d0", "d1", "d2"], "nav_unit": [1.0, 1.1, 1.1], "nav": [100, 110, 160], "contrib": {"d2": 50}, "cdi": {}}
    b = {"dates": ["d0", "d1", "d2"], "nav_unit": [1.0, 1.0, 1.0], "nav": [100, 100, 100], "contrib": {}, "cdi": {}}
    c = benchmarks.combined_unit(a, b)
    assert abs(c[1] - 1.05) < 1e-12 and abs(c[2] - 1.05) < 1e-12   # o aporte de 50 não é retorno


def test_combined_unit_contribution_at_open():
    # Exemplo da Carren: patrimônio 500, aporte de 100 na abertura, tudo sobe 10% no dia → +10%, não +12%.
    a = {"dates": ["d0", "d1"], "nav_unit": [1.0, 1.0], "nav": [250, 330], "contrib": {"d1": 50}, "cdi": {}}
    b = {"dates": ["d0", "d1"], "nav_unit": [1.0, 1.0], "nav": [250, 330], "contrib": {"d1": 50}, "cdi": {}}
    c = benchmarks.combined_unit(a, b)
    assert abs(c[1] - 1.10) < 1e-12


def test_money_path_same_contributions():
    feb = calendars.first_session_of_month("US", 2026, 2)
    sess = calendars.sessions("US", date(2026, 1, 5), feb)
    ix = [1.0] * len(sess)
    bk = Book(book="X", trader="t", market="US", currency="USD", kind="trader", capital=250, monthly=50, params={},
              start=sess[0].isoformat(), cash=250, units=250)
    assert benchmarks.money_path(ix, ix, sess, bk) == 300
    buy = [1.0] * (len(sess) - 1) + [2.0]          # aporte compra pela cota da abertura (2,0), fecha a 1,0
    assert benchmarks.money_path(ix, buy, sess, bk) == 275


def test_max_drawdown():
    assert abs(benchmarks.max_drawdown([1, 1.2, 0.9, 1.3]) - (0.9 / 1.2 - 1)) < 1e-12


def test_desk_medians_default_and_real():
    assert benchmarks.desk_medians([], {})["m"] == benchmarks.DEFAULT_M
    orders = {f"o{i}": {"m": 2.0 + i * 0.1} for i in range(5)}
    entries = [{"order_id": f"o{i}", "rr": 1.5 + i * 0.5} for i in range(5)]
    md = benchmarks.desk_medians(entries, orders)
    assert abs(md["m"] - 2.2) < 1e-12 and abs(md["rr"] - 2.5) < 1e-12


def test_midrank_percentile_ties():
    import numpy as np
    assert benchmarks.midrank_percentile(np.array([1.0, 1.0, 1.0, 1.0]), 1.0) == 50.0
    assert benchmarks.midrank_percentile(np.array([0.9, 1.0, 1.1, 1.2]), 1.0) == 37.5


def test_random_streams_are_reproducible():
    a = random.Random("20261202-WB-BR-sempre_ativo").random()
    b = random.Random("20261202-WB-BR-sempre_ativo").random()
    assert a == b


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
