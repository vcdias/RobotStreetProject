"""Testes das etapas cegas do ciclo mensal do v2 e da ponte da Carren (sem rede, sem agy).
Rodar: python tests/test_blind.py"""
import json
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.test_monthly import TMP, _fake_dossier, _screen, _ticket  # noqa: E402  (as pastas temporárias de lá)
os.environ["ROBOTSTREET_VAULT_FUND"] = str(TMP / "vault")
from desk.fundamental import blind, carren_fund, dossier, mecfund, monthly  # noqa: E402
from desk.ledger import Ledger  # noqa: E402

D = date.fromisoformat
# Os testes reaproveitam o screen de 2026-12-31 em ciclos de outros meses: fora da agenda, com motivo ([C9]).
FORA_DA_AGENDA = {"force": True, "reason": "teste: screen fixo de 2026-12-31"}


def _open(cycle):
    _screen()
    lg = Ledger(TMP / f"l{os.urandom(4).hex()}.jsonl")
    real = dossier.build
    dossier.build = _fake_dossier
    try:
        monthly.open_cycle(lg, D(cycle), {"US": D("2026-12-31")}, month1=True, **FORA_DA_AGENDA)
    finally:
        dossier.build = real
    return lg


def _fake_carren(*answers):
    it = iter(answers)

    def caller(prompt):
        a = next(it)
        return a if isinstance(a, str) else "```json\n" + json.dumps(a) + "\n```"
    return caller


def _bear(tid, n_ms=3, **kw):            # decisão 29: 2 marcos padronizados + 1 variante (o _ticket padrão)
    c = {"ticket_id": tid, "bear_case": "A receita cresce 12%. A margem bruta de 40,1% já está no preço. O P/L de 18 não deixa folga.",
         "p_critico": 0.40, "p6_critico": 0.42, "milestones_p_critico": [0.5] * n_ms}
    c.update(kw)
    return c


