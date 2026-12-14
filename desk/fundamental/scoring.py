"""Pontuação dos traders do Fundamental v2 (decisão 24, Seção 7 do desenho).

1. Desfechos (`resolve`): para cada ticket de um ciclo encerrado, admitido ou não, o desfecho de 6 meses (126
   pregões) e de 12 meses (252) pela mesma função das base rates (`baserates.outcome`): retorno total do ativo contra
   BOVA11 ou SPY desde a abertura do pregão de entrada do ciclo, buy-and-hold contrafactual, sucesso se o excesso for
   ≥ 5 p.p. Cada desfecho é gravado uma vez no ledger (`score_outcome`), quando o horizonte fecha.
2. Placar (`score`), só leitura, recalculado do ledger a cada vez:
   - tickets: Brier e BSS por trader e mercado (p do rascunho e p depois do update), do crítico (p_critico) e do
     consenso (p_cons); referência = a base rate do ticket (p12 ou p6 do pool do ticket; fora do pacote, o mais alto entre o pool do autor e o universo, decisão 26);
   - ticket retirado no update: conta só o p do rascunho e o do crítico (o p_post e o p_cons não existem);
   - marcos (`watch_milestone` resolvidos; decisão 29), por tipo:
     * padronizados (`kind == "standard"`, montados pelo desk do dossiê: "a métrica TTM no próximo balanço passa da
       de hoje"): p do autor e p do crítico contra a referência FIXA `STD_MILESTONE_BASE_RATE` = 0,50 (passeio
       aleatório sem tendência na variação trimestral; sem nada ex-post). É o portão intermediário da calibração;
     * variante (`kind == "variant"`, o marco livre da variant perception): BSS relativo, o autor contra o
       p_critico e o crítico contra o p do autor (sem p_critico, o marco fica fora);
     * legado (marco sem `kind`, do formato anterior à decisão 29): a frequência observada dos marcos legados
       resolvidos no mesmo mercado, como antes;
     consolidação bimestral por tipo;
   - objeções: o p às cegas do crítico sobre a posição aberta do outro, contra o desfecho de 12 meses do ticket
     que abriu a posição; referência = a base rate desse ticket;
   - IC de 90% e P(BSS > 0) por bootstrap circular em blocos de meses de entrada (semente fixa), como na graduação;
   - cada linha sai por mercado (BR, US) e agregada (`BR+US`, decisão 29), para mostrar o poder estatístico somando
     os dois mercados.

O critério de graduação (BSS ≥ +0,02, P(BSS > 0) ≥ 80%, ≥ 25 desfechos por trader e mercado, ≥ 24 meses e, pela
decisão 26, BSS como crítico ≥ 0 no mesmo mercado) só é avaliado no relatório; nada aqui muda book ou ordem. A
linha BR+US mostra o mesmo critério com ≥ 50 desfechos somando os mercados, como leitura agregada (decisão 29).
"""
from __future__ import annotations

import json
import random
from bisect import bisect_left
from collections import defaultdict
from datetime import date

from ..ledger import Ledger
from . import baserates, mecfund
from .blind import OTHER, TRADER_NAME

HORIZONS = {"12m": baserates.HORIZON, "6m": baserates.HORIZON_6}
RECORD = ("ok", "salto_sem_evento")      # desfechos definitivos; os outros são falta de dado e esperam
BOOT_REPS, BOOT_SEED = 2000, 20270103
BOOT_BLOCK = {"12m": 12, "6m": 6, "marco": 3}   # meses de entrada por bloco: desfechos de 12 meses se sobrepõem por 11
GRAD = {"bss": 0.02, "p_pos": 0.80, "n": 25, "months": 24, "critic_bss": 0.0}
AGG = "BR+US"                     # linha agregada dos dois mercados (decisão 29)
GRAD_AGG_N = 2 * GRAD["n"]        # a leitura agregada pede o dobro de desfechos
# Decisão 29: referência fixa dos marcos padronizados ("a métrica TTM no próximo balanço > a de hoje"). Sob passeio
# aleatório sem tendência da variação trimestral, a chance de subir é 1/2; não usa nada observado depois (ex-post).
STD_MILESTONE_BASE_RATE = 0.50
MILESTONE_GATE_BSS = GRAD["bss"]  # sinal precoce / portão intermediário: BSS dos marcos padronizados ≥ +0,02


