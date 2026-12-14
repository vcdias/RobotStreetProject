"""Pontuação do v1.2 (Rulebook, Seção 9). Só leitura: lê o ledger e o cache, não grava nada no ledger.

Tickets
- Entram os tickets de trader do `cycle_final`: `ordered` e `passed` no placar oficial; `withdrawn` aparece à parte
  (a Rulebook não o pontua).
- Desfecho o_i = 1 se o alvo veio primeiro, 0 caso contrário (stop ou time stop de 25 pregões).
  - Posição aberta pelo ticket e encerrada por stop, alvo ou time stop: o desfecho do ledger.
  - VENDER antecipado, `passed`, `withdrawn` e ordem pulada: o ticket simulado até o fim (contrafactual), entrando
    na abertura do pregão de entrada, com a mesma regra das base rates (`base_rates._simulate`): no mesmo pregão,
    stop antes do alvo; abertura além do stop ou do alvo resolve na abertura.
  - Abertura fora da banda (`gap`): fica fora do Brier oficial e aparece no contrafactual, como manda a Seção 9.
- p pontuados: p pré-debate (rascunho), p_critico, p pós-debate e o ensemble (média do p pós do autor e do
  p_critico final). O p_critico conta para o trader que criticou.
- Referência do BSS: a taxa histórica da célula do ticket (`admission.evaluate` nos níveis finais, regime e tier
  do ticket), o previsor ingênuo da Seção 9.
- IC de 90% e P(BSS > 0) por bootstrap circular em blocos de 5 ciclos semanais (os desfechos de 25 pregões se
  sobrepõem por umas 5 semanas), com a mesma função do Fundamental v2.

Previsões do outlook
- Resolvidas à mão, com fonte, em `cycles/resolucoes_previsoes.json` ({"id": {"o": 0 ou 1, "fonte": "..."}}).
- BSS contra p = 0,5 (referência provisória: a Rulebook pede BSS próprio do outlook, mas não define a referência).

Fora do escopo por enquanto (Seção 9): decomposição de Murphy, ECE, regressão logística, estatísticas de trade,
ΔR das vendas discricionárias e custo de oportunidade do FAZER NADA.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from . import calendars
from .base_rates import TIME_STOP
from .config import REPO_ROOT
from .ledger import Ledger
from .store import connect

RESOLUTIONS = REPO_ROOT / "cycles" / "resolucoes_previsoes.json"
OFFICIAL = ("ordered", "passed")
BLOCK_WEEKS = 5
FUTILITY_TARGET = 120    # meta de shadow forecasts por trader para avaliação de futilidade (decisão 2026-12-08)
FUTILITY_BSS = 0.02
SOURCE = {"BR": "b3", "US": "yahoo"}
VARIANTS = ("p_pre", "p_post", "ensemble")


# ============================================================================================ leitura do ledger
def final_tickets(events: list[dict]) -> list[dict]:
    out = []
    for e in events:
        if e.get("type") == "cycle_final":
            for t in e.get("tickets", []):
                out.append(dict(t, cycle=e["cycle"]))
    return out


def predictions(events: list[dict]) -> list[dict]:
    return [dict(p, cycle=e["cycle"]) for e in events if e.get("type") == "cycle_final"
            for p in e.get("predictions", [])]


def shadow_forecasts(events: list[dict]) -> list[dict]:
    return [dict(s, cycle=e["cycle"]) for e in events if e.get("type") == "cycle_final"
            for s in e.get("shadow_forecasts", [])]


def _last_session_on_or_before(market: str, d: date) -> str:
    cur = d
    while not calendars.is_session(market, cur):
        cur -= timedelta(days=1)
    return cur.isoformat()


def auto_resolve_prediction(p: dict, con, today: date) -> dict | None:
    """Resolve automaticamente previsões estruturadas (series, op, level) pelo fechamento do último pregão
    em ou antes de `resolve_by`, só quando `resolve_by < today` e a barra do pregão esperado está no cache."""
    ser, op, lvl = p.get("series"), p.get("op"), p.get("level")
    if not (ser and op in (">", ">=", "<", "<=") and lvl is not None):
        return None
    rb = p.get("resolve_by", "")
    if not rb or rb >= today.isoformat():
        return None
    mkt = "BR" if ser in ("BOVA11", "CDI", "USDBRL") else "US"
    expected_dt = _last_session_on_or_before(mkt, date.fromisoformat(rb))
    val, dt_used = None, None
    try:
        if ser == "CDI":
            row = con.execute("SELECT date, rate_pct_day FROM cdi WHERE date<=? ORDER BY date DESC LIMIT 1", (rb,)).fetchone()
            if row and row[1] is not None and row[0] >= expected_dt:
                dt_used = row[0]
                val = ((1 + float(row[1]) / 100) ** 252 - 1) * 100
        else:
            candidates = {
                "BOVA11": [("b3", "BOVA11")],
                "SPY": [("yahoo", "SPY")],
                "^VIX": [("yahoo", "^VIX")],
                "USDBRL": [("yahoo", "USDBRL=X"), ("yahoo", "BRL=X")],
            }.get(ser, [])
            for src, sym in candidates:
                row = con.execute(
                    "SELECT date, close FROM bars WHERE source=? AND symbol=? AND date<=? ORDER BY date DESC LIMIT 1",
                    (src, sym, rb)).fetchone()
                if row and row[1] is not None and row[0] >= expected_dt:
                    dt_used, val = row[0], float(row[1])
                    break
    except Exception:
        return None
    if val is None:
        return None
    lvl_f = float(lvl)
    hit = {"<": val < lvl_f, "<=": val <= lvl_f, ">": val > lvl_f, ">=": val >= lvl_f}[op]
    return {"o": int(hit), "fonte": f"auto ({ser} em {dt_used} = {val:.4f})"}


def ledger_outcomes(events: list[dict]) -> dict[tuple[str, str] | str, dict]:
    """(book, ticket_id) → o que aconteceu com a ordem no motor (ignora books-sombra CONS-*/MEC-*).

    Também indexa por `ticket_id` quando o evento de teste omite `book`, sem deixar ordens do Consenso
    sobrescreverem o desfecho da ordem do trader (que usa o mesmo `ticket_id` em `sunday.py`)."""
    by_order, out = {}, {}
    for e in events:
        t = e.get("type")
        if t == "order" and e.get("ticket_id"):
            book = e.get("book")
            if isinstance(book, str) and book.startswith(("CONS-", "MEC-")):
                continue
            key = (book, e["ticket_id"]) if book else e["ticket_id"]
            by_order[e["order_id"]] = key
            out[key] = {"order_id": e["order_id"]}
        elif t == "skip" and e.get("order_id") in by_order:
            out[by_order[e["order_id"]]].update(skip=e.get("kind"), skip_reason=e.get("reason"))
        elif t == "entry" and e.get("order_id") in by_order:
            out[by_order[e["order_id"]]].update(pos_id=e["pos_id"], entry=e["price"], entry_date=e["date"])
    by_pos = {v["pos_id"]: k for k, v in out.items() if "pos_id" in v}
    for e in events:
        if e.get("type") == "exit" and e.get("pos_id") in by_pos:
            out[by_pos[e["pos_id"]]].update(exit=e["kind"], exit_date=e.get("date"), exit_price=e.get("price"))
    return out


def _motor_for(motor: dict, t: dict) -> dict | None:
    return motor.get((t.get("book"), t["ticket_id"])) or motor.get(t["ticket_id"])


# ============================================================================================ desfecho
def bars(con, market: str, symbol: str, start: str) -> list[tuple]:
    return [tuple(r) for r in con.execute(
        "SELECT date, open, high, low, close FROM bars WHERE source = ? AND symbol = ? AND date >= ? ORDER BY date",
        (SOURCE[market], symbol, start))]


def simulate(rows: list[tuple], entry_date: str, band, stop: float, target: float,
             time_stop: int = TIME_STOP) -> dict:
    """O ticket simulado da abertura do pregão de entrada até o fim (regra de `base_rates._simulate`).
    Devolve status `resolvido` (com o e kind), `aberto`, `sem dado` ou, se a abertura ficou fora da banda,
    `gap` com o desfecho contrafactual de quem tivesse entrado mesmo assim."""
    rows = [r for r in rows if r[0] >= entry_date]
    if not rows or rows[0][0] != entry_date:
        return {"status": "sem dado"}
    op = rows[0][1]
    gap = band is not None and not (band[0] <= op <= band[1])
    if op <= stop or op >= target:     # resolve na abertura: além do stop ou do alvo
        res = {"status": "resolvido", "o": int(op >= target), "kind": "target" if op >= target else "stop",
               "exit_date": entry_date}
        return dict(res, status="gap", counterfactual=res) if gap else res
    res = None
    for d in range(time_stop):
        if d >= len(rows):
            res = {"status": "aberto", "sessions": d}
            break
        dt, o, h, lo, c = rows[d]
        if d > 0 and o <= stop:
            res = {"status": "resolvido", "o": 0, "kind": "stop", "exit_date": dt}
        elif d > 0 and o >= target:
            res = {"status": "resolvido", "o": 1, "kind": "target", "exit_date": dt}
        elif lo <= stop:
            res = {"status": "resolvido", "o": 0, "kind": "stop", "exit_date": dt}
        elif h >= target:
            res = {"status": "resolvido", "o": 1, "kind": "target", "exit_date": dt}
        elif d == time_stop - 1:
            res = {"status": "resolvido", "o": 0, "kind": "time", "exit_date": dt}
        if res:
            break
    if gap:
        return {"status": "gap", "counterfactual": res}
    return res


def outcome(t: dict, motor: dict | None, con) -> dict:
    """Desfecho de um ticket: do ledger quando a posição fechou por stop, alvo ou time stop; senão, simulado."""
    if motor and motor.get("exit") in ("stop", "target", "time"):
        return {"status": "resolvido", "o": int(motor["exit"] == "target"), "kind": motor["exit"],
                "exit_date": motor.get("exit_date"), "fonte": "ledger"}
    if motor and "pos_id" in motor and "exit" not in motor:
        return {"status": "aberto", "fonte": "ledger"}
    sim = simulate(bars(con, t["market"], t["symbol"], t["entry_date"]), t["entry_date"], t.get("band"),
                   t["stop"], t["target"])
    why = "venda antecipada" if motor and motor.get("exit") == "sell" else (
        f"ordem pulada ({motor['skip']})" if motor and motor.get("skip") else t["status"])
    return dict(sim, fonte=f"simulado: {why}")


def reference(t: dict) -> float | None:
    """Taxa histórica da célula do ticket nos níveis finais (o previsor ingênuo da Seção 9)."""
    from .admission import evaluate
    p = t.get("p_post") if t.get("p_post") is not None else t.get("p_pre")
    try:
        r = evaluate(t["market"], t["setup"], p or 0.5, t["rr"], t["m"], t.get("regime", "all"), t.get("tier", "all"))
    except Exception:
        return None
    return (r.get("base_rate") or {}).get("p")


# ============================================================================================ placar
def _brier(items: list[tuple]) -> dict:
    from .fundamental.scoring import brier   # mesma função (e semente) do v2
    return brier(items, block=BLOCK_WEEKS)


def score(events: list[dict], con, resolutions: dict | None = None, today: date | None = None) -> dict:
    today = today or date.today()
    motor = ledger_outcomes(events)
    rows, groups, counterfactual = [], defaultdict(list), defaultdict(list)
    for t in final_tickets(events):
        out = outcome(t, _motor_for(motor, t), con)
        ref = reference(t)
        critic = "CM" if t["trader"] == "WB" else "WB"
        p_post = t.get("p_post") if t.get("p_post") is not None else t.get("p_pre")
        crit = t.get("p_critico_final") if t.get("p_critico_final") is not None else t.get("p_critico")
        row = {k: t.get(k) for k in ("ticket_id", "cycle", "trader", "market", "symbol", "status", "p_pre",
                                     "p_critico", "p_post", "p_critico_final")}
        row["p_post"] = p_post
        row["p_critico_final"] = crit
        row.update(ref=ref, **{k: out.get(k) for k in ("status", "o", "kind", "exit_date", "fonte")})
        row["status_ticket"], row["status"] = t["status"], out.get("status")
        rows.append(row)
        if t["status"] not in OFFICIAL:
            continue
        if out.get("status") == "gap" and (out.get("counterfactual") or {}).get("status") == "resolvido":
            counterfactual[(t["trader"], t["market"])].append((p_post, ref, out["counterfactual"]["o"], t["cycle"]))
        if out.get("status") != "resolvido":
            continue
        o, wk = out["o"], t["cycle"]
        for mkt_key in (t["market"], "BR+US"):
            groups[("autor", t["trader"], mkt_key, "p_pre")].append((t.get("p_pre"), ref, o, wk))
            groups[("autor", t["trader"], mkt_key, "p_post")].append((p_post, ref, o, wk))
            if crit is not None and p_post is not None:
                groups[("autor", t["trader"], mkt_key, "ensemble")].append(((p_post + crit) / 2, ref, o, wk))
            groups[("critico", critic, mkt_key, "p_critico")].append((t.get("p_critico"), ref, o, wk))
            groups[("critico", critic, mkt_key, "p_critico_final")].append((crit, ref, o, wk))
    # Shadow forecasts obrigatórios (Item 1, 2026-12-08): desfecho simulado nos níveis padrão, com BSS por mercado e BR+US
    sh_rows, sh_groups = [], defaultdict(list)
    for s in shadow_forecasts(events):
        sim = simulate(bars(con, s["market"], s["symbol"], s["entry_date"]), s["entry_date"], s.get("band"),
                       s["stop"], s["target"])
        ref = (s.get("base_rate_default") or {}).get("p")
        if ref is None:
            ref = reference({**s, "p_post": s.get("p"), "m": s.get("m", 2.0), "rr": s.get("rr", 2.0)})
        srow = {k: s.get(k) for k in ("shadow_id", "cycle", "trader", "market", "symbol", "setup", "p")}
        srow.update(ref=ref, **{k: sim.get(k) for k in ("status", "o", "kind", "exit_date")})
        sh_rows.append(srow)
        if sim.get("status") == "resolvido" and ref is not None:
            for mkt_key in (s["market"], "BR+US"):
                sh_groups[(s["trader"], mkt_key)].append((s.get("p"), ref, sim["o"], s["cycle"]))
    resolutions = resolutions or {}
    preds, pgroups = [], defaultdict(list)
    for p in predictions(events):
        r = resolutions.get(p["id"]) or auto_resolve_prediction(p, con, today) or {}
        state = "resolvida" if r.get("o") in (0, 1) else ("vencida, sem resolução" if p["resolve_by"] < today.isoformat()
                                                          else "em aberto")
        preds.append({**{k: p[k] for k in ("id", "trader", "p", "resolve_by", "cycle")}, "estado": state,
                      "o": r.get("o"), "fonte": r.get("fonte")})
        if state == "resolvida":
            pgroups[p["trader"]].append((p["p"], 0.5, r["o"], p["cycle"]))
    return {
        "today": today.isoformat(),
        "tickets": rows,
        "placar": {"|".join(k): _brier(v) for k, v in sorted(groups.items())},
        "contrafactual_gap": {"|".join(k): _brier(v) for k, v in sorted(counterfactual.items())},
        "shadow_forecasts": sh_rows,
        "placar_shadow": {"|".join(k): _brier(v) for k, v in sorted(sh_groups.items())},
        "previsoes": preds,
        "placar_previsoes": {k: _brier(v) for k, v in sorted(pgroups.items())},
    }


# ============================================================================================ relatório
NAME = {"WB": "Wharlie", "CM": "Carren"}


def _num(x, nd=3):
    return "—" if x is None else f"{x:.{nd}f}".replace(".", ",")


def _line(label: str, s: dict) -> str:
    if not s.get("n"):
        return f"| {label} | 0 | — | — | — | — | — |"
    ci = s.get("ci90")
    ci_s = f"{_num(ci[0])} a {_num(ci[1])}" if ci else "—"
    return (f"| {label} | {s['n']} | {_num(s.get('brier'))} | {_num(s.get('brier_ref'))} | {_num(s.get('bss'))} | "
            f"{ci_s} | {_num(s.get('p_bss_pos'), 2)} |")


def markdown(sc: dict) -> str:
    L = [f"# Pontuação do v1.2 em {sc['today']}", "",
         "Gerado por `desk.py score` (só leitura do ledger e do cache). Regras: Rulebook, Seção 9; detalhes em "
         "`desk/scoring.py`. Graduação pede BSS pós-debate ≥ +0,02 e P(BSS > 0) ≥ 80%, com ≥ 50 trades fechados "
         "por book.", ""]
    tk = sc["tickets"]
    official = [r for r in tk if r["status_ticket"] in OFFICIAL]
    L += ["## Tickets", "",
          f"- {len(tk)} tickets de trader no ledger: {sum(r['status_ticket'] == 'ordered' for r in tk)} executados, "
          f"{sum(r['status_ticket'] == 'passed' for r in tk)} não admitidos (`passed`), "
          f"{sum(r['status_ticket'] == 'withdrawn' for r in tk)} retirados.",
          f"- No placar oficial: {sum(r['status'] == 'resolvido' for r in official)} resolvidos, "
          f"{sum(r['status'] == 'aberto' for r in official)} em aberto, "
          f"{sum(r['status'] == 'gap' for r in official)} fora por gap, "
          f"{sum(r['status'] == 'sem dado' for r in official)} sem dado.", ""]
    L += ["| Quem | Mercado | p | N | Brier | Brier da taxa histórica | BSS | IC 90% | P(BSS > 0) |",
          "|---|---|---|---|---|---|---|---|---|"]
    if not sc["placar"]:
        L.append("| — | — | — | 0 | — | — | — | — | — |")
    for k, s in sc["placar"].items():
        role, tr, mkt, var = k.split("|")
        who = f"{NAME[tr]} ({'autor' if role == 'autor' else 'crítico'})"
        L.append(_line(f"{who} | {mkt} | {var}", s))
    if sc["contrafactual_gap"]:
        L += ["", "Contrafactual dos tickets pulados por gap (fora do oficial):", "",
              "| Quem | Mercado | p | N | Brier | Brier ref. | BSS | IC 90% | P(BSS > 0) |", "|---|---|---|---|---|---|---|---|---|"]
        for k, s in sc["contrafactual_gap"].items():
            tr, mkt = k.split("|")
            L.append(_line(f"{NAME[tr]} | {mkt} | p_post", s))
    L += ["", "| Ticket | Situação do ticket | p pré | p crítico | p pós | taxa hist. | Desfecho | Fonte |",
          "|---|---|---|---|---|---|---|---|"]
    for r in tk:
        des = r["status"] + (f": {'alvo' if r['o'] else r.get('kind')} em {r.get('exit_date')}" if r.get("o") is not None else "")
        L.append(f"| {r['ticket_id']} | {r['status_ticket']} | {_num(r.get('p_pre'), 2)} | "
                 f"{_num(r.get('p_critico_final'), 2)} | {_num(r.get('p_post'), 2)} | {_num(r.get('ref'), 3)} | "
                 f"{des} | {r.get('fonte')} |")
    sh = sc.get("shadow_forecasts") or []
    if sh or sc.get("placar_shadow"):
        L += ["", "## Shadow forecasts (calibração e corte de futilidade)", "",
              f"- {len(sh)} previsões shadow registradas: {sum(r['status'] == 'resolvido' for r in sh)} resolvidas, "
              f"{sum(r['status'] == 'aberto' for r in sh)} em aberto, "
              f"{sum(r['status'] == 'gap' for r in sh)} fora por gap, "
              f"{sum(r['status'] == 'sem dado' for r in sh)} sem dado. "
              f"Meta do portão de futilidade: {FUTILITY_TARGET} resolvidas por trader (BR+US) com BSS > +{FUTILITY_BSS:.2f}.", ""]
        for tr in ("WB", "CM"):
            agg = (sc.get("placar_shadow") or {}).get(f"{tr}|BR+US") or {}
            n_tr = agg.get("n", 0)
            bss_tr = agg.get("bss")
            if n_tr >= FUTILITY_TARGET:
                verdict = ("**REVISÃO DE FUTILIDADE DEVIDA** (BSS ≤ +0,02)" if bss_tr is None or bss_tr <= FUTILITY_BSS
                           else "acima do corte de futilidade")
                L.append(f"- Portão {NAME[tr]}: {n_tr}/{FUTILITY_TARGET} resolvidas, BSS {_num(bss_tr)} — {verdict}.")
            elif n_tr > 0:
                L.append(f"- Portão {NAME[tr]}: {n_tr}/{FUTILITY_TARGET} resolvidas — em coleta.")
        L += ["", "| Quem | Mercado | N | Brier | Brier ref. | BSS | IC 90% | P(BSS > 0) |",
              "|---|---|---|---|---|---|---|---|"]
        for k, s in (sc.get("placar_shadow") or {}).items():
            tr, mkt = k.split("|")
            L.append(_line(f"{NAME[tr]} | {mkt}", s))
        if not sc.get("placar_shadow"):
            L.append("| — | — | 0 | — | — | — | — | — |")
    pv = sc["previsoes"]
    L += ["", "## Previsões do outlook", "",
          f"Resolvidas à mão, com fonte, em `cycles/resolucoes_previsoes.json`. BSS contra p = 0,5 (referência "
          f"provisória). {sum(p['estado'] == 'resolvida' for p in pv)} resolvidas, "
          f"{sum(p['estado'].startswith('vencida') for p in pv)} vencidas sem resolução, "
          f"{sum(p['estado'] == 'em aberto' for p in pv)} em aberto.", "",
          "| Quem | N | Brier | Brier de 0,5 | BSS | IC 90% | P(BSS > 0) |", "|---|---|---|---|---|---|---|"]
    for tr, s in sc["placar_previsoes"].items():
        L.append(_line(NAME[tr], s))
    late = [p for p in pv if p["estado"].startswith("vencida")]
    if late:
        L += ["", "Vencidas sem resolução (resolver com fonte):", ""] + \
             [f"- `{p['id']}` ({NAME[p['trader']]}, p {_num(p['p'], 2)}, até {p['resolve_by']})" for p in late]
    return "\n".join(L) + "\n"


def load_resolutions(path: Path | None = None) -> dict:
    path = path or RESOLUTIONS
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    bad = [k for k, v in data.items() if not isinstance(v, dict) or v.get("o") not in (0, 1) or not v.get("fonte")]
    if bad:
        raise ValueError(f"resolução sem o (0 ou 1) ou sem fonte: {bad}")
    return data


def sync_needed(events: list[dict], upto: date) -> dict:
    """Baixa as barras dos EUA dos tickets que a pontuação simula (o v1.2 só sincroniza quem tem posição ou ordem).
    Mesma função da rotina diária (`feed.sync_for`): incremental e refaz o histórico se aparecer desdobramento.
    Na B3 o COTAHIST já traz todos os ativos."""
    from .feed import sync_for
    motor = ledger_outcomes(events)
    syms, start = set(), None
    for t in final_tickets(events):
        m = _motor_for(motor, t) or {}
        if t["market"] == "US" and m.get("exit") not in ("stop", "target", "time"):
            syms.add(t["symbol"])
            start = min(start or t["entry_date"], t["entry_date"])
    with connect() as con:
        for s in shadow_forecasts(events):
            if s.get("market") != "US" or not s.get("entry_date"):
                continue
            sim = simulate(bars(con, "US", s["symbol"], s["entry_date"]), s["entry_date"], s.get("band"),
                           s["stop"], s["target"])
            if sim.get("status") in ("resolvido", "gap"):
                continue     # já resolvido no cache: não ressincroniza para sempre
            syms.add(s["symbol"])
            start = min(start or s["entry_date"], s["entry_date"])
        # Séries macro do Yahoo (^VIX, USDBRL=X) usadas em previsões estruturadas ainda abertas/vencidas
        for p in predictions(events):
            ser = p.get("series")
            if ser in ("^VIX", "USDBRL") and p.get("resolve_by"):
                ys = "USDBRL=X" if ser == "USDBRL" else "^VIX"
                syms.add(ys)
                start = min(start or p["cycle"], p["cycle"])
    if not syms:
        return {"yahoo": [], "errors": []}
    log = sync_for("US", date.fromisoformat(start), upto, syms)
    return {"yahoo": log.get("yahoo"), "errors": log.get("errors")}


def run(ledger_path: str | None = None, out: Path | None = None, today: date | None = None,
        sync: bool = True) -> dict:
    events = (Ledger(ledger_path) if ledger_path else Ledger()).read(verify=True)
    synced = None
    if sync:
        from .universe import last_closed_session
        synced = sync_needed(events, last_closed_session("US"))
    with connect() as con:
        sc = score(events, con, load_resolutions(), today)
    out = out or REPO_ROOT / "reports" / "pontuacao_v12.md"
    out.write_text(markdown(sc), encoding="utf-8")
    return {"arquivo": str(out), "sync": synced, "tickets": len(sc["tickets"]),
            "resolvidos_oficiais": sum(1 for r in sc["tickets"] if r["status"] == "resolvido"
                                       and r["status_ticket"] in OFFICIAL),
            "previsoes_vencidas_sem_resolucao": [p["id"] for p in sc["previsoes"] if p["estado"].startswith("vencida")]}