def test_ciclo_cego_de_ponta_a_ponta():
    C = "2027-01-03"
    lg = _open(C)
    wb_draft = {"tickets": [_ticket(symbol="AAA", p=0.50, p6=0.47)]}
    cm_draft = {"tickets": [_ticket(symbol="BBB", p=0.47, p6=0.45)]}
    # a Carren não gera antes do compromisso do orquestrador
    try:
        carren_fund.run_stage(lg, C, "draft", caller=_fake_carren(cm_draft))
        raise AssertionError("Carren enviou antes do Wharlie")
    except monthly.CycleError:
        pass
    r = blind.submit(lg, C, "draft", "WB", wb_draft, "claude-opus-5-5")
    assert r["ok"], r
    try:
        blind.submit(lg, C, "draft", "WB", wb_draft, "m")
        raise AssertionError("dois envios na mesma etapa")
    except monthly.CycleError:
        pass
    # primeira resposta da Carren sem JSON: o desk recusa, ela tenta de novo e passa
    r = carren_fund.run_stage(lg, C, "draft", caller=_fake_carren("não sei", cm_draft))
    assert r["ok"] and r["attempts"] == 2, r
    # nada com p no ledger: só hashes
    text = Path(lg.path).read_text(encoding="utf-8")
    assert '"p":' not in text and "0.47" not in text
    blind.advance(lg, C)
    pub = (TMP / "cycles_fund" / C / "tickets_redacted.json").read_text(encoding="utf-8")
    for leak in ('"p":', '"p6":', "adjust_reason", '"p": 0.6'):
        assert leak not in pub, leak
    assert "2027-01-03-WB-US-AAA" in pub and "2027-01-03-CM-US-BBB" in pub
    # decisão 29: os marcos publicados mostram o tipo e a ordem (padronizados primeiro), sem o p do autor
    pm = json.loads(pub)["tickets"][0]["milestones"]
    assert [m["kind"] for m in pm] == ["standard", "standard", "variant"] and all("p" not in m for m in pm)
    tmd = (TMP / "cycles_fund" / C / "tickets.md").read_text(encoding="utf-8")
    assert "1. Receita TTM a/a no próximo balanço" in tmd and "(padronizado)" in tmd and "3. margem bruta ≥ 39%" in tmd
    # crítica: o red team cobre todos os tickets do outro
    r = blind.submit(lg, C, "critique", "WB", {"critiques": []}, "m")
    assert not r["ok"] and any("sem crítica" in e for e in r["errors"])
    r = blind.submit(lg, C, "critique", "WB", {"critiques": [_bear("2027-01-03-CM-US-BBB", n_ms=2)]}, "m")
    assert not r["ok"] and any("milestones_p_critico" in e for e in r["errors"])
    r = blind.submit(lg, C, "critique", "WB", {"critiques": [_bear("2027-01-03-CM-US-BBB", bear_case="Vai cair. Muito. Sério.")]}, "m")
    assert not r["ok"] and any("quantitativo" in e for e in r["errors"])
    assert blind.submit(lg, C, "critique", "WB", {"critiques": [_bear("2027-01-03-CM-US-BBB", p_critico=0.44)]}, "m")["ok"]
    r = carren_fund.run_stage(lg, C, "critique", caller=_fake_carren({"critiques": [_bear("2027-01-03-WB-US-AAA", p_critico=0.36)]}))
    assert r["ok"], r
    blind.advance(lg, C)
    bear = (TMP / "cycles_fund" / C / "bear_cases.json").read_text(encoding="utf-8")
    assert "p_critico" not in bear and "0.36" not in bear and "margem bruta" in bear
    # update: só p e p6, e revise precisa de fato novo
    r = blind.submit(lg, C, "update", "WB", {"updates": [{"ticket_id": "2027-01-03-WB-US-AAA", "action": "revise", "p": 0.46}]}, "m")
    assert not r["ok"] and any("fato novo" in e for e in r["errors"])
    r = blind.submit(lg, C, "update", "WB", {"updates": [{"ticket_id": "2027-01-03-WB-US-AAA", "action": "keep",
                                                          "fair_value": {"per_share": 99}}]}, "m")
    assert not r["ok"] and any("travados" in e for e in r["errors"])
    r = blind.submit(lg, C, "update", "WB", {"updates": [{"ticket_id": "2027-01-03-WB-US-AAA", "action": "revise", "p": 0.99,
                                                          "new_fact": "x"}]}, "m")
    assert not r["ok"] and any("só mantém ou baixa" in e for e in r["errors"])     # decisão 26
    r = blind.submit(lg, C, "update", "WB", {"updates": [{"ticket_id": "2027-01-03-WB-US-AAA", "action": "revise", "p": 0.46,
                                                          "p6": 0.45, "new_fact": "margem já no preço"}]}, "m")
    assert r["ok"], r
    r = carren_fund.run_stage(lg, C, "update", caller=_fake_carren({"updates": [{"ticket_id": "2027-01-03-CM-US-BBB", "action": "keep"}]}))
    assert r["ok"], r
    blind.advance(lg, C)
    assert json.loads((TMP / "cycles_fund" / C / "updates.json").read_text(encoding="utf-8"))["withdrawn"] == []
    # final: abre o cofre e calcula o p_cons
    batch, docs, finals = blind.reveal(lg, C)
    assert len([e for e in batch if e["type"] == "monthly_reveal"]) == 6
    f = {r["ticket_id"]: r for r in finals}
    a, b = f["2027-01-03-WB-US-AAA"], f["2027-01-03-CM-US-BBB"]
    assert a["p_post"] == 0.46 and a["p_critico"] == 0.36 and a["p_cons"] == 0.41 and a["action"] == "revise"
    assert b["p_cons"] == round((0.47 + 0.44) / 2, 4) and b["pool"] == "C"
    assert a["admissible"] is (0.41 >= a["base_rate"]["admissao"]) and b["admissible"] is (b["p_cons"] >= b["base_rate"]["admissao"])
    assert docs["draft"]["CM"]["model"] == carren_fund.MODEL and docs["draft"]["WB"]["model"] == "claude-opus-5-5"
    assert a["milestones"][0]["p_critico"] == 0.5 and "p" in a["milestones"][0]
    assert [(m["kind"], m["p"]) for m in a["milestones"]] == [("standard", 0.55), ("standard", 0.52), ("variant", 0.7)]
    assert mecfund.replay(lg.read()).books == {}


