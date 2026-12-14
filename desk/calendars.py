"""Calendários de pregão da B3 e da NYSE, por regra (sem pandas).

As regras cobrem feriados recorrentes. Fechamentos avulsos (luto nacional, mudanças da B3)
entram em EXTRA_CLOSED / EXTRA_OPEN e são conferidos contra os dias que de fato tiveram
negociação (`desk.py validate`).
"""
from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache


def easter(year: int) -> date:
    """Domingo de Páscoa (algoritmo de Meeus/Jones/Butcher, calendário gregoriano)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """n-ésimo dia da semana do mês (weekday: seg=0). n=-1 = último."""
    if n > 0:
        d = date(year, month, 1)
        d += timedelta(days=(weekday - d.weekday()) % 7)
        return d + timedelta(weeks=n - 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    d = nxt - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def _observed(d: date) -> date:
    """Regra americana: sábado → sexta, domingo → segunda."""
    if d.weekday() == 5:
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


def _last_weekday_of_year(year: int) -> date:
    d = date(year, 12, 31)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


@lru_cache(maxsize=None)
def b3_holidays(year: int) -> set[date]:
    e = easter(year)
    hol = {
        date(year, 1, 1),
        e - timedelta(days=48),  # segunda de carnaval
        e - timedelta(days=47),  # terça de carnaval
        e - timedelta(days=2),   # sexta-feira santa
        date(year, 4, 21),
        date(year, 5, 1),
        e + timedelta(days=60),  # Corpus Christi
        date(year, 9, 7),
        date(year, 10, 12),
        date(year, 11, 2),
        date(year, 11, 15),
        date(year, 12, 24),
        date(year, 12, 25),
        _last_weekday_of_year(year),  # sem pregão no último dia útil do ano (31/12 ou a sexta antes)
    }
    if year >= 2024:
        hol.add(date(year, 11, 20))  # Consciência Negra, feriado nacional (Lei 14.759/2023)
    return hol


@lru_cache(maxsize=None)
def nyse_holidays(year: int) -> set[date]:
    hol = set()
    ny = date(year, 1, 1)
    if ny.weekday() != 5:  # NYSE não compensa 1º de janeiro no sábado
        hol.add(_observed(ny))
    hol.add(_nth_weekday(year, 1, 0, 3))   # Martin Luther King Jr.
    hol.add(_nth_weekday(year, 2, 0, 3))   # Washington's Birthday
    hol.add(easter(year) - timedelta(days=2))  # Good Friday
    hol.add(_nth_weekday(year, 5, 0, -1))  # Memorial Day
    if year >= 2022:
        hol.add(_observed(date(year, 6, 19)))  # Juneteenth
    hol.add(_observed(date(year, 7, 4)))
    hol.add(_nth_weekday(year, 9, 0, 1))   # Labor Day
    hol.add(_nth_weekday(year, 11, 3, 4))  # Thanksgiving
    hol.add(_observed(date(year, 12, 25)))
    # 1º de janeiro do ano seguinte no sábado não é compensado; nada a fazer aqui.
    return hol


# Fechamentos avulsos e exceções conhecidas, conferidos com dados (ver validate).
EXTRA_CLOSED: dict[str, set[date]] = {
    # Até 2021 a B3 fechava nos feriados de São Paulo (25/01, 09/07, 20/11), com exceções em 2020.
    # Lista conferida contra o COTAHIST e o Yahoo (validate com years=8). Antes de 2018: não verificado.
    "BR": {
        date(2018, 1, 25), date(2018, 7, 9), date(2018, 11, 20),
        date(2019, 1, 25), date(2019, 7, 9), date(2019, 11, 20),
        date(2021, 1, 25), date(2021, 7, 9),
    },
    "US": {
        date(2018, 12, 5),  # luto nacional, George H. W. Bush
        date(2025, 1, 9),   # luto nacional, Jimmy Carter
    },
}
EXTRA_OPEN: dict[str, set[date]] = {"BR": set(), "US": set()}

_RULES = {"BR": b3_holidays, "US": nyse_holidays}


def is_session(market: str, d: date) -> bool:
    if d in EXTRA_OPEN[market]:
        return True
    if d.weekday() >= 5 or d in EXTRA_CLOSED[market]:
        return False
    return d not in _RULES[market](d.year)


def sessions(market: str, start: date, end: date) -> list[date]:
    out, d = [], start
    while d <= end:
        if is_session(market, d):
            out.append(d)
        d += timedelta(days=1)
    return out


def next_session(market: str, d: date, include_today: bool = False) -> date:
    d = d if include_today else d + timedelta(days=1)
    while not is_session(market, d):
        d += timedelta(days=1)
    return d


def add_sessions(market: str, d: date, n: int) -> date:
    """Pregão que fica n pregões depois de d (d contado como pregão 1 se for pregão)."""
    cur = d if is_session(market, d) else next_session(market, d)
    for _ in range(n - 1):
        cur = next_session(market, cur)
    return cur


def first_session_of_month(market: str, year: int, month: int) -> date:
    return next_session(market, date(year, month, 1), include_today=True)