# ================================================================================================ desfechos
def final_tickets(events: list[dict]) -> dict[str, dict]:
    """ticket_id → registro do `monthly_final`, com o ciclo e a data de entrada do mercado do ticket."""
    entry = {e["cycle"]: e["entry_date"] for e in events if e["type"] == "monthly_open"}
    out = {}
    for e in events:
        if e["type"] == "monthly_final":
            for r in e["tickets"]:
                out[r["ticket_id"]] = {**r, "cycle": e["cycle"], "entry_date": entry[e["cycle"]][r["market"]]}
    return out


def _series(con, market: str, symbol: str):
    if market == "BR":
        return baserates.b3_series(con, symbol, baserates.successors(symbol, None))
    return baserates.us_series(con, symbol)


def resolve(lg: Ledger, today: date, con, skip: set[str] = frozenset()) -> dict:
    """Grava os desfechos cujo horizonte fechou até `today`. `con`: conexão com as tabelas bars e events (a do
    `mecfund.live_feed()`, que junta a B3 do v1.2 e o banco próprio)."""
    events = lg.read()
    done = {(e["ticket_id"], e["horizon"]) for e in events if e["type"] == "score_outcome"}
    tks = final_tickets(events)
    cache: dict[tuple, object] = {}

    def series(m, s):
        if (m, s) not in cache:
            cache[(m, s)] = _series(con, m, s)
        return cache[(m, s)]

    out_ev, pending, errors = [], 0, {}
    # objeções: desfecho próprio de 12 meses a partir da entrada do ciclo da objeção
    for e in events:
        if e["type"] != "monthly_final":
            continue
        for ob in e.get("objections", []):
            if ob.get("entry_date") and ob.get("symbol"):
                key = f"obj|{e['cycle']}|{ob['pos_id']}|{ob['critic']}"
                tks[key] = {"market": ob["market"], "symbol": ob["symbol"], "entry_date": ob["entry_date"],
                            "only": ("12m",)}
    for tid, t in sorted(tks.items()):
        m = t["market"]
        if t["symbol"] in skip:
            errors[t["symbol"]] = "sync do Yahoo falhou hoje: desfecho não gravado"
            pending += 1
            continue
        bench = series(m, baserates.BENCH[m])
        for h, n in HORIZONS.items():
            if h not in t.get("only", HORIZONS) or (tid, h) in done:
                continue
            if bench is None:
                errors[baserates.BENCH[m]] = "sem série do índice"
                pending += 1
                continue
            sessions = bench.dates
            i0 = bisect_left(sessions, t["entry_date"])
            if i0 + n - 1 >= len(sessions) or sessions[i0 + n - 1] > today.isoformat():
                pending += 1
                continue
            s = series(m, t["symbol"])
            if s is None:
                errors[t["symbol"]] = "sem série do ativo"
                pending += 1
                continue
            o = baserates.outcome(s, bench, sessions, i0, n)
            if not o or o["status"] not in RECORD:
                errors[t["symbol"]] = (o or {}).get("status", "sem desfecho")
                pending += 1
                continue
            out_ev.append({"type": "score_outcome", "date": today.isoformat(), "ticket_id": tid, "horizon": h,
                           "market": m, "symbol": t["symbol"], "bench": baserates.BENCH[m],
                           **{k: (round(v, 6) if isinstance(v, float) else v) for k, v in o.items()},
                           **({"notes": s.notes} if s.notes else {})})
    if out_ev:
        lg.append_batch(out_ev, expect_last_seq=events[-1]["seq"] if events else 0)
    return {"date": today.isoformat(), "recorded": len(out_ev), "pending": pending, "errors": errors}


# ================================================================================================ placar
CI_NOTE = "IC indisponível (k < 2×bloco)"