def test_cofre_adulterado_e_pacote_trocado_sao_detectados():
    C = "2027-01-31"
    lg = _open(C)
    assert blind.submit(lg, C, "draft", "WB", {"tickets": [_ticket()]}, "m")["ok"]
    (vf,) = (TMP / "vault" / C).glob("draft_WB_*.vault")
    box = blind._unpack(vf.read_text(encoding="ascii"))
    box["doc"]["tickets"][0]["p"] = 0.9
    vf.write_text(blind._pack(box), encoding="ascii")
    st = blind.cycle_status(lg.read(), C)
    try:
        blind.vault_read(C, st["commits"]["draft"]["WB"])
        raise AssertionError("cofre adulterado passou")
    except monthly.CycleError:
        pass
    pk = TMP / "cycles_fund" / C / "packet.json"
    pk.write_bytes(pk.read_bytes().replace(b'"month1": true', b'"month1": false'))
    try:
        blind.load_packet(C, st["open"])
        raise AssertionError("pacote trocado passou")
    except monthly.CycleError:
        pass


def test_prazo_perdido_e_critico_ausente():
    C = "2027-02-28"
    lg = _open(C)
    assert blind.submit(lg, C, "draft", "WB", {"tickets": [_ticket()]}, "m")["ok"]
    try:
        blind.advance(lg, C)
        raise AssertionError("fechou sem a Carren")
    except monthly.CycleError:
        pass
    blind.forfeit(lg, C, "draft", "CM", "agy fora do ar")
    blind.advance(lg, C)
    # a Carren perdeu o rascunho e não critica no prazo: crítica fecha forçada
    try:
        blind.advance(lg, C)
        raise AssertionError("fechou a crítica sem a Carren")
    except monthly.CycleError:
        pass
    blind.advance(lg, C, force=True, reason="Carren sem resposta")
    assert blind.cycle_status(lg.read(), C)["stage"] == "update"
    blind.advance(lg, C, force=True, reason="Wharlie sem update")      # ticket mantido como no rascunho
    _, _, finals = blind.reveal(lg, C)
    (r,) = finals
    assert r["critic_missing"] and r["p_critico"] == r["base_rate"]["p12"] and r["action"] == "keep"
    try:
        monthly.open_cycle(lg, D("2027-03-28"), {"US": D("2026-12-31")})
        raise AssertionError("abriu ciclo novo com o anterior em andamento")
    except monthly.CycleError:
        pass


def test_tarefa_agendada_fecha_forcado_sem_forfeit():
    """Sem o Vitor, a tarefa fecha a etapa com --force (fica no relatório), sem `forfeit` em nome dele."""
    C = "2027-01-31"
    lg = _open(C)
    assert blind.submit(lg, C, "draft", "WB", {"tickets": [_ticket()]}, "m")["ok"]
    blind.advance(lg, C, force=True, reason="Carren falhou duas vezes no rascunho")
    blind.advance(lg, C, force=True, reason="Carren sem crítica")
    blind.advance(lg, C, force=True, reason="Wharlie sem update")
    st = blind.cycle_status(lg.read(), C)
    assert st["stage"] == "final" and not any(e["type"] == "monthly_forfeit" for e in lg.read())
    _, _, finals = blind.reveal(lg, C)
    (r,) = finals
    assert r["trader"] == "WB" and r["critic_missing"] and r["p_critico"] == r["base_rate"]["p12"]


