"""desk.py — interface única do Trading Desk. Toda saída é JSON.

Princípio: nenhum número entra num ticket ou relatório vindo da memória de um modelo.
Wharlie (Claude) e Carren (Gemini) chamam este script para obter qualquer dado.

Exemplos:
  python desk.py sessions --market BR --start 2026-12-01 --end 2026-12-31
  python desk.py sync-b3 --date 2026-12-01
  python desk.py sync-yahoo AAPL MSFT --market US --start 2025-01-01
  python desk.py bars PETR4 --source b3 --start 2026-11-01
  python desk.py sync-cdi --start 2026-01-01
  python desk.py validate
  python desk.py universe --market BR
  python desk.py ledger-init --start 2026-12-07
  python desk.py order --file ordem.json
  python desk.py daily --market all
  python desk.py book --book WB-BR
  python desk.py benchmarks --sims 1000
  python desk.py sunday open --cycle 2026-12-06
  python desk.py sunday submit --cycle 2026-12-06 --stage draft --trader WB --file wb_draft.json
  python desk.py sunday carren --cycle 2026-12-06 --stage draft
  python desk.py sunday advance --cycle 2026-12-06
  python desk.py sunday status --cycle 2026-12-06
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

from desk import admission, b3_official, base_rates, books, calendars, cdi, engine, universe, validate, yahoo
from desk.ledger import Ledger
from desk.store import connect


def daily(market: str, upto: date | None, sync: bool) -> list[dict]:
    from desk.feed import CacheFeed, sync_for
    led, out = Ledger(), []
    for m in (["BR", "US"] if market == "all" else [market]):
        st = engine.load(led)
        bks = [b for b in st.books.values() if b.market == m]
        if not bks:
            out.append({"market": m, "note": "nenhum book aberto: rode ledger-init"})
            continue
        end = upto or universe.last_closed_session(m)
        start = min(date.fromisoformat(b.last_date or b.start) for b in bks)
        horizon = (end - timedelta(days=engine.LATE_DIV_DAYS)).isoformat()
        syms = ({p.symbol for b in bks for p in b.positions.values()} | {o["symbol"] for b in bks for o in b.pending.values()}
                | {c["symbol"] for b in bks for c in b.closed if c["date"] >= horizon})   # proventos atrasados
        log = sync_for(m, start, end, syms) if sync else None
        if log:
            # Provento ou barra faltando para um ativo do book vira stop falso ou skip permanente no ledger:
            # melhor esperar. (COTAHIST e CDI ausentes já fazem o motor parar sozinho no pregão sem dado.)
            bad = [e for e in log["errors"] if any(e.startswith(f"Yahoo {s}:") for s in syms)]
            if bad:
                out.append({"market": m, "processed": [], "waiting": {"reason": "falha ao sincronizar dados", "errors": bad},
                            "sync": log})
                continue
        res = engine.process(led, m, end, CacheFeed())
        res["sync"] = log
        out.append(res)
    return out


def sunday_cmd(a) -> dict:
    from desk import candidates, sunday
    led, cyc = Ledger(), a.cycle.isoformat()
    if a.action == "open":
        scan = lambda m, c: candidates.scan(m, c, allow_future_universe=a.allow_future_universe, sync_earnings=not a.no_sync)
        return sunday.open_cycle(led, a.cycle, scan)
    if a.action == "submit":
        if not (a.stage and a.trader and a.file):
            raise SystemExit("submit precisa de --stage, --trader e --file")
        raw = sys.stdin.read() if a.file == "-" else open(a.file, encoding="utf-8").read()
        return sunday.submit(led, cyc, a.stage, a.trader, json.loads(raw), raw=raw)
    if a.action == "carren":
        from desk import carren
        if not a.stage:
            raise SystemExit("carren precisa de --stage")
        return carren.run_stage(led, cyc, a.stage)
    if a.action == "advance":
        return sunday.advance(led, cyc, force=a.force, reason=a.reason)
    if a.action == "feedback":   # avisos do PRÓPRIO envio; o orquestrador nunca roda isto com --trader CM
        return sunday.feedback(cyc, a.stage or "draft", a.trader or "WB", led)
    if a.action == "forfeit":    # decisão do Vitor: prazo perdido
        return sunday.forfeit(led, cyc, a.stage, a.trader, a.reason)
    st = sunday.cycle_status(led.read(), cyc)
    return {"cycle": cyc, "stage": st["stage"], "opened": bool(st["open"]), "final": bool(st["final"]),
            "submitted": {s: st["order"][s] for s in sunday.STAGES},
            "forfeited": {s: sorted(st["forfeits"][s]) for s in sunday.STAGES},
            "closed": {s: e.get("missing") for s, e in st["closed"].items()}}


def _d(s: str) -> date:
    return date.fromisoformat(s)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="desk.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("sessions", help="pregões de um mercado num intervalo")
    s.add_argument("--market", choices=["BR", "US"], required=True)
    s.add_argument("--start", type=_d, required=True)
    s.add_argument("--end", type=_d, required=True)

    s = sub.add_parser("sync-b3", help="baixa o COTAHIST oficial da B3 (dia, mês ou ano)")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--date", type=_d)
    g.add_argument("--month", help="AAAA-MM")
    g.add_argument("--year", type=int)

    s = sub.add_parser("sync-yahoo", help="baixa barras diárias e eventos do Yahoo")
    s.add_argument("symbols", nargs="+")
    s.add_argument("--market", choices=["BR", "US"], required=True)
    s.add_argument("--start", type=_d, required=True)
    s.add_argument("--end", type=_d)

    s = sub.add_parser("sync-cdi", help="baixa o CDI diário do BCB")
    s.add_argument("--start", type=_d, required=True)
    s.add_argument("--end", type=_d)

    s = sub.add_parser("bars", help="lê barras do cache")
    s.add_argument("symbol")
    s.add_argument("--source", choices=["b3", "yahoo"], required=True)
    s.add_argument("--start", type=_d, required=True)
    s.add_argument("--end", type=_d)

    sub.add_parser("validate", help="checagens de integridade dos dados")

    s = sub.add_parser("base-rates", help="recalcula as taxas históricas dos setups (base_rates/)")
    s.add_argument("--market", choices=["BR", "US"], required=True)
    s.add_argument("--time-stop", type=int, default=25, help="≠ 25 gera variante de estudo em base_rates/variantes/")

    s = sub.add_parser("base-rate", help="consulta uma célula de base rate para o ticket")
    s.add_argument("--market", choices=["BR", "US"], required=True)
    s.add_argument("--setup", choices=["W", "C"], required=True)
    s.add_argument("--regime", choices=["acima_MM200", "abaixo_MM200", "all"], required=True)
    s.add_argument("--tier", choices=["alto", "baixo", "all"], required=True)
    s.add_argument("--m", type=float, required=True)
    s.add_argument("--k", type=float, required=True)

    s = sub.add_parser("admission", help="avalia a admissão de um ticket (EV empírico, Seção 6)")
    s.add_argument("--market", choices=["BR", "US"], required=True)
    s.add_argument("--setup", choices=["W", "C"], required=True)
    s.add_argument("--p", type=float, required=True, help="probabilidade final do ticket (0–1)")
    s.add_argument("--rr", type=float, required=True, help="R:R do ticket")
    s.add_argument("--m", type=float, required=True, help="distância do stop em ATR")
    s.add_argument("--regime", choices=["acima_MM200", "abaixo_MM200", "all"], default="all")
    s.add_argument("--tier", choices=["alto", "baixo", "all"], default="all")

    s = sub.add_parser("ledger-init", help="abre todos os books no ledger (uma vez só)")
    s.add_argument("--start", type=_d, required=True)

    sub.add_parser("ledger-verify", help="confere a cadeia de hash do ledger")

    s = sub.add_parser("order", help="grava ordem(ns) de entrada aprovada(s) no final check (JSON: objeto ou lista)")
    s.add_argument("--file", required=True)

    s = sub.add_parser("sell", help="VENDER discricionário: executa na abertura do próximo pregão")
    s.add_argument("--book", required=True)
    s.add_argument("--pos", required=True)
    s.add_argument("--p-updated", type=float, required=True)
    s.add_argument("--reason", required=True)
    s.add_argument("--asof", type=_d, default=date.today())

    s = sub.add_parser("stop-raise", help="sobe o stop de uma posição (stops só sobem)")
    s.add_argument("--book", required=True)
    s.add_argument("--pos", required=True)
    s.add_argument("--stop", type=float, required=True)
    s.add_argument("--reason", required=True)
    s.add_argument("--asof", type=_d, default=date.today())

    s = sub.add_parser("unfreeze", help="hotfix: libera posição congelada por desdobramento suspeito (decisão do Vitor)")
    s.add_argument("--book", required=True)
    s.add_argument("--pos", required=True)
    s.add_argument("--note", required=True)
    s.add_argument("--asof", type=_d, default=date.today())

    s = sub.add_parser("kill-reset", help="libera um book após o kill switch (decisão do Vitor)")
    s.add_argument("--book", required=True)
    s.add_argument("--note", required=True)
    s.add_argument("--asof", type=_d, default=date.today())

    s = sub.add_parser("daily", help="rotina diária: sincroniza dados e processa os pregões pendentes")
    s.add_argument("--market", choices=["BR", "US", "all"], default="all")
    s.add_argument("--upto", type=_d, help="último pregão a processar (padrão: último fechado)")
    s.add_argument("--no-sync", action="store_true")

    s = sub.add_parser("benchmarks", help="benchmarks por cota, Random Book Monte Carlo e consenso × separados")
    s.add_argument("--upto", type=_d, help="último pregão (padrão: último marcado comum a todos os books do mercado)")
    s.add_argument("--sims", type=int, default=1000)
    s.add_argument("--allow-future-universe", action="store_true",
                   help="só para ensaio: usa universo posterior às datas se não houver anterior (marca lookahead)")
    s.add_argument("--no-sync", action="store_true", help="não baixa proventos/barras do universo antes")

    s = sub.add_parser("book", help="situação de um book (ou de todos)")
    s.add_argument("--book")

    s = sub.add_parser("score", help="pontuação Brier/BSS dos tickets e previsões (Seção 9); escreve reports/pontuacao_v12.md")
    s.add_argument("--ledger", help="outro ledger (ensaio); padrão: o real, só leitura")
    s.add_argument("--out", help="arquivo de saída (padrão: reports/pontuacao_v12.md)")
    s.add_argument("--no-sync", action="store_true", help="não baixa as barras dos EUA dos tickets simulados")

    s = sub.add_parser("sunday", help="ciclo de domingo (Seção 7): open, submit, carren, advance, status")
    s.add_argument("action", choices=["open", "submit", "carren", "advance", "status", "feedback", "forfeit"])
    s.add_argument("--cycle", type=_d, required=True, help="o domingo do ciclo")
    s.add_argument("--stage", choices=["draft", "critique", "update", "recritique"])
    s.add_argument("--trader", choices=["WB", "CM"])
    s.add_argument("--file", help="JSON do envio ('-' lê da entrada padrão)")
    s.add_argument("--force", action="store_true", help="fecha a etapa no prazo mesmo com envio faltando")
    s.add_argument("--reason", help="motivo do --force ou do forfeit (vai para o relatório)")
    s.add_argument("--allow-future-universe", action="store_true", help="só para ensaio (marca lookahead)")
    s.add_argument("--no-sync", action="store_true", help="não baixa o calendário de resultados dos EUA")

    s = sub.add_parser("universe", help="monta o universo elegível do mercado (Seção 4)")
    s.add_argument("--market", choices=["BR", "US"], required=True)
    s.add_argument("--asof", type=_d, help="pregão de referência (padrão: último fechado)")

    sys.stdout.reconfigure(encoding="utf-8")  # o console do Windows usa cp1252 por padrão
    a = p.parse_args(argv)

    if a.cmd == "sessions":
        out = [d.isoformat() for d in calendars.sessions(a.market, a.start, a.end)]
    elif a.cmd == "sync-b3":
        if a.date:
            out = b3_official.sync("D", a.date)
        elif a.month:
            y, m = map(int, a.month.split("-"))
            out = b3_official.sync("M", date(y, m, 1))
        else:
            out = b3_official.sync("A", a.year)
    elif a.cmd == "sync-yahoo":
        out = [yahoo.sync(sym, a.market, a.start, a.end) for sym in a.symbols]
    elif a.cmd == "sync-cdi":
        out = cdi.sync(a.start, a.end)
    elif a.cmd == "bars":
        with connect() as con:
            rows = con.execute(
                "SELECT * FROM bars WHERE source=? AND symbol=? AND date>=? AND date<=? ORDER BY date",
                (a.source, a.symbol, a.start.isoformat(), (a.end or date.today()).isoformat()),
            ).fetchall()
        out = [dict(r) for r in rows]
    elif a.cmd == "validate":
        out = validate.run_all()
    elif a.cmd == "universe":
        out = universe.run(a.market, a.asof)
    elif a.cmd == "ledger-init":
        out = engine.init_books(Ledger(), a.start)
    elif a.cmd == "ledger-verify":
        out = Ledger().verify()
    elif a.cmd == "order":
        with open(a.file, encoding="utf-8") as f:
            data = json.load(f)
        out = [engine.submit_order(Ledger(), o) for o in (data if isinstance(data, list) else [data])]
    elif a.cmd == "sell":
        out = engine.submit_sell(Ledger(), a.book, a.pos, a.p_updated, a.reason, a.asof)
    elif a.cmd == "stop-raise":
        out = engine.submit_stop_raise(Ledger(), a.book, a.pos, a.stop, a.reason, a.asof)
    elif a.cmd == "unfreeze":
        out = engine.unfreeze(Ledger(), a.book, a.pos, a.note, a.asof)
    elif a.cmd == "kill-reset":
        out = engine.kill_reset(Ledger(), a.book, a.note, a.asof)
    elif a.cmd == "daily":
        out = daily(a.market, a.upto, not a.no_sync)
    elif a.cmd == "benchmarks":
        from desk import benchmarks
        rep = benchmarks.run(upto=a.upto, sims=a.sims, allow_future_universe=a.allow_future_universe, sync=not a.no_sync)
        out = {"files": rep["files"], "consensus": rep["consensus"], "mechanical": rep["mechanical"],
               "books": {k: {"desk": v["desk"]["nav_unit"], **{n: x["nav_unit"] for n, x in v["passive"].items()},
                             "random_median": {kk: vv.get("median") for kk, vv in v["random_book"]["variants"].items()},
                             "desk_percentile": {kk: vv.get("desk_percentile") for kk, vv in v["random_book"]["variants"].items()}}
                         for k, v in rep["books"].items()}}
    elif a.cmd == "sunday":
        out = sunday_cmd(a)
    elif a.cmd == "score":
        from desk import scoring
        out = scoring.run(a.ledger, Path(a.out) if a.out else None, sync=not a.no_sync)
    elif a.cmd == "book":
        st = engine.load(Ledger())
        out = [books.summary(b) for k, b in st.books.items() if not a.book or k == a.book]
    elif a.cmd == "admission":
        out = admission.evaluate(a.market, a.setup, a.p, a.rr, a.m, a.regime, a.tier)
    elif a.cmd == "base-rates":
        out = base_rates.run(a.market, a.time_stop)
    elif a.cmd == "base-rate":
        import csv
        path = base_rates.OUT_DIR / f"base_rates_{a.market}.csv"
        with open(path, encoding="utf-8") as f:
            out = next((r for r in csv.DictReader(f)
                        if r["setup"] == a.setup and r["regime"] == a.regime and r["tier"] == a.tier
                        and float(r["m"]) == a.m and float(r["k"]) == a.k),
                       {"error": "célula não encontrada", "file": str(path)})
    else:  # pragma: no cover
        p.error("comando desconhecido")

    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