def brier(items: list[tuple], block: int = 12) -> dict:
    """items: (p, ref, o, mês). Brier do p e da referência, BSS, IC de 90% e P(BSS > 0) por bootstrap em blocos de
    meses de entrada.

    Com menos de 2 blocos de períodos distintos (k < 2 × bloco), o bootstrap circular reamostra sempre a mesma série
    inteira (o bloco cobre tudo) e o IC colapsa num ponto, com P(BSS > 0) de 0 ou 1 sem informação. Nesse caso
    `ci90` e `p_bss_pos` saem None, com `ci_note`, em vez de um intervalo falso."""
    items = [x for x in items if x[0] is not None and x[2] is not None]
    if not items:
        return {"n": 0}
    b = sum((p - o) ** 2 for p, _, o, _ in items) / len(items)
    r = sum((q - o) ** 2 for _, q, o, _ in items) / len(items)
    res = {"n": len(items), "brier": round(b, 4), "brier_ref": round(r, 4),
           "bss": round(1 - b / r, 4) if r > 0 else None, "hit_rate": round(sum(x[2] for x in items) / len(items), 4),
           "mean_p": round(sum(x[0] for x in items) / len(items), 4)}
    months = sorted({x[3] for x in items})
    res["months"] = len(months)
    if r > 0 and len(months) < 2 * block:
        res.update(ci90=None, p_bss_pos=None, ci_note=CI_NOTE)
    elif r > 0:
        by = defaultdict(lambda: [0.0, 0.0])
        for p, q, o, mo in items:
            by[mo][0] += (p - o) ** 2
            by[mo][1] += (q - o) ** 2
        cells = [by[mo] for mo in months]
        rng, k, bss = random.Random(BOOT_SEED), len(cells), []
        for _ in range(BOOT_REPS):
            smp = []
            while len(smp) < k:
                st = rng.randrange(k)
                smp += [cells[(st + j) % k] for j in range(min(block, k))]
            sb, sr = sum(c[0] for c in smp[:k]), sum(c[1] for c in smp[:k])
            bss.append(1 - sb / sr if sr > 0 else 0.0)
        bss.sort()
        res["ci90"] = [round(bss[int(0.05 * BOOT_REPS)], 4), round(bss[int(0.95 * BOOT_REPS) - 1], 4)]
        res["p_bss_pos"] = round(sum(1 for x in bss if x > 0) / BOOT_REPS, 4)
    return res


def _position_tickets(events: list[dict]) -> dict[str, list[str]]:
    st = mecfund.replay(events)
    out = {}
    for b in st.books.values():
        for p in b.positions.values():
            out[p.pos_id] = p.meta.get("tickets", [])
        for c in b.closed:
            out.setdefault(c["pos_id"], (c.get("meta") or {}).get("tickets", []))
    return out


def milestone_kind(m: dict) -> str:
    """'standard', 'variant' ou 'legacy' (marco sem `kind`, do formato anterior à decisão 29)."""
    k = m.get("kind")
    return k if k in ("standard", "variant") else "legacy"


def _bimester(d: str) -> str:
    y, m = d[:4], int(d[5:7])
    return f"{y}-B{(m + 1) // 2}"


