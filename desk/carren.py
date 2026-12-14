"""Ponte com a Carren Muffet (Gemini via Antigravity) no ciclo de domingo.

O Wharlie orquestra, então a resposta da Carren nunca passa pela tela dele: este módulo monta o prompt,
chama o `agy`, extrai o JSON, envia ao `sunday.submit` e devolve só o resumo (hash e contagens).
A resposta bruta vai para o cofre junto com o envio. Se o desk recusar, tenta mais uma vez com a lista
de erros (que não contém p).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from . import sunday
from .config import REPO_ROOT
from .ledger import Ledger

AGY = Path(os.environ.get("ROBOTSTREET_AGY", Path(os.environ.get("LOCALAPPDATA", "")) / "agy" / "bin" / "agy.exe"))
TIMEOUT_S = 1500          # 2026-12-08: igual ao v2 (o rascunho da Carren levou 14 min no ensaio do v2)
SECTION = {"draft": "1", "critique": "2", "update": "3", "recritique": "4"}

HEADER = """Você é Carren Muffet, trader B do RobotStreet (paper trading): mean reversion em tendência, setup C (recuo).
Seu colega e adversário é o Wharlie Bunger (setup W, rompimento). O chefe do desk é o Vitor.
Não execute comandos de terminal. Não use busca na web (search_web) nem ferramentas externas. Não crie nem edite arquivos.
Leia apenas os arquivos indicados na pasta do projeto.
Nenhum número pode vir da sua memória nem da web: use só o pacote congelado (incluindo Macro e Microestrutura), as base rates e o Rulebook.
Responda SOMENTE com um bloco ```json``` no formato da seção {sec} de cycles/SCHEMA.md, sem texto fora dele.
Ciclo: domingo {cycle}.
"""

STAGE_TEXT = {
    "draft": """Etapa: RASCUNHO CEGO (Rulebook v1.2, Seção 7, passos 0 a 3 e 8).
Leia RULEBOOK_v1.2.md (Seções 5, 6 e 7), base_rates/SETUPS.md, base_rates/DECISAO_admissao.md e
{cdir}/{cycle}/packet.md (o JSON completo está em {cdir}/{cycle}/packet.json).
Seus books: CM-BR e CM-US. Escreva o outlook macro (BR e US, usando apenas os números do bloco Macro congelado no
pacote, com 2 a 3 previsões verificáveis exclusivamente sobre SPY, BOVA11, ^VIX, USDBRL ou CDI — de preferência com
os campos series, op e level), preencha TODOS os shadow_forecasts sorteados no pacote (obrigatório mesmo em FAZER NADA),
revise cada posição aberta sua (MANTER ou VENDER, com p atualizado), e proponha até 3 tickets por book no setup C, só
entre ativos do universo da semana (de preferência os candidatos C do pacote, onde a base rate se aplica; FIIs não são
elegíveis). Parta da taxa histórica da célula: p_base é o seu p sem o macro, dp_macro o ajuste macro
(|dp_macro| ≤ 0,05); o desk soma os dois. Declare o ajuste sobre a taxa histórica em adjust_reason. Na B3, informe
earnings_source e earnings_date, se houver. Se não houver trade bom num book, registre FAZER NADA em "nothing" com o
motivo e o melhor candidato rejeitado. Escreva post-mortem de cada trade seu fechado desde o último ciclo. FAZER NADA
é uma decisão legítima: não force trade.""",
    "critique": """Etapa: RED TEAM (Rulebook v1.2, Seção 7, passo 5).
Leia {cdir}/{cycle}/tickets.md: são os tickets do Wharlie, sem o p dele. Para cada ticket listado abaixo,
registre o seu p_critico (partindo da mesma taxa histórica da célula, informada no ticket) e escreva o
Steelman do Stop: o caminho mais provável até o stop em até 25 pregões, com pelo menos 1 dado quantitativo novo
(tirado do pacote, das base rates ou do ledger), 2 a 4 frases, sem veredito. Critique TODOS os tickets listados.
Se achar um resultado da empresa dentro da janela de blackout que o dono não declarou, informe em earnings_claim.
Tickets: {tickets}.""",
    "update": """Etapa: UPDATE (Rulebook v1.2, Seção 7, passo 6).
