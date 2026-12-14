"""Testes da pontuação dos traders (sem rede). Rodar: python tests/test_scoring.py"""
import sqlite3
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.test_watch import FakeFS, Q, _loader, _setup  # noqa: E402
from tests.test_monthly import _ticket  # noqa: E402
from desk import calendars  # noqa: E402
from desk.fundamental import scoring, watch  # noqa: E402

D = date.fromisoformat


def _con(entry: date, paths: dict[str, list[float]]):
    """Banco em memória com as tabelas que `baserates.us_series` lê (barras do Yahoo e eventos)."""
    con = sqlite3.connect(":memory:")
    con.executescript("CREATE TABLE bars (source TEXT, symbol TEXT, date TEXT, open REAL, close REAL);"
                      "CREATE TABLE events (source TEXT, symbol TEXT, date TEXT, kind TEXT, value REAL);")
    days = calendars.sessions("US", calendars.next_session("US", entry, include_today=True), D("2029-12-31"))
    for s, path in paths.items():
        con.executemany("INSERT INTO bars VALUES ('yahoo', ?, ?, ?, ?)",
                        [(s, d.isoformat(), c, c) for d, c in zip(days, path)])
    return con, days


def test_desfechos_gravados_uma_vez_e_placar():
    lg, _, entry = _setup("2027-07-25")
    n = 300
    ramp = [50.0 + 15.0 * i / 251 for i in range(n)]          # AAA: +30% em 252 pregões
    con, days = _con(entry, {"SPY": [100.0] * n, "AAA": ramp, "BBB": [50.0] * n})
    # antes de 126 pregões: nada fecha
    res = scoring.resolve(lg, days[100], con)
    assert res["recorded"] == 0 and res["pending"] == 4, res
    # 6 meses fechados
    res = scoring.resolve(lg, days[125], con)
    assert res["recorded"] == 2 and res["pending"] == 2, res
    assert scoring.resolve(lg, days[125], con)["recorded"] == 0          # uma vez só
    res = scoring.resolve(lg, days[260], con)
    assert res["recorded"] == 2 and not res["errors"], res
    ev = lg.read()
    out = {(e["symbol"], e["horizon"]): e for e in ev if e["type"] == "score_outcome"}
    assert out[("AAA", "12m")]["o"] == 1 and abs(out[("AAA", "12m")]["excess"] - 0.30) < 1e-6
    assert out[("AAA", "6m")]["o"] == 1 and out[("BBB", "12m")]["o"] == 0 and out[("BBB", "6m")]["o"] == 0
    assert out[("AAA", "12m")]["exit_day"] == days[251].isoformat()
    sc = scoring.score(ev)
    tks = scoring.final_tickets(ev)
    rows = {(r["kind"], r["horizon"], r["who"], r["market"]): r for r in sc["table"]}
    a = next(t for t in tks.values() if t["symbol"] == "AAA")
    r = rows[("autor_final", "12m", "WB", "US")]
    assert r["n"] == 1 and abs(r["brier"] - round((a["p_post"] - 1) ** 2, 4)) < 1e-9
    assert abs(r["brier_ref"] - round((a["base_rate"]["p12"] - 1) ** 2, 4)) < 1e-9
    cons = rows[("consenso", "12m", "desk", "BR+US")]                   # decisão 29: linha agregada dos mercados
    for k in (("autor_final", "12m", "WB"), ("autor_rascunho", "12m", "WB"), ("critico", "12m", "CM")):
        assert rows[k + ("BR+US",)]["n"] == rows[k + ("US",)]["n"] == 1     # só EUA no teste: agregado = US
    assert cons["n"] == 2 and cons["ci90"] is None and cons["p_bss_pos"] is None   # um mês só: IC indisponível
    assert cons["ci_note"] == scoring.CI_NOTE
    crit = rows[("critico", "6m", "CM", "US")]                          # a Carren criticou o AAA do Wharlie
    assert crit["n"] == 1 and crit["mean_p"] == a["p6_critico"]
    assert "graduacao" in r and r["graduacao"] is False
    md = scoring.markdown(sc, days[260])
    assert "Wharlie" in md and "Graduação" in md and "IC indisponível (k < 2×bloco)" in md
    assert "| BR+US |" in md and "BR+US (leitura agregada, n ≥ 50)" in md
    # objeção da Carren num ciclo posterior à posição AAA do Wharlie: desfecho próprio de 12 meses a partir da entrada
    # daquele ciclo (o caminho do preço até a objeção já é conhecido e não pode contar)
    from desk.fundamental import mecfund
    pid = next(p.pos_id for b in mecfund.replay(ev).books.values() for p in b.positions.values() if p.symbol == "AAA")
    lg.append_batch([{"type": "monthly_final", "date": days[19].isoformat(), "cycle": "2027-08-29", "tickets": [],
                      "objections": [{"pos_id": pid, "p": 0.30, "critic": "CM", "text": "x", "symbol": "AAA",
                                      "market": "US", "entry_date": days[20].isoformat(), "base_rate_p12": 0.40}]}])
    assert scoring.resolve(lg, days[260], con)["recorded"] == 0              # 252 pregões a partir de days[20]
    assert scoring.resolve(lg, days[275], con)["recorded"] == 1
    sc = scoring.score(lg.read())
    ob = {(r["who"], r["market"]): r for r in sc["table"] if r["kind"] == "objecao"}
    assert ob[("CM", "US")]["n"] == 1 and ob[("CM", "US")]["brier"] == round(0.7 ** 2, 4) and ob[("CM", "BR+US")]["n"] == 1
    assert ob[("CM", "US")]["brier_ref"] == round(0.6 ** 2, 4)
    assert sc["objections"] == [{"cycle": "2027-08-29", "pos_id": pid, "critic": "CM", "p": 0.30, "o": 1}]
    # crítico ausente não entra no placar do crítico
    tid = a["ticket_id"]
    fake = [dict(e, tickets=[dict(t, critic_missing=True) if t["ticket_id"] == tid else t for t in e["tickets"]])
            if e["type"] == "monthly_final" else e for e in lg.read()]
    rows = {(r["kind"], r["horizon"], r["who"], r["market"]) for r in scoring.score(fake)["table"]}
    assert ("critico", "12m", "CM", "US") not in rows and ("autor_final", "12m", "WB", "US") in rows