def score(events: list[dict]) -> dict:
    tks = final_tickets(events)
    outc_all = {(e["ticket_id"], e["horizon"]): e for e in events if e["type"] == "score_outcome" and e["status"] == "ok"}
    outc = {k: v for k, v in outc_all.items() if k[0] in tks}
    groups: dict[tuple, list] = defaultdict(list)
    for tid, t in tks.items():
        mo, br, m, a = t["entry_date"][:7], t["base_rate"], t["market"], t["trader"]
        live = t["action"] != "withdraw"
        for h, sfx in (("12m", ""), ("6m", "6")):
            o = outc.get((tid, h))
            if not o:
                continue
            ref = br["p12"] if h == "12m" else br["p6"]
            row = lambda k: (t[k], ref, o["o"], mo)          # noqa: E731
            for mk in (m, AGG):
                groups[("autor_rascunho", h, a, mk)].append(row(f"p{sfx}_pre"))
                if not t.get("critic_missing"):      # crítico ausente: o p_critico é a base rate, não dele
                    groups[("critico", h, OTHER[a], mk)].append(row(f"p{sfx}_critico"))
                if live:
                    groups[("autor_final", h, a, mk)].append(row(f"p{sfx}_post"))
                    groups[("consenso", h, "desk", mk)].append(row(f"p{sfx}_cons"))
    # marcos (decisão 29): padronizados contra 0,50 fixo; variante autor × crítico; legado contra a frequência
    ms = [(e, tks[e["ticket_id"]], tks[e["ticket_id"]]["milestones"][e["index"]])
          for e in events if e["type"] == "watch_milestone" and e["status"] == "resolvido" and e["ticket_id"] in tks]
    legacy = [(e, t) for e, t, m_ in ms if milestone_kind(m_) == "legacy"]
    freq = {}
    for mk in ("BR", "US", AGG):
        xs = [e["outcome"] for e, t in legacy if mk in (t["market"], AGG)]
        freq[mk] = sum(xs) / len(xs) if xs else None
    bimesters: dict[tuple, list] = defaultdict(list)
    for e, t, m_ in ms:
        kind, a, mo, o = milestone_kind(m_), t["trader"], t["entry_date"][:7], e["outcome"]
        p, pc = m_.get("p"), m_.get("p_critico")
        for mk in (t["market"], AGG):
            if kind == "standard":
                groups[("marco_padrao_autor", "marco", a, mk)].append((p, STD_MILESTONE_BASE_RATE, o, mo))
                groups[("marco_padrao_critico", "marco", OTHER[a], mk)].append((pc, STD_MILESTONE_BASE_RATE, o, mo))
            elif kind == "variant":
                if p is None or pc is None:      # sem o p do outro não há referência: fica fora
                    continue
                groups[("marco_variante_autor", "marco", a, mk)].append((p, pc, o, mo))
                groups[("marco_variante_critico", "marco", OTHER[a], mk)].append((pc, p, o, mo))
            else:
                groups[("marco_autor", "marco", a, mk)].append((p, freq[mk], o, mo))
                groups[("marco_critico", "marco", OTHER[a], mk)].append((pc, freq[mk], o, mo))
        ref = {"standard": STD_MILESTONE_BASE_RATE, "variant": pc, "legacy": freq[AGG]}[kind]
        if ref is not None:
            bimesters[(_bimester(e["date"]), a, kind)].append((p, ref, o, mo))
    # objeções: p às cegas do crítico contra o desfecho de 12 meses a partir da entrada do ciclo da objeção
    obj_rows = []
    for e in events:
        if e["type"] != "monthly_final":
            continue
        for ob in e.get("objections", []):
            o = outc_all.get((f"obj|{e['cycle']}|{ob['pos_id']}|{ob['critic']}", "12m"))
            if not o or ob.get("base_rate_p12") is None:
                continue
            for mk in (ob["market"], AGG):
                groups[("objecao", "12m", ob["critic"], mk)].append((ob["p"], ob["base_rate_p12"], o["o"], e["cycle"][:7]))
            obj_rows.append({"cycle": e["cycle"], "pos_id": ob["pos_id"], "critic": ob["critic"], "p": ob["p"], "o": o["o"]})
    table = [{"kind": k[0], "horizon": k[1], "who": k[2], "market": k[3], **brier(v, BOOT_BLOCK[k[1]])}
             for k, v in sorted(groups.items())]
    table = [r for r in table if r.get("n")]       # grupo só com p ausente (crítico sem envio) não vira linha
    withdrawn = defaultdict(lambda: [0, 0])
    for t in tks.values():
        withdrawn[t["trader"]][0] += 1
        withdrawn[t["trader"]][1] += t["action"] == "withdraw"
    idx = {(r["kind"], r["horizon"], r["who"], r["market"]): r for r in table}
    for row in table:
        if row["kind"] == "autor_final" and row["horizon"] == "12m" and row.get("n"):
            crit = idx.get(("critico", "12m", row["who"], row["market"]), {})
            row["critic_bss"] = crit.get("bss")
            ok = (row.get("bss") is not None and row["bss"] >= GRAD["bss"]
                  and (row.get("p_bss_pos") or 0) >= GRAD["p_pos"]
                  and row["n"] >= (GRAD_AGG_N if row["market"] == AGG else GRAD["n"])
                  and row.get("months", 0) >= GRAD["months"]
                  # decisão 26: como crítico no mesmo mercado, não pior que a base rate
                  and crit.get("bss") is not None and crit["bss"] >= GRAD["critic_bss"])
            # a regra é por mercado; a linha BR+US é a leitura agregada do mesmo critério (decisão 29)
            row["graduacao_agregada" if row["market"] == AGG else "graduacao"] = ok
        if row["kind"] == "marco_padrao_autor" and row.get("bss") is not None:
            row["sinal_marcos"] = row["bss"] >= MILESTONE_GATE_BSS
    # Desfechos com salto sem evento: gravados, mas fora do placar (regra mantida). O relatório lista cada um, por
    # trader (autor do ticket; na objeção, o crítico), para que nenhum suma em silêncio.
    excluded: dict[str, list] = defaultdict(list)
    for e in events:
        if e["type"] != "score_outcome" or e.get("status") != "salto_sem_evento":
            continue
        tid = e["ticket_id"]
        if tid in tks:
            who_, what = tks[tid]["trader"], "ticket"
        elif tid.startswith("obj|"):
            who_, what = tid.rsplit("|", 1)[-1], "objeção"
        else:
            continue
        excluded[who_].append({"ticket_id": tid, "horizon": e["horizon"], "symbol": e.get("symbol"),
                               "market": e.get("market"), "kind": what})
    return {"table": table, "milestone_freq": freq, "std_milestone_base_rate": STD_MILESTONE_BASE_RATE,
            "objections": obj_rows, "excluded": dict(excluded),
            "bimesters": [{"bimester": b, "who": w, "kind": k, **brier(v, BOOT_BLOCK["marco"])}
                          for (b, w, k), v in sorted(bimesters.items())],
            "withdrawn": {t: {"tickets": n, "withdrawn": w} for t, (n, w) in withdrawn.items()},
            "outcomes": {"ok": len(outc), "tickets": len(tks)}}


