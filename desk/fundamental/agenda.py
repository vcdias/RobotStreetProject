"""Agenda do ciclo mensal do Fundamental v2: que domingo é ciclo, de que pregão é o screen, se é o ciclo de montagem
e o que a tarefa agendada de domingo tem a fazer hoje. Sem IA.

Ciclo (decisões 23 e 24): o último domingo do mês, às 15h, depois da sessão do v1.2. Exceção da decisão 23: o
primeiro ciclo é o domingo 2027-01-03 (plano B: 2027-01-10, pela variável ROBOTSTREET_FIRST_CYCLE_FUND), e a
cadência normal volta em 2027-01-31.

Screen: o último pregão de cada mercado antes do domingo do ciclo. Quando o mês termina no meio da semana (março de
2027: ciclo no dia 28, último pregão no dia 31), o screen é o da sexta antes do ciclo, porque o pacote não pode usar
um pregão que ainda não aconteceu.

`screen` roda os screens devidos do próximo ciclo (o pregão do screen já passou e o arquivo ainda não existe) e é
chamado pela rotina diária (`scripts/rotina_fundamental.cmd`); a tarefa de domingo chama de novo, por garantia.

Uso:
  python -m desk.fundamental.agenda status [--today AAAA-MM-DD]
  python -m desk.fundamental.agenda screen [--today AAAA-MM-DD]
"""
from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta

from .. import calendars                    # v1.2, só leitura
from . import monthly
from .mecfund import LEDGER_PATH, FUND_BOOKS
from ..ledger import Ledger

FIRST_CYCLE = date(2027, 1, 3)
MARKETS = ("BR", "US")
SCREEN_LOOKAHEAD = 7        # dias: o screen só roda para um ciclo que está perto


def first_cycle() -> date:
    v = os.environ.get("ROBOTSTREET_FIRST_CYCLE_FUND")
    return date.fromisoformat(v) if v else FIRST_CYCLE


def last_sunday(y: int, m: int) -> date:
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    d = nxt - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - 6) % 7)


def is_cycle_day(d: date) -> bool:
    f = first_cycle()
    return d == f or (d > f and d == last_sunday(d.year, d.month))


def next_cycle(d: date) -> date:
    """O primeiro domingo de ciclo a partir de `d` (inclusive)."""
    f = first_cycle()
    if d <= f:
        return f
    c = last_sunday(d.year, d.month)
    if c < d:
        c = last_sunday(d.year + (d.month == 12), d.month % 12 + 1)
    return c


def screen_date(market: str, cycle: date) -> date:
    d = cycle - timedelta(days=1)
    while not calendars.is_session(market, d):
        d -= timedelta(days=1)
    return d


def screen_path(market: str, as_of: date):
    return monthly.pools_dir() / f"{market}_{as_of.isoformat()}.csv"


def status(events: list[dict], today: date) -> dict:
    """O que existe e o que falta para o ciclo de hoje (ou o próximo)."""
    c = next_cycle(today)
    cid = c.isoformat()
    opened = {e["cycle"] for e in events if e.get("type") == "monthly_open"}
    finals = {e["cycle"] for e in events if e.get("type") == "monthly_final"}
    books = {e["book"] for e in events if e.get("type") == "book_open"}
    scr = {m: screen_date(m, c) for m in MARKETS}
    from . import reviews
    rv = reviews.open_reviews(events)
    return {"today": today.isoformat(), "cycle_day": c == today, "cycle": cid,
            "month1": not (opened - {cid}),       # ciclo de montagem: nenhum ciclo anterior aberto
            "screen": {m: d.isoformat() for m, d in scr.items()},
            "screen_ready": {m: screen_path(m, d).exists() for m, d in scr.items()},
            "fund_books_open": all(b in books for b in FUND_BOOKS),
            "cycle_opened": cid in opened, "cycle_final": cid in finals,
            "unfinished": sorted(opened - finals - {cid}),
            "open_reviews": sorted(rv)}


def _session_closed(market: str, d: date, today: date, live: bool, now: datetime | None) -> bool:
    """O pregão `d` já fechou? Com `--today` explícito (determinístico): só se `today` é depois de `d`. Ao vivo: pelo
    relógio do mercado (`last_closed_session`, v1.2), então a rotina das 22h30 de sexta gera o screen da sexta logo
    depois do fechamento, sem esperar o sábado."""
    if not live:
        return today > d
    from zoneinfo import ZoneInfo
    from ..config import MARKET_TZ
    from ..universe import last_closed_session     # v1.2, só leitura
    tz = ZoneInfo(MARKET_TZ[market])
    local = (now.astimezone(tz) if now.tzinfo else now.replace(tzinfo=tz)) if now else datetime.now(tz)
    return last_closed_session(market, local) >= d


def run_screens(today: date, force: bool = False, live: bool = False, now: datetime | None = None) -> dict:
    """Roda os screens devidos do próximo ciclo. Idempotente: arquivo existente não é refeito.

    `live`: chamada da rotina sem `--today`; o fechamento do pregão do screen é conferido pelo relógio (`now`, padrão
    agora) em vez da data."""
    from . import screens
    c = next_cycle(today)
    out = {"cycle": c.isoformat()}
    for m in MARKETS:
        d = screen_date(m, c)
        p = screen_path(m, d)
        if p.exists():
            out[m] = {"as_of": d.isoformat(), "status": "já existe"}
        elif not _session_closed(m, d, today, live, now) and not force:
            out[m] = {"as_of": d.isoformat(), "status": "o pregão do screen ainda não fechou"}
        elif (c - today).days > SCREEN_LOOKAHEAD:
            out[m] = {"as_of": d.isoformat(), "status": "ciclo distante"}
        else:
            rows = screens.run(m, d, progress=True)
            out[m] = {"as_of": d.isoformat(), "status": "gerado", "file": str(screens.write(m, d, rows)),
                      **{k: v for k, v in screens.summary(m, rows).items() if k in ("emissores", "pacote_w", "pacote_c")}}
    return out


def main(argv=None) -> int:
    import argparse
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m desk.fundamental.agenda", description="Agenda do ciclo mensal do v2")
    ap.add_argument("--ledger", default=str(LEDGER_PATH))
    ap.add_argument("--today", type=date.fromisoformat, default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("screen")
    args = ap.parse_args(argv)
    today = args.today or date.today()
    if args.cmd == "status":
        res = status(Ledger(args.ledger).read(), today)
    else:
        res = run_screens(today, live=args.today is None)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