def test_prompt_da_carren_nao_vaza_o_wharlie():
    C = "2027-03-28"
    lg = _open(C)
    assert blind.submit(lg, C, "draft", "WB", {"tickets": [_ticket(p=0.512, adjust_reason="segredo do Wharlie")]}, "m")["ok"]
    pr = carren_fund.build_prompt(lg, C, "draft")
    assert "0.512" not in pr and "segredo" not in pr and "cycles_fund/SCHEMA.md" in pr
    assert str(carren_fund.dossier_root(C).as_posix()) in pr
    # decisões 28 e 29: tickets só dos pacotes; marcos padronizados pelo p e no máximo um variante
    assert "decisão 28" in pr and "standard_milestones" in pr and "variant_milestone" in pr and 'NÃO envie "milestones"' in pr


def _run_to_final(C, wb_tickets, cm_tickets, crit=0.50, books=("FUND-US", "MEC-FUND-US")):
    lg = Ledger(TMP / f"l{os.urandom(4).hex()}.jsonl")
    mecfund.init(lg, D("2026-12-07"), books)
    _screen()
    real = dossier.build
    dossier.build = _fake_dossier
    try:
        monthly.open_cycle(lg, D(C), {"US": D("2026-12-31")}, month1=True, **FORA_DA_AGENDA)
    finally:
        dossier.build = real
    assert blind.submit(lg, C, "draft", "WB", {"tickets": wb_tickets}, "m")["ok"]
    assert blind.submit(lg, C, "draft", "CM", {"tickets": cm_tickets}, "g")["ok"]
    blind.advance(lg, C)
    for t, theirs in (("WB", cm_tickets), ("CM", wb_tickets)):
        other = "CM" if t == "WB" else "WB"
        doc = {"critiques": [_bear(f"{C}-{other}-US-{x['symbol']}", p_critico=crit) for x in theirs]}
        assert blind.submit(lg, C, "critique", t, doc, "m")["ok"]
    blind.advance(lg, C)
    for t, mine in (("WB", wb_tickets), ("CM", cm_tickets)):
        assert blind.submit(lg, C, "update", t, {"updates": [{"ticket_id": f"{C}-{t}-US-{x['symbol']}", "action": "keep"}
                                                              for x in mine]}, "m")["ok"]
    blind.advance(lg, C)
    return lg


