"""Passo curto de domingo: decisões dos autores sobre as revisões abertas pela vigilância (decisão 24, escolha 3).

Gatilhos (`watch_review`): kill criterion com aviso ou sem métrica, queda de 20% ou mais num pregão, preço justo
atingido. A queda de 25% da cota (`review` do motor) é com o Vitor, fora daqui.

Cada autor da posição decide MANTER, VENDER ou TRIM, com o `p` atualizado e o motivo (`watch_review_decision`).
No fechamento do passo (`close`), o desk junta as decisões por posição: cada autor responde pela sua parte
(fração vendida = média; VENDER = 1, TRIM = metade, MANTER = 0; quem não decidiu conta como MANTER) e grava a ordem
de venda para a abertura do pregão seguinte, no mesmo lote do `watch_review_close`.

Não é etapa cega: é a decisão do autor sobre a própria posição, como a revisão do ciclo mensal. O Wharlie decide
primeiro, como orquestrador; a Carren decide pela ponte (`carren_fund.run_reviews`).
"""
from __future__ import annotations

import json
from datetime import date, timedelta

from .. import calendars
from ..ledger import Ledger
from . import mecfund
from .blind import TRADER_NAME, sell_fraction

DECISIONS = ("MANTER", "VENDER", "TRIM")


def open_reviews(events: list[dict]) -> dict[str, dict]:
    """pos_id → {book, symbol, authors, triggers, decisions} das revisões ainda não fechadas, só de posições abertas
    e sem venda já marcada."""
    st = mecfund.replay(events)
    closed = {k for e in events if e["type"] == "watch_review_close" for k in e["keys"]}
    out: dict[str, dict] = {}
    for e in events:
        if e["type"] != "watch_review" or e["kind"] == "kill_venda" or e["key"] in closed:
            continue
        b = st.books.get(e["book"])
        p = b.positions.get(e["pos_id"]) if b else None
        if not p or p.sell_on:
            continue
        r = out.setdefault(e["pos_id"], {"pos_id": e["pos_id"], "book": e["book"], "market": b.market,
                                         "symbol": p.symbol, "authors": p.meta.get("authors", []),
                                         "tickets": p.meta.get("tickets", []), "last_close": p.last_close,
                                         "entry": p.entry, "triggers": [], "decisions": {}})
        r["triggers"].append({k: e.get(k) for k in ("key", "kind", "note", "date", "ticket_id", "criterion",
                                                    "period_end", "value")})
    # só valem as decisões sobre os gatilhos ainda abertos (uma revisão antiga da mesma posição não conta)
    for e in events:
        if e["type"] == "watch_review_decision" and e["pos_id"] in out:
            if set(e.get("keys") or []) & {t["key"] for t in out[e["pos_id"]]["triggers"]}:
                out[e["pos_id"]]["decisions"][e["trader"]] = e
    return out


def decide(lg: Ledger, trader: str, doc: dict, model: str, today: date | None = None) -> dict:
    """Decisões de um autor: {"decisions": [{"pos_id", "decision", "p_updated", "reason"}]}."""
    today = today or date.today()
    events = lg.read()
    rv = open_reviews(events)
    mine = {k: r for k, r in rv.items() if trader in r["authors"]}
    errs, out, seen = [], [], set()
    for i, d in enumerate(doc.get("decisions") or []):
        pid = d.get("pos_id")
        if pid not in mine:
            errs.append(f"decisions[{i}]: {pid} não tem revisão aberta sua")
            continue
        if pid in seen:
            errs.append(f"decisions[{i}]: decisão repetida sobre {pid}")
            continue
        seen.add(pid)
        if trader in mine[pid]["decisions"]:
            errs.append(f"{pid}: você já decidiu esta revisão")
            continue
        if d.get("decision") not in DECISIONS:
            errs.append(f"{pid}.decision: MANTER, VENDER ou TRIM")
        try:
            pu = float(d.get("p_updated"))
            if not 0.01 <= pu <= 0.99:
                raise ValueError
        except (TypeError, ValueError):
            errs.append(f"{pid}.p_updated: entre 0,01 e 0,99")
            pu = None
        if not str(d.get("reason") or "").strip():
            errs.append(f"{pid}.reason: obrigatório")
        out.append({"type": "watch_review_decision", "date": today.isoformat(), "pos_id": pid, "trader": trader,
                    "keys": [t["key"] for t in mine[pid]["triggers"]], "decision": d.get("decision"),
                    "p_updated": pu, "reason": d.get("reason"), "model": model})
    for pid in set(mine) - {d.get("pos_id") for d in doc.get("decisions") or []} - \
            {k for k, r in mine.items() if trader in r["decisions"]}:
        errs.append(f"falta a decisão sobre {pid}")
    if errs:
        return {"ok": False, "trader": trader, "errors": errs}
    if out:
        lg.append_batch(out, expect_last_seq=events[-1]["seq"] if events else 0)
    return {"ok": True, "trader": trader, "decisions": len(out)}


