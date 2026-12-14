"""Vigilância diária de balanços e gatilhos de revisão dos books FUND (desenho aprovado, decisão 24, Seção 6).

Roda na rotina das 22h30, depois do `mecfund daily` do mercado. Tudo o que decide vem do ledger:
- posições abertas dos books FUND (com os tickets de origem no `meta`);
- tickets do ciclo mensal (revelados no `monthly_reveal` do rascunho; situação final no `monthly_final`).

Para cada ativo vigiado, carrega os balanços (SEC companyfacts; CVM ITR/DFP do ano) e olha o último trimestre:
1. **Trimestre novo** (publicado depois da entrada e ainda não visto): `watch_filing`.
2. **Kill criteria** das posições abertas, sobre os últimos `consecutive_quarters` trimestres (o mais recente tem de
   ser novo). Disparo com dado limpo: `sell_order` (kind "kill") para a abertura do pregão seguinte. Disparo com aviso
   que afeta a métrica (facts.REVIEW_TRIGGERS), ou métrica indisponível no trimestre: `watch_review` obrigatória.
3. **Marcos** de todo ticket não retirado (admitido ou não; são pontuados na calibração): o primeiro trimestre com fim
   depois do último trimestre do dossiê (`entry_period_end`; no ciclo de janeiro, o 4T) decide (`watch_milestone`, 1 ou 0). Métrica indisponível nesse trimestre, ou nenhum trimestre
   novo em 150 dias da entrada: marco anulado.
4. **Revisões extraordinárias** (escolha 3), lidas das marcações do motor, sem rede: queda de 20% ou mais num pregão
   e preço justo do ticket atingido. A queda de 25% da cota já é evento do motor (`review`).

As revisões (`watch_review`) entram no passo curto da sessão de domingo seguinte, com decisão do autor
(MANTER / VENDER / TRIM e p atualizado). Cada gatilho é gravado uma vez só.
"""
from __future__ import annotations

import json
import math
from datetime import date, timedelta

from .. import calendars
from ..ledger import Ledger
from . import facts, mecfund

MILESTONE_DAYS = 150
DROP = 0.20
OPS = {"<": lambda a, b: a < b, ">": lambda a, b: a > b, "<=": lambda a, b: a <= b, ">=": lambda a, b: a >= b}


def _today() -> str:
    return date.today().isoformat()


def holds(pred: dict, m: dict | None) -> bool | None:
    """Predicado sobre as métricas de um trimestre. None se a métrica não existe no trimestre."""
    if not m or m.get(pred["metric"]) is None:
        return None
    return OPS[pred["op"]](float(m[pred["metric"]]), float(pred["value"]))


# ================================================================================================ o que vigiar
def tickets(events: list[dict]) -> dict[str, dict]:
    """ticket_id → ticket do rascunho, com a data de entrada do ciclo e a situação final (só ciclos encerrados)."""
    entry = {e["cycle"]: e["entry_date"] for e in events if e["type"] == "monthly_open"}
    finals = {e["cycle"]: {r["ticket_id"]: r for r in e["tickets"]} for e in events if e["type"] == "monthly_final"}
    out = {}
    for e in events:
        if e["type"] != "monthly_reveal" or e["stage"] != "draft" or e["cycle"] not in finals:
            continue
        for t in e["doc"].get("tickets", []):
            f = finals[e["cycle"]].get(t["ticket_id"], {})
            out[t["ticket_id"]] = {**t, "entry_date": entry[e["cycle"]][t["market"]], "action": f.get("action"),
                                   "admissible": f.get("admissible")}
    return out


def _seen(events: list[dict], kind: str) -> set:
    keys = set()
    for e in events:
        if e["type"] == "watch_filing" and kind == "filing":
            keys.add((e["market"], e["symbol"], e["period_end"]))
        elif e["type"] == "watch_milestone" and kind == "milestone":
            keys.add((e["ticket_id"], e["index"]))
        elif e["type"] == "watch_review" and kind == "review":
            keys.add(e["key"])
    return keys


def watchlist(events: list[dict], market: str) -> tuple[list, dict[str, dict]]:
    st = mecfund.replay(events)
    pos = [(b, p) for b in st.books.values() if b.kind == "fund" and b.market == market for p in b.positions.values()]
    tks = {k: t for k, t in tickets(events).items() if t["market"] == market and t.get("action") != "withdraw"}
    return pos, tks


# ================================================================================================ balanços
def load_fs(market: str, symbols: list[str], today: date) -> dict:
    if not symbols:
        return {}
    if market == "US":
        from . import edgar
        out = {}
        for s in symbols:
            try:
                out[s] = edgar.load(s)
            except Exception as e:  # noqa: BLE001 — o ativo fica sem leitura hoje; tenta de novo amanhã
                out[s] = e
        return out
    from . import cvm
    try:
        return cvm.load(symbols, today)
    except Exception as e:  # noqa: BLE001
        return {s: e for s in symbols}