def test_final_admite_reparte_vagas_e_pareia_o_mec_fund():
    C = "2027-04-25"
    lg = _run_to_final(C, [_ticket(symbol=s, p=0.60) for s in ("AAA", "CCC", "DDD")],
                       [_ticket(symbol=s, p=0.58) for s in ("BBB", "CCC")])
    res = blind.final(lg, C, adtv_fn=lambda m, d: {})
    evs = lg.read()
    fund = [e for e in evs if e["type"] == "order" and e["book"] == "FUND-US"]
    mec = [e for e in evs if e["type"] == "order" and e["book"] == "MEC-FUND-US"]
    # 4 ativos admissíveis, todos do setor Tech: o teto de 30% deixa entrar 3 (1/10 cada).
    # A CCC (dos dois) é o melhor edge da Carren e cobre as duas vagas reservadas. DDD está só no pacote C; pela
    # decisão 26 o ticket do Wharlie usa a linha mais alta entre o Pool W e o universo (aqui a do Pool W), então empata
    # em edge com a AAA e as duas entram por edge (desempate por hash). A BBB fica pelo setor.
    assert [o["symbol"] for o in fund][0] == "CCC" and {o["symbol"] for o in fund} == {"DDD", "CCC", "AAA"}
    assert [o["slot"] for o in fund] == ["vaga reservada de Carren Muffet", "maior edge", "maior edge"]
    fin0 = next(e for e in evs if e["type"] == "monthly_final")
    ddd = next(t for t in fin0["tickets"] if t["symbol"] == "DDD")
    assert ddd["pool"] == "W" and ddd["fora_do_pacote"] is True
    ccc = next(o for o in fund if o["symbol"] == "CCC")
    assert ccc["meta"]["authors"] == ["CM", "WB"] and len(ccc["meta"]["tickets"]) == 2
    fin = next(e for e in evs if e["type"] == "monthly_final")
    us = fin["markets"]["US"]
    assert any(r["symbol"] == "BBB" and "setor" in r["reason"] for r in us["passed"])
    # MEC-FUND: mesmo número de entradas; estilos DDD (W, autor Wharlie), CCC (meio a meio), AAA (W) = 5/6 do Pool W
    mf = us["mec_fund"]
    assert (mf["n"], mf["mix_w"], mf["orders"]) == (3, 0.8333, len(mec))
    cyc = next(e for e in evs if e["type"] == "cycle" and e["book"] == "MEC-FUND-US")
    assert cyc["draws"] == {"W": 2, "C": 1} and 2 <= len(mec) <= 3   # pool de teste minúsculo: o W pode se esgotar
    assert ("note" in mf) == (len(mec) < 3)                          # decisão 26: a falta fica registrada
    assert cyc["cycle"] == f"MEC-FUND-US-{C}" and cyc["entry_date"] == fund[0]["entry_date"]
    assert res["orders"] == 3 and (TMP / "cycles_fund" / C / "report.md").exists()
    st = mecfund.replay(evs)
    assert len(st.books["FUND-US"].pending) == 3 and len(st.books["MEC-FUND-US"].pending) == len(mec)
    assert blind.cycle_status(evs, C)["stage"] is None    # ciclo encerrado


def test_final_sem_admissao_nao_sorteia_o_mec_fund():
    C = "2027-05-30"
    lg = _run_to_final(C, [_ticket(symbol="AAA", p=0.40)], [_ticket(symbol="BBB", p=0.40)], crit=0.30)
    blind.final(lg, C, adtv_fn=lambda m, d: {})
    evs = lg.read()
    assert not [e for e in evs if e["type"] in ("order", "cycle")]
    fin = next(e for e in evs if e["type"] == "monthly_final")
    assert fin["markets"]["US"]["mec_fund"]["n"] == 0


def test_final_exige_o_book_fund_aberto():
    C = "2027-06-27"
    lg = _run_to_final(C, [_ticket(symbol="AAA", p=0.6)], [_ticket(symbol="BBB", p=0.6)], books=("MEC-FUND-US",))
    try:
        blind.final(lg, C, adtv_fn=lambda m, d: {})
        raise AssertionError("final sem o book FUND")
    except monthly.CycleError as e:
        assert "FUND-US" in str(e)
    assert not [e for e in lg.read() if e["type"] == "monthly_reveal"]     # nada gravado


def test_vaga_reservada_de_cada_trader():
    from types import SimpleNamespace
    book = SimpleNamespace(params=dict(mecfund.PARAMS), positions={}, pending={f"o{i}": {"symbol": f"Z{i}"} for i in range(10)},
                           nav=500.0, capital=500.0)
    def r(t, sym, edge):
        return {"ticket_id": f"x-{t}-{sym}", "trader": t, "symbol": sym, "edge": edge, "admissible": True}
    fs = [r("WB", "A", 0.10), r("WB", "B", 0.09), r("CM", "C", 0.02)]
    chosen, log = blind.allocate("c", fs, book, False, {})       # 2 vagas: uma para cada trader
    assert [g["symbol"] for g in chosen] == ["A", "C"] and log[0]["symbol"] == "B"
    chosen, _ = blind.allocate("c", [x for x in fs if x["trader"] == "WB"], book, False, {})
    assert [g["symbol"] for g in chosen] == ["A", "B"]           # sem ticket da Carren, a vaga dela fica livre
    # nome dos dois no topo satisfaz as duas vagas reservadas; o resto vai por edge (red team da Carren, achado 6)
    fs = [r("WB", "S", 0.109), r("CM", "S", 0.109), r("CM", "L", 0.079), r("WB", "W", 0.060)]
    chosen, _ = blind.allocate("c", fs, book, False, {})
    assert [g["symbol"] for g in chosen] == ["S", "L"], [g["symbol"] for g in chosen]
    assert chosen[1]["slot"] == "maior edge"