def test_marcos_e_retirados():
    lg, _, entry = _setup("2027-08-29", wb=[_ticket(symbol="AAA", p=0.60)], cm=[_ticket(symbol="BBB", p=0.58)])
    fs = {"AAA": FakeFS([Q("2027-09-30", "2027-11-01", gross_margin=0.34, revenue_ttm_yoy=0.12, operating_margin=0.20)]),
          "BBB": FakeFS([Q("2027-09-30", "2027-11-02", gross_margin=0.40, revenue_ttm_yoy=0.05, operating_margin=0.10)])}
    watch.check(lg, "US", D("2027-11-03"), _loader(fs))
    ev = lg.read()
    sc = scoring.score(ev)
    ms = [e for e in ev if e["type"] == "watch_milestone" and e["status"] == "resolvido"]
    assert len(ms) == 6                       # decisão 29: 2 padronizados + 1 variante por ticket
    out = {(e["ticket_id"][-3:], e["index"]): e["outcome"] for e in ms}
    assert out == {("AAA", 0): 0, ("AAA", 1): 1, ("AAA", 2): 0, ("BBB", 0): 0, ("BBB", 1): 0, ("BBB", 2): 1}, out
    rows = {(r["kind"], r["who"], r["market"]): r for r in sc["table"]}
    # padronizados: referência fixa de 0,50, nada ex-post (o autor deu 0,55 e 0,52; o crítico, 0,5)
    std = rows[("marco_padrao_autor", "WB", "US")]
    assert scoring.STD_MILESTONE_BASE_RATE == 0.5 and sc["std_milestone_base_rate"] == 0.5
    assert std["n"] == 2 and std["brier_ref"] == 0.25 and abs(std["brier"] - (0.55 ** 2 + 0.48 ** 2) / 2) < 1e-4
    crit = rows[("marco_padrao_critico", "CM", "US")]
    assert crit["n"] == 2 and crit["brier"] == crit["brier_ref"] == 0.25 and crit["bss"] == 0.0
    assert rows[("marco_padrao_autor", "WB", "BR+US")]["n"] == 2 and "sinal_marcos" in std
    # variante: BSS relativo, o autor (0,7) contra o p_critico (0,5) e vice-versa; desfecho 0 no AAA, 1 no BBB
    va, vc = rows[("marco_variante_autor", "WB", "US")], rows[("marco_variante_critico", "CM", "US")]
    assert va["n"] == 1 and va["brier"] == 0.49 and va["brier_ref"] == 0.25
    assert vc["n"] == 1 and vc["brier"] == 0.25 and vc["brier_ref"] == 0.49
    vb = rows[("marco_variante_autor", "CM", "US")]
    assert vb["brier"] == round(0.3 ** 2, 4) and vb["brier_ref"] == 0.25 and vb["bss"] > 0
    assert not any(k[0] in ("marco_autor", "marco_critico") for k in rows)      # sem marco legado
    assert sc["milestone_freq"]["US"] is None
    assert {b["kind"] for b in sc["bimesters"]} == {"standard", "variant"} and sc["bimesters"][0]["bimester"] == "2027-B6"
    md = scoring.markdown(sc, D("2027-11-03"))
    assert "Marcos padronizados (portão intermediário, decisão 29)" in md and "marco variante (autor × crítico)" in md
    # sem p_critico (crítico ausente), o marco variante fica fora; o padronizado do autor continua
    nocrit = [dict(e, tickets=[dict(t, milestones=[dict(m, p_critico=None) for m in t["milestones"]]) for t in e["tickets"]])
              if e["type"] == "monthly_final" else e for e in ev]
    kinds = {r["kind"] for r in scoring.score(nocrit)["table"]}
    assert "marco_padrao_autor" in kinds and not kinds & {"marco_variante_autor", "marco_variante_critico", "marco_padrao_critico"}
    # marco legado (sem kind, formato anterior à decisão 29): referência = frequência observada dos marcos legados
    legacy = [dict(e, tickets=[dict(t, milestones=[{k: v for k, v in m.items() if k != "kind"} for m in t["milestones"]])
                               for t in e["tickets"]]) if e["type"] == "monthly_final" else e for e in ev]
    sl = scoring.score(legacy)
    freq = sum(e["outcome"] for e in ms) / 6
    assert sl["milestone_freq"]["US"] == sl["milestone_freq"]["BR+US"] == freq
    lrows = {(r["kind"], r["who"], r["market"]): r for r in sl["table"]}
    assert lrows[("marco_autor", "WB", "US")]["n"] == 3 and lrows[("marco_critico", "CM", "US")]["n"] == 3
    assert lrows[("marco_autor", "WB", "US")]["brier_ref"] == round(freq ** 2 * 2 / 3 + (1 - freq) ** 2 / 3, 4)
    # ticket retirado: só o rascunho e o crítico contam
    tks = scoring.final_tickets(ev)
    tid = next(k for k, t in tks.items() if t["symbol"] == "BBB")
    fake = [dict(e, tickets=[dict(t, action="withdraw") if t["ticket_id"] == tid else t for t in e["tickets"]])
            if e["type"] == "monthly_final" else e for e in ev]
    fake.append({"type": "score_outcome", "ticket_id": tid, "horizon": "12m", "status": "ok", "o": 0})
    rows = {(r["kind"], r["horizon"], r["who"], r["market"]): r for r in scoring.score(fake)["table"]}
    assert ("autor_rascunho", "12m", "CM", "US") in rows and ("critico", "12m", "WB", "US") in rows
    assert ("autor_final", "12m", "CM", "US") not in rows and ("consenso", "12m", "desk", "US") not in rows