def check(lg: Ledger, market: str, today: date | None = None, fs_loader=load_fs) -> dict:
    """Uma rodada da vigilância de um mercado. Grava os eventos num lote e devolve o resumo."""
    today = today or date.today()
    events = lg.read()
    st = mecfund.replay(events)
    pos, tks = watchlist(events, market)
    seen_f, seen_m, seen_r = _seen(events, "filing"), _seen(events, "milestone"), _seen(events, "review")
    out_ev: list[dict] = []
    nxt = calendars.next_session(market, today + timedelta(days=1), include_today=True).isoformat()

    def review(key, book, pos_id, kind, note, **x):
        if key in seen_r:
            return
        seen_r.add(key)
        out_ev.append({"type": "watch_review", "date": today.isoformat(), "key": key, "book": book, "pos_id": pos_id,
                       "kind": kind, "note": note, **x})

    # --- revisões extraordinárias pelas marcações do motor (sem rede)
    marks = {}
    for e in events:
        if e["type"] == "mark" and e.get("book") in {b.book for b, _ in pos}:
            marks.setdefault(e["book"], []).append(e)
    # desdobramento atrasado (late) é gravado no pregão em que foi publicado; a queda aparece na data dele
    splits = {(e["pos_id"], e.get("split_date", e["date"])) for e in events if e["type"] == "split"}
    for b, p in pos:
        ms = [(m["date"], m["closes"][p.pos_id]) for m in marks.get(b.book, []) if m["closes"].get(p.pos_id)]
        seq = [(p.entry_date + "|entrada", p.entry * math.prod(r for d, r in p.splits))] + ms
        for (_, prev), (d, last) in zip(seq, seq[1:]):
            if prev and last and last <= (1 - DROP) * prev and (p.pos_id, d) not in splits:
                review(f"{p.pos_id}|queda|{d}", b.book, p.pos_id, "queda_20",
                       f"caiu {1 - last / prev:.0%} no pregão de {d}", close=last, prev_close=prev)
        adj = math.prod(r for d, r in p.splits)      # preço justo do ticket está na base de ações da entrada
        for tid in p.meta.get("tickets", []):
            fv = (tks.get(tid) or {}).get("fair_value") or {}
            if fv.get("per_share") and p.last_close and p.last_close >= float(fv["per_share"]) / adj:
                review(f"{p.pos_id}|alvo|{tid}", b.book, p.pos_id, "alvo",
                       f"fechamento {p.last_close} atingiu o preço justo {fv['per_share']} do ticket {tid}", ticket_id=tid)
    # --- balanços
    open_ms = {t["symbol"] for tid, t in tks.items()
               if any((tid, i) not in seen_m for i in range(len(t.get("milestones", []))))}
    syms = sorted({p.symbol for _, p in pos} | open_ms)
    fss = fs_loader(market, syms, today)
    errors = {s: f"{type(v).__name__}: {str(v)[:120]}" for s, v in fss.items() if isinstance(v, Exception)}
    latest, hist = {}, {}
    for s, fs in fss.items():
        if isinstance(fs, Exception):
            continue
        latest[s] = fs.latest(today)
        hist[s] = fs.history(today, 4)
    for s, m in latest.items():
        if not m:
            continue
        ks = m.get("known_since")
        key = (market, s, m["period_end"])
        first_entry = min([p.entry_date for _, p in pos if p.symbol == s] +
                          [t["entry_date"] for t in tks.values() if t["symbol"] == s] or [today.isoformat()])
        if key not in seen_f and ks and ks > first_entry:
            seen_f.add(key)
            out_ev.append({"type": "watch_filing", "date": today.isoformat(), "market": market, "symbol": s,
                           "period_end": m["period_end"], "known_since": ks, "flags": m.get("flags", [])})
    # kill criteria das posições abertas. Posição de dois autores: cada um responde pela sua parte, então o kill
    # limpo do ticket de um autor vende a parte dele (e ele deixa de ser autor do resto)
    for b, p in pos:
        m = latest.get(p.symbol)
        if not m or not m.get("known_since") or m["known_since"] <= p.entry_date or p.sell_on:
            continue
        authors = list(p.meta.get("authors") or [])
        killed: dict[str, str] = {}
        for tid in p.meta.get("tickets", []):
            author = (tks.get(tid) or {}).get("trader")     # do ticket revelado, não do formato do id
            if authors and author not in authors:
                continue                      # autor que já saiu da posição: os kill criteria dele não valem mais
            for j, k in enumerate((tks.get(tid) or {}).get("kill_criteria", [])):
                n = int(k.get("consecutive_quarters", 1))
                window = hist.get(p.symbol, [])[-n:]
                res = [holds(k, q) for q in window]
                key = f"{p.pos_id}|kill|{tid}|{j}|{m['period_end']}"
                if len(window) < n:
                    continue
                info = {"period_end": m["period_end"], "value": m.get(k["metric"])}
                if None in res[-1:]:
                    review(key, b.book, p.pos_id, "kill_sem_metrica",
                           f"{k['metric']} indisponível no trimestre {m['period_end']}: o kill criterion não pode ser avaliado",
                           ticket_id=tid, criterion=k, flags=m.get("flags", []), **info)
                    continue
                if not all(r is True for r in res):
                    continue
                flags = sorted({f for q in window for f in (q.get("flags") or [])})   # aviso em qualquer trimestre
                if facts.kill_action(k["metric"], flags) == "REVISAR":
                    review(key, b.book, p.pos_id, "kill_aviso",
                           f"kill criterion {k['metric']} {k['op']} {k['value']} disparou com aviso no dado "
                           f"({k['metric']} = {m.get(k['metric'])} em {m['period_end']})",
                           ticket_id=tid, criterion=k, flags=flags, **info)
                elif key not in seen_r:
                    seen_r.add(key)
                    killed.setdefault(author or tid, f"{k['metric']} {k['op']} {k['value']} ({n} trimestre(s) até "
                                                     f"{m['period_end']}, valor {m.get(k['metric'])}) do ticket {tid}")
                    out_ev.append({"type": "watch_review", "date": today.isoformat(), "key": key, "book": b.book,
                                   "pos_id": p.pos_id, "kind": "kill_venda", "ticket_id": tid, "criterion": k,
                                   "note": "venda por kill criterion com dado limpo (registro; sem decisão do autor)",
                                   **info})
                    break
        if killed:
            out = [a for a in authors if a in killed]
            frac = round(len(out) / len(authors), 4) if authors and out else 1.0
            out_ev.append({"type": "sell_order", "book": b.book, "date": today.isoformat(), "pos_id": p.pos_id,
                           "exec_date": nxt, "kind": "kill", "fraction": frac, "by": "desk",
                           **({"exit_authors": out} if frac < 1 else {}),
                           "reason": "kill criterion " + " | ".join(killed.values())})
            p.sell_on = [nxt, frac, "kill"]   # uma venda por posição nesta rodada
    # marcos de todos os tickets não retirados
    for tid, t in tks.items():
        for i, ms in enumerate(t.get("milestones", [])):
            if (tid, i) in seen_m:
                continue
            after = t.get("entry_period_end") or t["entry_date"]
            hs = [q for q in hist.get(t["symbol"], [])
                  if q["period_end"] > after and (q.get("known_since") or "9999") > t["entry_date"]]
            if hs:
                q = hs[0]
                r = holds(ms, q)
                out_ev.append({"type": "watch_milestone", "date": today.isoformat(), "ticket_id": tid, "index": i,
                               "period_end": q["period_end"], "value": q.get(ms["metric"]),
                               "outcome": None if r is None else int(r),
                               "status": "anulado" if r is None else "resolvido",
                               **({"note": f"{ms['metric']} indisponível no trimestre"} if r is None else {})})
                seen_m.add((tid, i))
            elif today > date.fromisoformat(t["entry_date"]) + timedelta(days=MILESTONE_DAYS) and t["symbol"] not in errors:
                out_ev.append({"type": "watch_milestone", "date": today.isoformat(), "ticket_id": tid, "index": i,
                               "period_end": None, "value": None, "outcome": None, "status": "anulado",
                               "note": f"nenhum trimestre novo em {MILESTONE_DAYS} dias da entrada"})
                seen_m.add((tid, i))
    if out_ev:
        lg.append_batch(out_ev, expect_last_seq=events[-1]["seq"] if events else 0)
    return {"market": market, "date": today.isoformat(), "positions": len(pos), "tickets": len(tks),
            "symbols": len(syms), "events": {t: sum(1 for e in out_ev if e["type"] == t) for t in
                                             ("watch_filing", "sell_order", "watch_review", "watch_milestone")},
            "errors": errors}


def pending_reviews(events: list[dict]) -> list[dict]:
    """Gatilhos que ainda pedem decisão do autor (o passo de domingo, `reviews.close`, fecha cada um)."""
    done = {k for e in events if e["type"] == "watch_review_close" for k in e["keys"]}
    return [e for e in events if e["type"] == "watch_review" and e["kind"] != "kill_venda" and e["key"] not in done]


def main(argv=None) -> int:
    import argparse
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m desk.fundamental.watch", description="Vigilância de balanços dos books FUND")
    ap.add_argument("--ledger", default=str(mecfund.LEDGER_PATH))
    ap.add_argument("market", choices=("BR", "US"))
    args = ap.parse_args(argv)
    res = check(Ledger(args.ledger), args.market)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