def test_objecao_so_a_posicao_do_outro():
    pk = {"positions": [{"pos_id": "P1", "authors": ["WB"]}, {"pos_id": "P2", "authors": ["CM", "WB"]},
                        {"pos_id": "P3", "authors": ["CM"]}]}
    assert [p["pos_id"] for p in blind.objectable(pk, "CM")] == ["P1"]    # a compartilhada não pede objeção
    assert [p["pos_id"] for p in blind.objectable(pk, "WB")] == ["P3"]


# ----------------------------------------------------------------------------------------------- Fase 2 (auditoria)
def test_dossie_alterado_depois_da_abertura_recusa_o_envio():
    """[C4] Um byte trocado no dossiê depois do open: o envio é recusado (CycleError), nada vai para o ledger."""
    C = "2027-10-31"
    lg = _open(C)
    f = monthly.dossiers_dir(C, "US") / "AAA.json"
    raw = f.read_bytes()
    i = raw.index(b"50.0")
    f.write_bytes(raw[:i] + b"60.0" + raw[i + 4:])                 # um byte: o preço 50.0 vira 60.0
    n = len(lg.read())
    try:
        blind.submit(lg, C, "draft", "WB", {"tickets": [_ticket()]}, "m")
        raise AssertionError("dossiê adulterado passou")
    except monthly.CycleError as e:
        assert "AAA" in str(e) and "hash" in str(e)
    assert len(lg.read()) == n
    f.unlink()                                                     # dossiê apagado depois da abertura: também é erro
    try:
        blind.submit(lg, C, "draft", "WB", {"tickets": [_ticket()]}, "m")
        raise AssertionError("dossiê apagado passou")
    except monthly.CycleError as e:
        assert "AAA" in str(e) and "sumiu" in str(e)
    f.write_bytes(raw)                                             # de volta ao original: passa
    assert blind.submit(lg, C, "draft", "WB", {"tickets": [_ticket()]}, "m")["ok"]


def test_arquivo_publicado_que_sumiu_e_erro():
    """[C8] Depois do fechamento da etapa, o arquivo publicado tem de existir (não vira {} em silêncio)."""
    C = "2027-11-28"
    lg = _open(C)
    assert blind.public(C, "tickets_redacted.json", blind.cycle_status(lg.read(), C)) == {}   # etapa aberta: ainda não há
    assert blind.submit(lg, C, "draft", "WB", {"tickets": [_ticket()]}, "m")["ok"]
    blind.advance(lg, C, force=True, reason="teste")
    st = blind.cycle_status(lg.read(), C)
    assert blind.public(C, "tickets_redacted.json", st)["tickets"]
    (TMP / "cycles_fund" / C / "tickets_redacted.json").unlink()
    try:
        blind.public(C, "tickets_redacted.json", st)
        raise AssertionError("arquivo sumido passou")
    except monthly.CycleError:
        pass