Leia {cdir}/{cycle}/steelman.md: são as críticas do Wharlie aos seus tickets (o p_critico dele fica secreto).
Seus tickets, como você os enviou (inclusive o seu p):
{own}
Para cada ticket: keep, revise (só citando em new_fact o fato novo que o red team trouxe; sem fato novo, sem
mudança de p; p_post nunca pode subir em relação ao rascunho) ou withdraw. Mudar banda, stop ou alvo faz o Wharlie
dar um novo p_critico.""",
    "recritique": """Etapa: RE-CRÍTICA (Rulebook v1.2, Seção 7, passo 6).
O Wharlie mudou os níveis destes tickets: veja {cdir}/{cycle}/updates.json e {cdir}/{cycle}/tickets.md.
Registre um novo p_critico para a versão final de cada um. Tickets: {tickets}.""",
}


def extract_json(text: str) -> dict:
    blocks = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.S)
    for b in reversed(blocks):
        try:
            return json.loads(b)
        except json.JSONDecodeError:
            continue
    i, j = text.find("{"), text.rfind("}")
    if i >= 0 and j > i:
        return json.loads(text[i:j + 1])
    raise ValueError("resposta sem JSON")


def build_prompt(led: Ledger, cycle: str, stage: str) -> str:
    status = sunday.cycle_status(led.read(), cycle)
    ctx = {"cycle": cycle, "tickets": "", "own": "", "cdir": cycles_rel()}
    if stage == "critique":
        pub = sunday._public(cycle, "tickets_redacted.json")
        ctx["tickets"] = ", ".join(t["ticket_id"] for t in pub.get("tickets", []) if t["trader"] == "WB") or "nenhum"
    elif stage == "recritique":
        upd = sunday._public(cycle, "updates.json")
        ctx["tickets"] = ", ".join(x["ticket_id"] for x in upd.get("recritique", []) if x["trader"] == "WB") or "nenhum"
    elif stage == "update":
        own = sunday._vault_read(cycle, status["commits"]["draft"]["CM"])["doc"]["tickets"]
        keep = ("ticket_id", "book", "symbol", "band", "stop", "target", "p_base", "dp_macro", "p", "adjust_reason", "thesis",
                "ref_close", "atr14", "m", "rr", "base_rate", "ev")
        ctx["own"] = json.dumps([{k: t.get(k) for k in keep} for t in own], ensure_ascii=False, indent=1)
    return HEADER.format(sec=SECTION[stage], cycle=cycle) + "\n" + STAGE_TEXT[stage].format(**ctx)


def cycles_rel() -> str:
    """Caminho da pasta pública dos ciclos como a Carren o vê (relativo ao projeto, se estiver dentro dele)."""
    d = sunday.cycles_dir().resolve()
    try:
        return d.relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        return d.as_posix()


class AgyFailure(RuntimeError):
    """O agy não devolveu resposta utilizável (timeout, erro ao iniciar, saída vazia, ou código ≠ 0 sem JSON).
    `diag` vai para o cofre, nunca para a tela do orquestrador: stdout/stderr podem conter pedaços da resposta."""

    def __init__(self, kind: str, diag: dict):
        super().__init__(kind)
        self.kind, self.diag = kind, diag


def _tail(x, n: int = 4000) -> str:
    if x is None:
        return ""
    if isinstance(x, bytes):
        x = x.decode("utf-8", "replace")
    return x[-n:]


def agy_model_args() -> list[str]:
    """`--model` fixado por ROBOTSTREET_CM_MODEL (ex.: gemini-4-neon-high; `agy models` lista os nomes).
    Sem a variável, o agy usa o padrão dele, que pode mudar sem aviso."""
    m = os.environ.get("ROBOTSTREET_CM_MODEL", "").strip()
    return ["--model", m] if m else []


def agy_model_label() -> str:
    m = os.environ.get("ROBOTSTREET_CM_MODEL", "").strip()
    return f"agy --model {m}" if m else "agy, modelo padrão (não fixado)"


def run_agy(cmd: list[str], timeout_s: int) -> str:
    """Roda o agy e devolve o stdout. Levanta AgyFailure se ele estourar o tempo, não iniciar, não responder
    nada (ex.: quando tenta rodar um comando de terminal no modo headless), ou sair com código ≠ 0 sem JSON
    válido no stdout (evita que banner de erro do CLI polua o prompt de retry da Carren)."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout_s + 60)
    except subprocess.TimeoutExpired as e:
        raise AgyFailure("timeout", {"timeout_s": timeout_s + 60, "stdout_tail": _tail(e.stdout),
                                     "stderr_tail": _tail(e.stderr)}) from None
    except OSError as e:
        raise AgyFailure("não iniciou", {"error": f"{type(e).__name__}: {e}"}) from None
    if not (r.stdout or "").strip():
        raise AgyFailure(f"saída vazia (código {r.returncode})", {"returncode": r.returncode,
                                                                 "stderr_tail": _tail(r.stderr)})
    if r.returncode != 0:
        try:
            extract_json(r.stdout)
        except (ValueError, json.JSONDecodeError):
            raise AgyFailure(f"erro do agy (código {r.returncode})", {"returncode": r.returncode,
                                                                      "stdout_tail": _tail(r.stdout),
                                                                      "stderr_tail": _tail(r.stderr)}) from None
    return r.stdout