def test_graduacao_exige_o_critico_nao_pior_que_a_base_rate():
    def events(wb_as_critic):
        ev = []
        for m in range(24):
            cyc = f"{2027 + m // 12}-{m % 12 + 1:02d}-01"
            ev.append({"type": "monthly_open", "cycle": cyc, "entry_date": {"US": cyc}})
            tks = []
            for j, o in enumerate((1, 0)):
                br = {"p12": 0.4, "p6": 0.4}
                tks.append({"ticket_id": f"{cyc}-WB-US-W{j}", "trader": "WB", "market": "US", "base_rate": br,
                            "action": "keep", "p_pre": 0.7 if o else 0.2, "p_post": 0.7 if o else 0.2,
                            "p_critico": 0.4, "p_cons": 0.5, "p6_pre": 0.4, "p6_post": 0.4, "p6_critico": 0.4,
                            "p6_cons": 0.4, "milestones": []})
                pc = (0.7 if o else 0.2) if wb_as_critic else (0.1 if o else 0.8)
                tks.append({"ticket_id": f"{cyc}-CM-US-C{j}", "trader": "CM", "market": "US", "base_rate": br,
                            "action": "keep", "p_pre": 0.4, "p_post": 0.4, "p_critico": pc, "p_cons": 0.4,
                            "p6_pre": 0.4, "p6_post": 0.4, "p6_critico": 0.4, "p6_cons": 0.4, "milestones": []})
            ev.append({"type": "monthly_final", "cycle": cyc, "tickets": tks, "objections": []})
            for t in tks:
                ev.append({"type": "score_outcome", "ticket_id": t["ticket_id"], "horizon": "12m", "status": "ok",
                           "o": int(t["ticket_id"].endswith("0"))})
        return ev

    def grad(ev):
        return next(r for r in scoring.score(ev)["table"]
                    if r["kind"] == "autor_final" and r["who"] == "WB" and r["market"] == "US")
    good = grad(events(True))
    assert good["graduacao"] is True and good["critic_bss"] > 0, good
    # leitura agregada BR+US (decisão 29): mesmo critério com n ≥ 50; aqui 48 desfechos do Wharlie, então não atinge
    agg = next(r for r in scoring.score(events(True))["table"]
               if r["kind"] == "autor_final" and r["who"] == "WB" and r["market"] == "BR+US")
    assert agg["n"] == 48 and agg["bss"] == good["bss"] and agg["graduacao_agregada"] is False and "graduacao" not in agg
    bad = grad(events(False))
    assert bad["bss"] == good["bss"] and bad["critic_bss"] < 0 and bad["graduacao"] is False, bad


