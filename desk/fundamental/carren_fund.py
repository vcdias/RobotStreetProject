"""Ponte com a Carren Muffet (Gemini via Antigravity) no ciclo mensal do Fundamental v2.

Igual à ponte do domingo do v1.2 (`desk/carren.py`): o Wharlie orquestra, então a resposta da Carren nunca passa
pela tela dele. Este módulo monta o prompt, chama o `agy`, extrai o JSON, envia a `blind.submit` e devolve só o
resumo (hash e contagens). A resposta bruta vai para o cofre junto com o envio. Se o desk recusar, tenta mais uma
vez com a lista de erros, e os erros ficam no cofre (podem citar ativos e números da Carren).

A Carren lê a pasta do projeto e a pasta dos dossiês do ciclo (fora do Drive, via --add-dir). O cofre não entra.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from ..carren import AGY, AgyFailure, agy_model_args, agy_model_label, extract_json, run_agy   # núcleo v1.2
from ..config import REPO_ROOT
from ..ledger import Ledger
from . import blind
from .monthly import cycles_dir, dossiers_dir

TIMEOUT_S = 1500           # o rascunho levou 14 min no ensaio de 2026-12-04
MODEL = agy_model_label()   # o que de fato roda: --model fixado por ROBOTSTREET_CM_MODEL, ou o padrão do agy
SECTION = {"draft": "1", "critique": "2", "update": "3"}

HEADER = """Você é Carren Muffet, trader do Fundamental v2 do RobotStreet (paper trading, horizonte de 12 meses).
Seu estilo é o C: valor (FCF yield e earnings yield) com rentabilidade, baixa alavancagem e o filtro contra value trap.
Seu colega e adversário é o Wharlie Bunger, estilo W (ROIC, crescimento de receita, estabilidade de margem).
Os dois decidem juntos os books FUND-BR e FUND-US. O chefe do desk é o Vitor.
Não execute comandos de terminal. Não crie nem edite arquivos. Leia os arquivos indicados.
Nenhum número pode vir da sua memória: use só o pacote e os dossiês. Número citado que não estiver no dossiê vira aviso.
Responda SOMENTE com um bloco ```json``` no formato da seção {sec} de cycles_fund/SCHEMA.md, sem texto fora dele.
Ciclo: {cycle}.
"""

STAGE_TEXT = {
    "draft": """Etapa: RASCUNHO CEGO.
Leia FUNDAMENTAL_FRONT_v2_APROVADO.md (Seções 4 e 5), cycles_fund/SCHEMA.md e {cdir}/{cycle}/packet.md.
Os dossiês estão em {ddir}/BR e {ddir}/US ({{ATIVO}}.md): só os nomes dos pacotes W e C e os ativos das posições
abertas. Tickets novos SÓ de nomes da tabela do pacote (pacotes W e C; decisão 28): nome do seu pacote C usa a base
rate do Pool C; nome só no pacote W vale a mais alta entre a base rate do Pool C e a do universo. Nome fora dos
pacotes é recusado.
Proponha até {max_tickets} tickets por mercado. Parta da base rate do pool (no pacote) e declare em adjust_reason
por que o seu p difere dela. Revise cada posição aberta sua, se houver. Se nenhum nome valer a vaga num mercado,
registre "nothing" com o motivo e o melhor rejeitado: fazer nada é uma decisão legítima.
Marcos (decisão 29): NÃO envie "milestones". Em "standard_milestones" dê um p para cada marco padronizado da seção
"Marcos padronizados do ticket" do dossiê, com a métrica como chave (ex.: {{"revenue_ttm_yoy": 0.55,
"operating_margin": 0.50}}); o desk monta a métrica, o operador e o limite. Eles são pontuados contra 0,50 fixo.
Opcional: no máximo UM "variant_milestone" (text, metric, op, value, p) que teste a sua variant perception no
próximo balanço; ele é pontuado contra o p do Wharlie para o mesmo marco.
Limites que o desk confere: variant_perception em UMA frase só; tese em até 4 frases; todo número do texto copiado
do dossiê (dívida líquida negativa pode ser citada como caixa líquido).""",
    "critique": """Etapa: RED TEAM.