def call_agy(prompt: str) -> str:
    inside = not Path(cycles_rel()).is_absolute()
    extra = [] if inside else ["--add-dir", str(sunday.cycles_dir())]
    return run_agy([str(AGY), "-p", prompt, "--mode", "plan", *agy_model_args(), "--add-dir", str(REPO_ROOT),
                    *extra, "--print-timeout", f"{TIMEOUT_S}s"], TIMEOUT_S)


def run_stage(led: Ledger, cycle: str, stage: str, caller=call_agy) -> dict:
    """Gera e envia o documento da Carren na etapa. Saída sem conteúdo (só hash, contagens e erros estruturais)."""
    status = sunday.cycle_status(led.read(), cycle)
    if status["stage"] == stage and not sunday.required(status, stage, "CM"):
        return {"stage": stage, "skipped": "a Carren não tem nada a enviar nesta etapa"}
    sunday.may_submit(status, stage, "CM")   # ordem e envio único ANTES de gerar qualquer resposta
    prompt = build_prompt(led, cycle, stage)
    tries, agy_failures = [], []
    for attempt in range(2):
        stamp = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}_a{attempt + 1}"
        try:
            raw = caller(prompt)
        except AgyFailure as e:   # a falha não é da Carren: mesma pergunta de novo, diagnóstico no cofre
            sunday.vault_note(cycle, f"carren_{stage}_agy_{stamp}.vault", {"failure": e.kind, **e.diag})
            agy_failures.append(e.kind)
            continue
        try:
            doc = extract_json(raw)
        except (ValueError, json.JSONDecodeError) as e:
            res = {"ok": False, "errors": [f"JSON inválido: {e}"]}
        else:
            res = sunday.submit(led, cycle, stage, "CM", doc, raw=raw)
        if not res.get("ok"):
            # erros podem citar ativos e níveis da Carren: vão para o cofre, não para a tela do orquestrador
            sunday.vault_note(cycle, f"carren_{stage}_failed_{stamp}.vault", {"raw": raw, "errors": res.get("errors")})
            tries.append(len(res.get("errors") or []))
            prompt = prompt + "\n\nO desk recusou a resposta anterior com estes erros; corrija e responda de novo:\n- " + \
                "\n- ".join(res.get("errors") or [])
            continue
        return res | {"attempts": attempt + 1} | ({"agy_failures": agy_failures} if agy_failures else {})
    return {"ok": False, "stage": stage, "errors_per_attempt": tries, "agy_failures": agy_failures,
            "note": "sem envio aceito em duas tentativas; erros e diagnósticos do agy estão no cofre "
                    "(carren_*_failed_*.vault, carren_*_agy_*.vault) e podem ser lidos depois do final"}