def test_bootstrap_por_mes():
    items = [(0.7, 0.4, 1, f"2027-{m:02d}") for m in range(1, 13)] + [(0.3, 0.4, 0, f"2027-{m:02d}") for m in range(1, 13)]
    r = scoring.brier(items, block=6)                                 # k = 12 meses ≥ 2 × 6
    assert r["n"] == 24 and r["months"] == 12 and r["bss"] > 0 and r["p_bss_pos"] == 1.0, r
    assert r["ci90"][0] <= r["bss"] <= r["ci90"][1] and "ci_note" not in r
    assert scoring.brier([]) == {"n": 0}


def test_ic_indisponivel_com_poucos_blocos():
    """[C5] k < 2 × bloco: o bootstrap circular reamostra a série inteira e o IC colapsa num ponto. Sai None, com a
    nota, e as mesmas chaves (o v1.2 importa esta função)."""
    items = [(0.7, 0.4, 1, f"2027-{m:02d}") for m in range(1, 13)] + [(0.3, 0.4, 0, f"2027-{m:02d}") for m in range(1, 13)]
    r = scoring.brier(items)                                          # bloco de 12 meses, k = 12 < 24
    assert r["ci90"] is None and r["p_bss_pos"] is None and r["ci_note"] == scoring.CI_NOTE, r
    assert {"n", "brier", "brier_ref", "bss", "hit_rate", "mean_p", "months", "ci90", "p_bss_pos"} <= set(r)
    sc = {"outcomes": {"ok": 24, "tickets": 24}, "table": [{"kind": "autor_final", "horizon": "12m", "who": "WB",
                                                            "market": "US", **r}], "bimesters": [], "withdrawn": {}}
    md = scoring.markdown(sc, D("2028-01-01"))
    assert "IC indisponível (k < 2×bloco)" in md and "1.0" not in md.split("| autor (final) |")[1].split("\n")[0]


def test_salto_sem_evento_aparece_no_relatorio():
    """[C6] Desfecho com salto sem evento fica fora do placar (regra mantida), mas o relatório conta e lista."""
    br = {"p12": 0.4, "p6": 0.4}
    t = {"trader": "WB", "market": "US", "base_rate": br, "action": "keep", "p_pre": 0.6, "p_post": 0.6,
         "p_critico": 0.4, "p_cons": 0.5, "p6_pre": 0.4, "p6_post": 0.4, "p6_critico": 0.4, "p6_cons": 0.4,
         "milestones": []}
    ev = [{"type": "monthly_open", "cycle": "2027-01-03", "entry_date": {"US": "2027-01-04"}},
          {"type": "monthly_final", "cycle": "2027-01-03", "objections": [],
           "tickets": [dict(t, ticket_id="2027-01-03-WB-US-AAA", symbol="AAA"),
                       dict(t, ticket_id="2027-01-03-CM-US-BBB", symbol="BBB", trader="CM")]},
          {"type": "score_outcome", "ticket_id": "2027-01-03-WB-US-AAA", "horizon": "12m", "status": "salto_sem_evento",
           "symbol": "AAA", "market": "US", "o": 1},
          {"type": "score_outcome", "ticket_id": "2027-01-03-CM-US-BBB", "horizon": "12m", "status": "ok",
           "symbol": "BBB", "market": "US", "o": 0},
          {"type": "score_outcome", "ticket_id": "obj|2027-01-31|P1|CM", "horizon": "12m", "status": "salto_sem_evento",
           "symbol": "CCC", "market": "US", "o": 0}]
    sc = scoring.score(ev)
    assert [x["ticket_id"] for x in sc["excluded"]["WB"]] == ["2027-01-03-WB-US-AAA"]
    assert sc["excluded"]["CM"][0]["kind"] == "objeção"
    assert not any(r["who"] == "WB" and r["kind"].startswith("autor") for r in sc["table"])   # regra de exclusão intacta
    md = scoring.markdown(sc, D("2028-02-01"))
    assert "salto sem evento" in md and "Wharlie Bunger: 1 excluído(s): 2027-01-03-WB-US-AAA (12m)" in md, md
    assert "obj|2027-01-31|P1|CM (12m, objeção)" in md


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"ok   {name}")
            except Exception as e:  # noqa: BLE001
                fails += 1
                import traceback
                print(f"FAIL {name}: {type(e).__name__}: {e}")
                traceback.print_exc()
    print(f"\n{fails} falha(s)")
    sys.exit(1 if fails else 0)