def close(lg: Ledger, today: date | None = None, force: bool = False, reason: str | None = None) -> dict:
    """Fecha o passo: junta as decisões de cada posição e grava as vendas para a abertura do pregão seguinte. Com
    decisão faltando, só fecha com `force` e o motivo (o autor ausente conta como MANTER)."""
    today = today or date.today()
    events = lg.read()
    rv = open_reviews(events)
    lacking = {pid: [a for a in r["authors"] if a not in r["decisions"]] for pid, r in rv.items()}
    lacking = {k: v for k, v in lacking.items() if v}
    if lacking and not (force and reason):
        return {"ok": False, "missing": lacking, "errors": ["decisão faltando: rode `close --force --reason \"...\"`"]}
    batch = []
    for pid, r in rv.items():
        decs = {t: d["decision"] for t, d in r["decisions"].items()}
        frac = sell_fraction(decs, r["authors"])
        nxt = calendars.next_session(r["market"], today + timedelta(days=1), include_today=True).isoformat()
        missing = [a for a in r["authors"] if a not in decs]
        out = [a for a in r["authors"] if decs.get(a) == "VENDER"] if 0 < frac < 1 else []
        if frac > 0:
            batch.append({"type": "sell_order", "book": r["book"], "date": today.isoformat(), "pos_id": pid,
                          "exec_date": nxt, "kind": "revisao", "fraction": frac, "by": sorted(decs),
                          **({"exit_authors": out} if out else {}),
                          "reason": " | ".join(f"{t}: {decs[t]} ({r['decisions'][t].get('reason')})" for t in sorted(decs))})
        batch.append({"type": "watch_review_close", "date": today.isoformat(), "pos_id": pid, "book": r["book"],
                      "keys": [t["key"] for t in r["triggers"]], "decisions": decs, "fraction": frac,
                      "exec_date": nxt if frac > 0 else None,
                      "missing": missing, **({"note": "autor sem decisão conta como MANTER", "forced_reason": reason}
                                             if missing else {})})
    if batch:
        lg.append_batch(batch, expect_last_seq=events[-1]["seq"] if events else 0)
    return {"ok": True, "closed": len(rv), "sells": sum(1 for e in batch if e["type"] == "sell_order"),
            "missing": {e["pos_id"]: e["missing"] for e in batch if e["type"] == "watch_review_close" and e["missing"]}}


def markdown(rv: dict[str, dict], trader: str | None = None) -> str:
    L = ["# Revisões abertas", ""]
    items = [r for r in rv.values() if trader is None or trader in r["authors"]]
    if not items:
        return "\n".join(L + ["Nenhuma."]) + "\n"
    for r in items:
        L += [f"## {r['pos_id']} ({r['symbol']}, {r['book']}; autores: {', '.join(TRADER_NAME[a] for a in r['authors'])})", "",
              f"- Entrada {r['entry']}, último fechamento {r['last_close']}. Tickets: {', '.join(r['tickets'])}."]
        L += [f"- Gatilho ({t['kind']}, {t['date']}): {t['note']}"
              + (f" Trimestre {t['period_end']}, valor {t['value']}." if t.get("period_end") else "") for t in r["triggers"]]
        L += [f"- Já decidiu: {TRADER_NAME[t]}" for t in r["decisions"]]
        L.append("")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    import argparse
    import sys
    from pathlib import Path
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m desk.fundamental.reviews", description="Passo de revisões de domingo")
    ap.add_argument("--ledger", default=str(mecfund.LEDGER_PATH))
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pending")
    d = sub.add_parser("decide", help="decisões do Wharlie (arquivo JSON)")
    d.add_argument("file")
    d.add_argument("--model", default="claude-opus-5-5")
    sub.add_parser("carren")
    c = sub.add_parser("close")
    c.add_argument("--force", action="store_true")
    c.add_argument("--reason")
    args = ap.parse_args(argv)
    lg = Ledger(args.ledger)
    if args.cmd == "pending":
        print(markdown(open_reviews(lg.read())))
        return 0
    if args.cmd == "decide":
        res = decide(lg, "WB", json.loads(Path(args.file).read_text(encoding="utf-8")), args.model)
    elif args.cmd == "carren":
        from . import carren_fund
        res = carren_fund.run_reviews(lg)
    else:
        res = close(lg, force=args.force, reason=args.reason)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if res.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