Leia {cdir}/{cycle}/tickets.md: são os tickets do Wharlie, sem o p, o p6 e o ajuste dele. Leia o dossiê de cada
um em {ddir}/{{BR|US}}/{{ATIVO}}.md. Para cada ticket listado abaixo, escreva o bear case (3 a 5 frases, com pelo
menos um dado quantitativo do dossiê: recebíveis crescendo mais que a receita, diluição, margem, alavancagem…) e
dê às cegas o seu p_critico, o p6_critico e um p para cada marco do ticket (milestones_p_critico: um p por marco,
na ordem numerada em tickets.md, com os padronizados primeiro e o variante, se houver, por último).
Critique TODOS. Tickets: {tickets}.
Posições abertas do Wharlie que pedem objeção: {positions}. O p da objeção é a probabilidade de o ativo bater o
índice em 5 p.p. ou mais nos próximos 252 pregões, a partir da abertura de entrada deste ciclo (não do horizonte
original da posição).""",
    "update": """Etapa: UPDATE.
Leia {cdir}/{cycle}/bear_cases.md: são as críticas do Wharlie aos seus tickets (o p_critico dele fica secreto).
Seus tickets, como você os enviou (inclusive o seu p e o seu p6):
{own}
Os dossiês estão em {ddir}/{{BR|US}}/{{ATIVO}}.md.
Para cada ticket: keep, revise (muda só p e p6, citando em new_fact o fato novo que o bear case trouxe; sem fato
novo, sem mudança) ou withdraw. Tese, preço justo, kill criteria e marcos ficam travados.""",
}


def _rel(path) -> str:
    try:
        return path.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def dossier_root(cycle: str):
    return dossiers_dir(cycle, "BR").parent


def build_prompt(lg: Ledger, cycle: str, stage: str) -> str:
    status = blind.cycle_status(lg.read(), cycle)
    packet = blind.load_packet(cycle, status["open"])
    ctx = {"cycle": cycle, "cdir": _rel(cycles_dir()), "ddir": dossier_root(cycle).as_posix(),
           "max_tickets": packet["max_tickets"], "tickets": "", "positions": "", "own": ""}
    if stage == "critique":
        pub = blind.public(cycle, "tickets_redacted.json", status)
        ctx["tickets"] = ", ".join(t["ticket_id"] for t in pub.get("tickets", []) if t["trader"] == "WB") or "nenhum"
        ctx["positions"] = ", ".join(p["pos_id"] for p in blind.objectable(packet, "CM")) or "nenhuma"
    elif stage == "update":
        own = blind.vault_read(cycle, status["commits"]["draft"]["CM"])["doc"]["tickets"]
        keep = ("ticket_id", "book", "symbol", "p", "p6", "adjust_reason", "thesis", "variant_perception", "base_rate",
                "fair_value", "price_ref", "pre_mortem", "kill_criteria", "milestones")
        ctx["own"] = json.dumps([{k: t.get(k) for k in keep} for t in own], ensure_ascii=False, indent=1)
    return HEADER.format(sec=SECTION[stage], cycle=cycle) + "\n" + STAGE_TEXT[stage].format(**ctx)


def call_agy(prompt: str, cycle: str | list[str]) -> str:
    inside = not os.path.isabs(_rel(cycles_dir()))     # pasta dos ciclos dentro do projeto: já coberta
    extra = [] if inside else ["--add-dir", str(cycles_dir())]
    for c in ([cycle] if isinstance(cycle, str) else cycle):
        extra += ["--add-dir", str(dossier_root(c))]
    return run_agy([str(AGY), "-p", prompt, "--mode", "plan", *agy_model_args(), "--add-dir", str(REPO_ROOT),
                    *extra, "--print-timeout", f"{TIMEOUT_S}s"], TIMEOUT_S)


def run_stage(lg: Ledger, cycle: str, stage: str, caller=None) -> dict:
    """Gera e envia o documento da Carren na etapa. Saída sem conteúdo (hash, contagens e o número de erros)."""
    status = blind.cycle_status(lg.read(), cycle)
    packet = blind.load_packet(cycle, status["open"]) if status["open"] else None
    if status["stage"] == stage and not blind.required(status, stage, "CM", packet):
        return {"stage": stage, "skipped": "a Carren não tem nada a enviar nesta etapa"}
    blind.may_submit(status, stage, "CM", packet)   # ordem e envio único ANTES de gerar qualquer resposta
    caller = caller or (lambda pr: call_agy(pr, cycle))
    prompt = build_prompt(lg, cycle, stage)
    tries, agy_failures = [], []
    for attempt in range(2):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        try:
            raw = caller(prompt)
        except AgyFailure as e:   # a falha não é da Carren: mesma pergunta de novo, diagnóstico no cofre
            blind.vault_note(cycle, f"carren_{stage}_agy_{stamp}_{attempt}.vault", {"failure": e.kind, **e.diag})
            agy_failures.append(e.kind)
            continue
        try:
            doc = extract_json(raw)
        except (ValueError, json.JSONDecodeError) as e:
            res = {"ok": False, "errors": [f"JSON inválido: {e}"]}
        else:
            res = blind.submit(lg, cycle, stage, "CM", doc, MODEL, raw=raw)
        if not res.get("ok"):
            blind.vault_note(cycle, f"carren_{stage}_failed_{stamp}_{attempt}.vault", {"raw": raw, "errors": res.get("errors")})
            tries.append(len(res.get("errors") or []))
            prompt = prompt + "\n\nO desk recusou a resposta anterior com estes erros; corrija e responda de novo:\n- " + \
                "\n- ".join(res.get("errors") or [])
            continue
        # o resumo que o orquestrador vê não traz o número de avisos (as tentativas ficam no ledger)
        return {k: res[k] for k in ("ok", "stage", "trader", "commit")} | {"attempts": attempt + 1} |             ({"agy_failures": agy_failures} if agy_failures else {})
    return {"ok": False, "stage": stage, "errors_per_attempt": tries, "agy_failures": agy_failures,
            "note": "sem envio aceito em duas tentativas; erros e diagnósticos do agy estão no cofre "
                    "(carren_*_failed_*.vault, carren_*_agy_*.vault) e podem ser lidos depois do final"}


# ================================================================================================ revisões de domingo
REVIEW_TEXT = """Etapa: REVISÃO EXTRAORDINÁRIA das suas posições (passo curto de domingo).
A vigilância do desk abriu revisão nas posições abaixo. Para cada uma, decida MANTER, VENDER ou TRIM (vende metade),
com o seu p atualizado (probabilidade de a posição bater o índice em 5 p.p. ou mais no horizonte original de 12
meses) e o motivo, citando o gatilho. Os dossiês do ciclo de origem estão em {ddir}.
Responda SOMENTE com um bloco ```json``` no formato:
{{"decisions": [{{"pos_id": "...", "decision": "MANTER", "p_updated": 0.45, "reason": "..."}}]}}