def test_abertura_confere_month1_e_pregao_do_screen():
    """[C9] month1 e o pregão do screen vêm da agenda e do ledger; fora disso, só com force e motivo."""
    _screen()
    real = dossier.build
    dossier.build = _fake_dossier
    try:
        lg = Ledger(TMP / f"l{os.urandom(4).hex()}.jsonl")
        for kw in ({"month1": False}, {}):                       # 2027-01-29 é o pregão da agenda, não 2026-12-31
            try:
                monthly.open_cycle(lg, D("2027-01-31"), {"US": D("2026-12-31")}, **kw)
                raise AssertionError(f"abriu fora da agenda: {kw}")
            except monthly.CycleError as e:
                assert "agenda" in str(e)
        try:
            monthly.open_cycle(lg, D("2027-01-03"), {"US": D("2026-12-31")}, month1=False)   # primeiro ciclo
            raise AssertionError("primeiro ciclo sem month1")
        except monthly.CycleError as e:
            assert "month1" in str(e)
        try:
            monthly.open_cycle(lg, D("2027-01-31"), {"US": D("2026-12-31")}, force=True)       # force sem motivo
            raise AssertionError("force sem motivo")
        except monthly.CycleError:
            pass
        assert not lg.read()
        monthly.open_cycle(lg, D("2027-01-03"), {"US": D("2026-12-31")})                       # na agenda: month1 do ledger
        (ev,) = lg.read()
        assert "forced" not in ev and monthly.load_packet("2027-01-03")["month1"] is True
        lg2 = Ledger(TMP / f"l{os.urandom(4).hex()}.jsonl")
        monthly.open_cycle(lg2, D("2027-12-26"), {"US": D("2026-12-31")}, month1=True, force=True, reason="ensaio")
        (ev,) = lg2.read()
        assert ev["forced_reason"] == "ensaio" and any("2026-12-31" in x for x in ev["forced"])
    finally:
        dossier.build = real


def test_envio_de_arquivo_dentro_do_drive_e_recusado():
    """[C10] O JSON do envio não pode ficar no repositório, na pasta pública do ciclo nem na dos dossiês."""
    import tempfile
    from desk.config import REPO_ROOT
    C = "2027-01-03"
    for bad in (REPO_ROOT / "rascunho.json", TMP / "cycles_fund" / C / "x.json",
                carren_fund.dossier_root(C) / "US" / "x.json"):
        try:
            blind.check_submit_path(bad, C)
            raise AssertionError(f"aceito: {bad}")
        except monthly.CycleError:
            pass
    ok = Path(tempfile.gettempdir()) / "wb_draft.json"
    assert blind.check_submit_path(ok, C) == ok.resolve()


def test_update_keep_com_p_invalido_e_erro_de_validacao():
    """[C13] keep com p que não é número: erro de validação, não exceção."""
    own = {"tickets": [{"ticket_id": "T1", "p": 0.5, "p6": 0.48}]}
    st = {"closed": {}}
    _, errs, _ = blind.validate_update({"updates": [{"ticket_id": "T1", "action": "keep", "p": "alto", "p6": [1]}]},
                                       "WB", "2099-01-01", own, st)
    assert any("T1.p:" in e for e in errs) and any("T1.p6:" in e for e in errs), errs
    _, errs, _ = blind.validate_update({"updates": [{"ticket_id": "T1", "action": "keep", "p": "0.5"}]},
                                       "WB", "2099-01-01", own, st)
    assert not errs, errs


def test_final_nao_grava_ordem_para_pregao_ja_processado():
    """[C13] O book FUND já processou o pregão de entrada: o final recusa e não grava nada."""
    from tests.test_mecfund import FakeFeed
    C = "2028-01-30"
    lg = _run_to_final(C, [_ticket(symbol="AAA", p=0.6)], [_ticket(symbol="BBB", p=0.6)])
    entry = blind.load_packet(C, blind.cycle_status(lg.read(), C)["open"])["entry_date"]["US"]
    feed = FakeFeed()
    feed.cdi = {}
    mecfund.process(lg, "US", D(entry), feed)
    n = len(lg.read())
    try:
        blind.final(lg, C, adtv_fn=lambda m, d: {})
        raise AssertionError("final gravou ordens para um pregão passado")
    except monthly.CycleError as e:
        assert "pregão de entrada" in str(e)
    assert len(lg.read()) == n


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