LABEL = {"autor_rascunho": "autor (rascunho)", "autor_final": "autor (final)", "critico": "crítico",
         "consenso": "consenso p_cons", "marco_padrao_autor": "marcos padronizados (autor)",
         "marco_padrao_critico": "marcos padronizados (crítico)", "marco_variante_autor": "marco variante (autor × crítico)",
         "marco_variante_critico": "marco variante (crítico × autor)", "marco_autor": "marcos legados (autor)",
         "marco_critico": "marcos legados (crítico)", "objecao": "objeções"}
KIND_LABEL = {"standard": "padronizados", "variant": "variante", "legacy": "legados"}


def markdown(sc: dict, today: date) -> str:
    def who(w):
        return TRADER_NAME.get(w, w)

    def f(x):
        return "—" if x is None else (f"{x:+.3f}" if isinstance(x, float) else str(x))
    L = [f"# Pontuação dos traders, {today.isoformat()}", "",
         f"Desfechos resolvidos: {sc['outcomes']['ok']} (tickets: {sc['outcomes']['tickets']}). Referência: base rate "
         f"do ticket; nos marcos padronizados, {STD_MILESTONE_BASE_RATE:.2f} fixo; no marco variante, o p do outro "
         "trader (BSS relativo); nos marcos legados, a frequência observada do mercado. Cada linha sai por mercado e "
         f"agregada ({AGG}).", ""]
    exc = sc.get("excluded") or {}
    if exc:
        L += ["## Desfechos excluídos do placar (salto sem evento)", ""]
        for w in sorted(exc):
            xs = exc[w]
            L.append(f"- {who(w)}: {len(xs)} excluído(s): "
                     + ", ".join(f"{x['ticket_id']} ({x['horizon']}{', objeção' if x['kind'] == 'objeção' else ''})"
                                 for x in xs))
        L.append("")
    if not sc["table"]:
        return "\n".join(L + ["Nenhum desfecho ainda."]) + "\n"
    L += ["| Quem | Pergunta | Horizonte | Mercado | n | Brier | Brier ref. | BSS | IC 90% | P(BSS>0) | Meses |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in sc["table"]:
        if r.get("ci90"):
            ci = f"{r['ci90'][0]:+.3f} a {r['ci90'][1]:+.3f}"
        else:
            ci = r.get("ci_note") or "—"
        pp = "—" if r.get("p_bss_pos") is None else r["p_bss_pos"]
        L.append(f"| {who(r['who'])} | {LABEL[r['kind']]} | {r['horizon']} | {r['market']} | {r['n']} | "
                 f"{r.get('brier', '—')} | {r.get('brier_ref', '—')} | {f(r.get('bss'))} | {ci} | "
                 f"{pp} | {r.get('months', '—')} |")
    std = [r for r in sc["table"] if r["kind"] == "marco_padrao_autor"]
    if std:
        L += ["", "## Marcos padronizados (portão intermediário, decisão 29)", "",
              f"BSS do autor contra {STD_MILESTONE_BASE_RATE:.2f} fixo; sinal precoce se BSS ≥ {MILESTONE_GATE_BSS:+.2f}.", ""]
        for r in std:
            L.append(f"- {who(r['who'])} {r['market']}: n {r['n']}, BSS {f(r.get('bss'))}, "
                     f"P(BSS>0) {'—' if r.get('p_bss_pos') is None else r['p_bss_pos']}, meses {r.get('months')}; "
                     f"{'acima' if r.get('sinal_marcos') else 'abaixo'} de {MILESTONE_GATE_BSS:+.2f}")
    grad = [r for r in sc["table"] if "graduacao" in r or "graduacao_agregada" in r]
    if grad:
        rows = {(r["kind"], r["horizon"], r["who"], r["market"]): r for r in sc["table"]}
        L += ["", "## Graduação (12 meses, p final do autor)", "",
              "O rascunho e o crítico aparecem ao lado: retirar ticket fraco no update ou cortar o p do outro sem "
              "acertar aparece aqui.", ""]
        for r in grad:
            dr = rows.get(("autor_rascunho", "12m", r["who"], r["market"]), {})
            cr = rows.get(("critico", "12m", r["who"], r["market"]), {})
            wd = sc["withdrawn"].get(r["who"], {})
            agg = r["market"] == AGG
            hit = r["graduacao_agregada"] if agg else r["graduacao"]
            L.append(f"- {who(r['who'])} {r['market']}{f' (leitura agregada, n ≥ {GRAD_AGG_N})' if agg else ''}: "
                     f"{'atinge' if hit else 'não atinge'} "
                     f"(BSS {f(r.get('bss'))}, P(BSS>0) {'—' if r.get('p_bss_pos') is None else r['p_bss_pos']}, n {r['n']}, meses {r.get('months')}); "
                     f"rascunho BSS {f(dr.get('bss'))}; como crítico BSS {f(cr.get('bss'))}; "
                     f"retirados {wd.get('withdrawn', 0)} de {wd.get('tickets', 0)}")
    if sc["bimesters"]:
        L += ["", "## Marcos por bimestre de resolução", ""]
        L += [f"- {b['bimester']} {who(b['who'])}, marcos {KIND_LABEL.get(b.get('kind'), b.get('kind', ''))}: "
              f"n {b['n']}, Brier {b.get('brier', '—')}, BSS {f(b.get('bss'))}"
              for b in sc["bimesters"]]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    import argparse
    import sys
    from .monthly import cycles_dir
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m desk.fundamental.scoring", description="Pontuação dos traders")
    ap.add_argument("--ledger", default=str(mecfund.LEDGER_PATH))
    ap.add_argument("--no-sync", action="store_true", help="não baixa do Yahoo (eventos e barras dos EUA)")
    ap.add_argument("--today", default=None)
    args = ap.parse_args(argv)
    lg = Ledger(args.ledger)
    today = date.fromisoformat(args.today) if args.today else date.today()
    tks = final_tickets(lg.read())
    out, failed = {}, set()
    if not args.no_sync and tks:
        for m in ("BR", "US"):
            syms = {t["symbol"] for t in tks.values() if t["market"] == m}
            syms |= {o["symbol"] for e in lg.read() if e["type"] == "monthly_final" for o in e.get("objections", [])
                     if o.get("market") == m and o.get("symbol")}
            if syms:
                out[f"sync_{m}"] = res = mecfund.sync(syms, m)
                failed |= set(res["erros"])
    if tks:
        out["resolve"] = resolve(lg, today, mecfund.live_feed().con, skip=failed)
    sc = score(lg.read())
    path = cycles_dir() / "pontuacao.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(markdown(sc, today), encoding="utf-8")
    out["report"] = str(path)
    out["outcomes"] = sc["outcomes"]
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