{items}"""


def run_reviews(lg: Ledger, caller=None) -> dict:
    """Decisões da Carren sobre as revisões abertas das posições dela. Saída sem conteúdo."""
    from . import reviews
    rv = {k: r for k, r in reviews.open_reviews(lg.read()).items() if "CM" in r["authors"] and "CM" not in r["decisions"]}
    if not rv:
        return {"skipped": "a Carren não tem revisão aberta"}
    first = [k for k, r in rv.items() if "WB" in r["authors"] and "WB" not in r["decisions"]]
    if first:   # o orquestrador decide antes: a decisão dele não pode depender da dela (fica em claro no ledger)
        return {"ok": False, "errors": [f"o Wharlie decide primeiro as posições dos dois: {', '.join(first)}"]}
    cycles = sorted({(r["tickets"] or ["?"])[0][:10] for r in rv.values()})
    prompt = HEADER.split("Responda SOMENTE")[0] + "\n" + REVIEW_TEXT.format(
        ddir="; ".join(f"{c}: {dossier_root(c).as_posix()}" for c in cycles), items=reviews.markdown(rv, "CM"))
    caller = caller or (lambda pr: call_agy(pr, cycles))
    tries, agy_failures = [], []
    for attempt in range(2):
        try:
            raw = caller(prompt)
        except AgyFailure as e:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
            blind.vault_note(cycles[0], f"carren_reviews_agy_{stamp}_{attempt}.vault", {"failure": e.kind, **e.diag})
            agy_failures.append(e.kind)
            continue
        try:
            doc = extract_json(raw)
        except (ValueError, json.JSONDecodeError) as e:
            res = {"ok": False, "errors": [f"JSON inválido: {e}"]}
        else:
            res = reviews.decide(lg, "CM", doc, MODEL)
        if res.get("ok"):
            return res | {"attempts": attempt + 1}
        tries.append(len(res.get("errors") or []))
        prompt += "\n\nO desk recusou a resposta anterior com estes erros; corrija e responda de novo:\n- " + \
            "\n- ".join(res.get("errors") or [])
    return {"ok": False, "errors_per_attempt": tries, "agy_failures": agy_failures}
