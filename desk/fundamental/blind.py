"""Etapas cegas do ciclo mensal dos traders do v2 (desenho aprovado, decisão 24, Seção 3).

Mesmo protocolo do domingo do v1.2 (`desk/sunday.py`, só leitura de funções):
- cada envio vai para o cofre fora do Drive; o ledger recebe só o compromisso SHA-256(sal + JSON canônico);
- no lock, o desk publica os tickets por LISTA DE CAMPOS (nada de p, p6, adjust_reason nem o p dos marcos);
- no fim da crítica, publica só os bear cases e o texto das objeções (o p_critico fica no cofre);
- no fim do update, publica só as retiradas;
- no final, abre o cofre, confere cada hash e grava tudo em claro, num único lote.

Etapas: rascunho → crítica (bear case + p_critico + p6_critico, e objeções às posições abertas do outro) →
update (só p e p6, com fato novo do bear case, ou retirada; escolha 4: sem re-crítica) → final.
O Wharlie orquestra: em cada etapa o compromisso dele entra no ledger antes de a Carren gerar o dela.
Um envio por trader por etapa (erro de validação não conta como envio).

No final, num único lote: revelação, p_cons, admissão, vagas, ordens nos books FUND, vendas decididas pelos
autores e o sorteio pareado do MEC-FUND (mesmo número de entradas, mesma proporção de estilos).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
from datetime import date
from pathlib import Path

from ..config import LOCAL_DIR
from ..ledger import Ledger
from ..sunday import _pack, _unpack, canonical, commitment   # só leitura (núcleo v1.2 congelado)
from . import monthly
from .monthly import CycleError, TRADERS, _sentences, cycles_dir, load_dossier, unsourced_numbers

STAGES = ("draft", "critique", "update")
OTHER = {"WB": "CM", "CM": "WB"}
TRADER_NAME = {"WB": "Wharlie Bunger", "CM": "Carren Muffet"}
ORCHESTRATOR = "WB"
BEAR_SENTENCES = (3, 5)
OBJECTION_SENTENCES = (1, 4)
PUBLIC_TICKET = ("ticket_id", "trader", "book", "market", "symbol", "pool", "in_pacote_w", "in_pacote_c", "thesis",
                 "variant_perception", "pre_mortem", "fair_value", "kill_criteria", "entry_metrics", "entry_flags",
                 "price_ref", "dossier_sha256")
PUBLIC_MILESTONE = ("key", "kind", "text", "metric", "op", "value", "variant")   # o p do autor fica no cofre
PUBLISHED = {"tickets_redacted.json": "draft", "bear_cases.json": "critique", "updates.json": "update"}


def vault_dir() -> Path:
    return Path(os.environ.get("ROBOTSTREET_VAULT_FUND", LOCAL_DIR / "vault_fund"))


def _utc() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today() -> str:
    return date.today().isoformat()


def _last_seq(events: list[dict]) -> int:
    return events[-1]["seq"] if events else 0


def _write_json(path: Path, obj) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, indent=1)
    path.write_text(text, encoding="utf-8")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _num(x, what: str, errs: list, lo: float = 0.01, hi: float = 0.99) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        errs.append(f"{what}: número obrigatório")
        return None
    if not lo <= v <= hi:
        errs.append(f"{what}: fora de [{lo}, {hi}]")
        return None
    return v


# ================================================================================================ estado (só do ledger)
def cycle_status(events: list[dict], cycle: str) -> dict:
    evs = [e for e in events if e["type"].startswith("monthly_") and e.get("cycle") == cycle]
    opened = next((e for e in evs if e["type"] == "monthly_open"), None)
    commits = {s: {} for s in STAGES}
    forfeits = {s: {} for s in STAGES}
    closed, final = {}, None
    for e in evs:
        if e["type"] == "monthly_commit":
            commits[e["stage"]][e["trader"]] = e
        elif e["type"] == "monthly_forfeit":
            forfeits[e["stage"]][e["trader"]] = e
        elif e["type"] == "monthly_stage_close":
            closed[e["stage"]] = e
        elif e["type"] == "monthly_final":
            final = e
    stage = None
    if opened and not final:
        stage = next((s for s in STAGES if s not in closed), "final")
    return {"cycle": cycle, "open": opened, "commits": commits, "forfeits": forfeits, "closed": closed,
            "final": final, "stage": stage}


def load_packet(cycle: str, opened: dict) -> dict:
    """O pacote, conferido contra o hash gravado na abertura."""
    raw = (cycles_dir() / cycle / "packet.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != opened["packet_sha256"]:
        raise CycleError(f"packet.json do ciclo {cycle} não confere com o hash do monthly_open")
    md = cycles_dir() / cycle / "packet.md"
    if opened.get("packet_md_sha256") and hashlib.sha256(md.read_bytes()).hexdigest() != opened["packet_md_sha256"]:
        raise CycleError(f"packet.md do ciclo {cycle} não confere com o hash do monthly_open")
    return json.loads(raw)


def public(cycle: str, name: str, status: dict | None = None) -> dict:
    """Arquivo publicado numa etapa, conferido contra o hash gravado no fechamento dela."""
    path = cycles_dir() / cycle / name
    if not path.exists():
        if status is not None and PUBLISHED[name] in status["closed"]:
            raise CycleError(f"{path} sumiu: a etapa {PUBLISHED[name]} já fechou e publicou este arquivo")
        return {}
    text = path.read_text(encoding="utf-8")
    if status is not None:
        close = status["closed"].get(PUBLISHED[name])
        if close and hashlib.sha256(text.encode("utf-8")).hexdigest() != close.get("published_sha256"):
            raise CycleError(f"{path} não confere com o hash gravado no fechamento da etapa")
    return json.loads(text)


def _vault_path(cycle: str, stage: str, trader: str, commit: str) -> Path:
    return vault_dir() / cycle / f"{stage}_{trader}_{commit[:16]}.vault"


def vault_read(cycle: str, commit: dict) -> dict:
    path = _vault_path(cycle, commit["stage"], commit["trader"], commit["commit"])
    if not path.exists():
        raise CycleError(f"cofre sem o envio {commit['stage']}/{commit['trader']} ({path})")
    box = _unpack(path.read_text(encoding="ascii"))
    if commitment(box["doc"], box["salt"]) != commit["commit"]:
        raise CycleError(f"o envio {commit['stage']}/{commit['trader']} no cofre não confere com o hash do ledger")
    return box


def vault_note(cycle: str, name: str, obj) -> Path:
    path = vault_dir() / cycle / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_pack(obj), encoding="ascii")
    return path


# ================================================================================================ quem envia
def _positions_of(packet: dict, trader: str) -> list[dict]:
    return [p for p in packet.get("positions", []) if p.get("author") == trader or trader in (p.get("authors") or [])]


def objectable(packet: dict, critic: str) -> list[dict]:
    """Posições abertas do outro trader em que o crítico não é coautor: são as que pedem objeção."""
    return [p for p in _positions_of(packet, OTHER[critic])
            if critic != p.get("author") and critic not in (p.get("authors") or [])]


def required(status: dict, stage: str, trader: str, packet: dict | None = None) -> bool:
    if stage == "draft":
        return True
    n = status["closed"].get("draft", {}).get("tickets_by_trader", {})
    if stage == "critique":
        other_pos = bool(packet and objectable(packet, trader))
        return n.get(OTHER[trader], 0) > 0 or other_pos
    return n.get(trader, 0) > 0     # update


def may_submit(status: dict, stage: str, trader: str, packet: dict | None = None) -> None:
    if not status["open"]:
        raise CycleError(f"ciclo {status['cycle']} não está aberto")
    if status["final"]:
        raise CycleError(f"ciclo {status['cycle']} já terminou")
    if status["stage"] != stage:
        raise CycleError(f"o ciclo está na etapa {status['stage']}, não em {stage}")
    if trader in status["commits"][stage]:
        raise CycleError(f"{TRADER_NAME[trader]} já enviou nesta etapa (um envio por etapa)")
    if trader in status["forfeits"][stage]:
        raise CycleError(f"{TRADER_NAME[trader]} perdeu o prazo desta etapa")
    orch = status["open"].get("orchestrator", ORCHESTRATOR)
    if (trader != orch and orch not in status["commits"][stage] and orch not in status["forfeits"][stage]
            and required(status, stage, orch, packet)):
        raise CycleError(f"{TRADER_NAME[orch]} orquestra o ciclo: o envio dele nesta etapa vai para o ledger antes do seu")


# ================================================================================================ validação
def public_ticket(t: dict) -> dict:
    out = {k: t[k] for k in PUBLIC_TICKET if k in t}
    out["milestones"] = [{k: m[k] for k in PUBLIC_MILESTONE if k in m} for m in t.get("milestones", [])]
    out["base_rate"] = {k: t["base_rate"][k] for k in ("p12", "admissao") if k in t.get("base_rate", {})}
    return out


def validate_critique(doc: dict, critic: str, cycle: str, status: dict, packet: dict):
    errs, warns = [], []
    pub = public(cycle, "tickets_redacted.json", status)
    targets = {t["ticket_id"]: t for t in pub.get("tickets", []) if t["trader"] == OTHER[critic]}
    out, seen = [], set()
    for i, c in enumerate(doc.get("critiques") or []):
        tid = c.get("ticket_id")
        if tid not in targets:
            errs.append(f"critiques[{i}]: {tid} não é ticket a criticar nesta etapa")
            continue
        if tid in seen:
            errs.append(f"{tid}: crítica repetida")
            continue
        seen.add(tid)
        pc = _num(c.get("p_critico"), f"{tid}.p_critico", errs)
        p6c = _num(c.get("p6_critico"), f"{tid}.p6_critico", errs)
        n_ms = len(targets[tid].get("milestones", []))
        mpc = c.get("milestones_p_critico")
        if not isinstance(mpc, list) or len(mpc) != n_ms:
            errs.append(f"{tid}.milestones_p_critico: lista com {n_ms} p (um por marco, na ordem do ticket)")
            mpc = []
        mpc = [_num(x, f"{tid}.milestones_p_critico[{j}]", errs) for j, x in enumerate(mpc)]
        bear = str(c.get("bear_case") or "").strip()
        if not bear:
            errs.append(f"{tid}.bear_case: obrigatório")
        else:
            n = _sentences(bear)
            if not BEAR_SENTENCES[0] <= n <= BEAR_SENTENCES[1]:
                errs.append(f"{tid}.bear_case: {n} frases (pedido: {BEAR_SENTENCES[0]} a {BEAR_SENTENCES[1]})")
            if not monthly.has_quantity(bear):      # ano ("em 2027") e contagem pequena ("3 trimestres") não contam
                errs.append(f"{tid}.bear_case: precisa de pelo menos um dado quantitativo do dossiê")
            t = targets[tid]
            d = load_dossier(cycle, t["market"], t["symbol"],
                             expect=packet["markets"].get(t["market"], {}).get("dossiers", {}).get(t["symbol"]))
            br, fv = t.get("base_rate") or {}, t.get("fair_value") or {}
            extra = [float(br.get(k) or 0) * 100 for k in ("p12", "p6", "admissao")] + \
                [float(fv.get("per_share") or 0), float(t.get("price_ref") or 0)] + \
                [float(k.get("value") or 0) * s for k in (t.get("kill_criteria") or []) for s in (1, 100)]
            miss = unsourced_numbers(bear, d or {}, tuple(extra))
            if miss:
                warns.append(f"{tid}: números do bear case sem fonte no dossiê: {', '.join(miss[:8])}")
        out.append({"ticket_id": tid, "p_critico": pc, "p6_critico": p6c, "milestones_p_critico": mpc,
                    "bear_case": bear})
    for tid in set(targets) - seen:
        errs.append(f"{tid}: sem crítica (o red team cobre TODOS os tickets do outro)")
    pos = {p["pos_id"]: p for p in objectable(packet, critic)}
    obj_out, oseen = [], set()
    for i, o in enumerate(doc.get("objections") or []):
        pid = o.get("pos_id")
        if pid not in pos:
            errs.append(f"objections[{i}]: {pid} não é posição aberta do outro trader")
            continue
        if pid in oseen:
            errs.append(f"{pid}: objeção repetida")
            continue
        oseen.add(pid)
        text = str(o.get("text") or "").strip()
        n = _sentences(text)
        if not text or not OBJECTION_SENTENCES[0] <= n <= OBJECTION_SENTENCES[1]:
            errs.append(f"{pid}.text: de {OBJECTION_SENTENCES[0]} a {OBJECTION_SENTENCES[1]} frases")
        p = _num(o.get("p"), f"{pid}.p", errs)
        obj_out.append({"pos_id": pid, "text": text, "p": p})
    for pid in set(pos) - oseen:
        errs.append(f"objections: falta a posição {pid} do outro trader (texto e p, mesmo que concorde com ela)")
    return {"critiques": out, "objections": obj_out, "trader": critic}, errs, warns


def validate_update(doc: dict, trader: str, cycle: str, own_draft: dict, status: dict):
    errs, warns = [], []
    mine = {t["ticket_id"]: t for t in own_draft.get("tickets", [])}
    bears = {b["ticket_id"] for b in public(cycle, "bear_cases.json", status).get("bear_cases", [])}
    out, seen = [], set()
    for i, u in enumerate(doc.get("updates") or []):
        tid = u.get("ticket_id")
        t = mine.get(tid)
        if not t:
            errs.append(f"updates[{i}]: {tid} não é ticket seu neste ciclo")
            continue
        if tid in seen:
            errs.append(f"{tid}: update repetido")
            continue
        seen.add(tid)
        act = u.get("action")
        locked = sorted(set(u) - {"ticket_id", "action", "p", "p6", "new_fact", "note"})
        if locked:
            errs.append(f"{tid}: o update só muda p e p6 ({', '.join(locked)} ficam travados no rascunho)")
        rec = {"ticket_id": tid, "action": act, "note": u.get("note")}
        if act == "keep":
            for k in ("p", "p6"):
                if u.get(k) is None:
                    continue
                try:
                    changed = abs(float(u[k]) - t[k]) > 1e-9
                except (TypeError, ValueError):
                    errs.append(f"{tid}.{k}: número obrigatório")
                    continue
                if changed:
                    errs.append(f"{tid}: mudar {k} é revise com fato novo, não keep")
            rec.update(p_post=t["p"], p6_post=t["p6"])
        elif act == "revise":
            fact = str(u.get("new_fact") or "").strip()
            if not fact:
                errs.append(f"{tid}: revise exige o fato novo trazido pelo bear case")
            if tid not in bears:
                errs.append(f"{tid}: sem bear case publicado não há fato novo: só keep ou withdraw")
            p = t["p"] if u.get("p") is None else _num(u.get("p"), f"{tid}.p", errs)
            p6 = t["p6"] if u.get("p6") is None else _num(u.get("p6"), f"{tid}.p6", errs)
            for k, v in (("p", p), ("p6", p6)):          # decisão 26: o bear case não aumenta a convicção
                if v is not None and v > t[k] + 1e-9:
                    errs.append(f"{tid}.{k}: o update só mantém ou baixa ({v} > {t[k]} do rascunho); "
                                "se o bear case não convenceu, use keep")
            if p is not None and p6 is not None and abs(p - t["p"]) < 1e-9 and abs(p6 - t["p6"]) < 1e-9:
                warns.append(f"{tid}: revise sem mudança: tratado como keep")
                rec.update(action="keep", p_post=t["p"], p6_post=t["p6"])
            else:
                rec.update(new_fact=fact, p_post=p, p6_post=p6)
        elif act == "withdraw":
            rec.update(p_post=t["p"], p6_post=t["p6"])
        else:
            errs.append(f"{tid}: action deve ser keep, revise ou withdraw")
            continue
        out.append(rec)
    for tid in set(mine) - seen:
        out.append({"ticket_id": tid, "action": "keep", "p_post": mine[tid]["p"], "p6_post": mine[tid]["p6"],
                    "note": "sem update: mantido"})
    return {"updates": out, "trader": trader}, errs, warns


# ================================================================================================ envio
def submit(lg: Ledger, cycle: str, stage: str, trader: str, doc: dict, model: str, raw: str | None = None) -> dict:
    """Valida, guarda no cofre e grava o compromisso. Devolve um resumo sem conteúdo (pode ser exibido)."""
    if trader not in TRADERS or stage not in STAGES:
        raise CycleError("trader deve ser WB ou CM; etapa: draft, critique ou update")
    events = lg.read()
    status = cycle_status(events, cycle)
    packet = load_packet(cycle, status["open"]) if status["open"] else None
    may_submit(status, stage, trader, packet)
    if stage == "draft":
        clean, errs, warns = monthly.validate_draft(doc, trader, packet, cycle, model)
    elif stage == "critique":
        clean, errs, warns = validate_critique(doc, trader, cycle, status, packet)
    else:
        own = vault_read(cycle, status["commits"]["draft"][trader])["doc"] if trader in status["commits"]["draft"] else {}
        clean, errs, warns = validate_update(doc, trader, cycle, own, status)
    if errs:
        lg.append_batch([{"type": "monthly_attempt_failed", "date": _today(), "ts_utc": _utc(), "cycle": cycle,
                          "stage": stage, "trader": trader, "errors": len(errs)}], expect_last_seq=_last_seq(events))
        return {"ok": False, "stage": stage, "trader": trader, "errors": errs, "warnings": warns}
    clean["model"] = model
    salt = secrets.token_hex(16)
    h = commitment(clean, salt)
    path = _vault_path(cycle, stage, trader, h)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_pack({"doc": clean, "salt": salt, "raw": raw, "warnings": warns}), encoding="ascii")
    ev = {"type": "monthly_commit", "date": _today(), "ts_utc": _utc(), "cycle": cycle, "stage": stage, "trader": trader,
          "commit": h}
    lg.append_batch([ev], expect_last_seq=_last_seq(events))
    return {"ok": True, "stage": stage, "trader": trader, "commit": h, "warnings": len(warns)}


def feedback(lg: Ledger, cycle: str, stage: str, trader: str) -> list[str]:
    """Avisos do próprio envio (podem citar números do ticket). Para o dono ler; nunca para o outro trader."""
    c = cycle_status(lg.read(), cycle)["commits"][stage].get(trader)
    if not c:
        raise CycleError(f"{trader} não enviou {stage}")
    return vault_read(cycle, c).get("warnings", [])


def forfeit(lg: Ledger, cycle: str, stage: str, trader: str, reason: str) -> dict:
    """Prazo perdido (decisão do Vitor): libera o outro trader e aplica o padrão da etapa a quem faltou."""
    if not str(reason or "").strip():
        raise CycleError("forfeit exige motivo")
    events = lg.read()
    status = cycle_status(events, cycle)
    if status["stage"] != stage:
        raise CycleError(f"o ciclo está na etapa {status['stage']}, não em {stage}")
    if trader in status["commits"][stage] or trader in status["forfeits"][stage]:
        raise CycleError(f"{TRADER_NAME[trader]} já enviou ou já perdeu o prazo nesta etapa")
    lg.append_batch([{"type": "monthly_forfeit", "date": _today(), "cycle": cycle, "stage": stage, "trader": trader,
                      "by": "Vitor", "reason": reason}], expect_last_seq=_last_seq(events))
    return {"cycle": cycle, "stage": stage, "forfeit": trader}


# ================================================================================================ fechamento das etapas
def advance(lg: Ledger, cycle: str, force: bool = False, reason: str | None = None) -> dict:
    events = lg.read()
    status = cycle_status(events, cycle)
    if not status["open"] or status["final"]:
        raise CycleError(f"ciclo {cycle} não está em andamento")
    stage = status["stage"]
    if stage == "final":
        raise CycleError("todas as etapas fechadas: rode o final")
    packet = load_packet(cycle, status["open"])
    need = [t for t in TRADERS if required(status, stage, t, packet)]
    missing = [t for t in need if t not in status["commits"][stage] and t not in status["forfeits"][stage]]
    if missing and not force:
        raise CycleError(f"faltam envios de {', '.join(TRADER_NAME[t] for t in missing)} na etapa {stage} "
                         f"(no prazo: advance --force --reason ..., e quem faltou fica com o padrão da etapa)")
    if missing and not str(reason or "").strip():
        raise CycleError("--force exige --reason (vai para o topo do relatório)")
    d = cycles_dir() / cycle
    ev = {"type": "monthly_stage_close", "date": _today(), "cycle": cycle, "stage": stage, "missing": missing,
          "forfeited": sorted(status["forfeits"][stage]), "forced_reason": reason if missing else None,
          "commits": {t: c["commit"] for t, c in status["commits"][stage].items()}}
    docs = {t: vault_read(cycle, c)["doc"] for t, c in status["commits"][stage].items()}
    if stage == "draft":
        tickets = [public_ticket(x) for t in TRADERS if t in docs for x in docs[t]["tickets"]]
        ev["tickets_by_trader"] = {t: sum(1 for x in tickets if x["trader"] == t) for t in TRADERS}
        ev["published_sha256"] = _write_json(d / "tickets_redacted.json", {"cycle": cycle, "tickets": tickets})
        (d / "tickets.md").write_text(tickets_markdown(cycle, tickets), encoding="utf-8")
    elif stage == "critique":
        bears = [{"ticket_id": c["ticket_id"], "critic": t, "bear_case": c["bear_case"]}
                 for t in TRADERS if t in docs for c in docs[t]["critiques"]]
        objs = [{"pos_id": o["pos_id"], "critic": t, "text": o["text"]} for t in TRADERS if t in docs
                for o in docs[t]["objections"]]
        ev["published_sha256"] = _write_json(d / "bear_cases.json", {"cycle": cycle, "bear_cases": bears,
                                                                    "objections": objs})
        (d / "bear_cases.md").write_text(bear_markdown(cycle, bears, objs), encoding="utf-8")
    else:
        pub = [{"ticket_id": u["ticket_id"], "trader": t, "action": "withdraw"} for t in TRADERS if t in docs
               for u in docs[t]["updates"] if u["action"] == "withdraw"]
        ev["published_sha256"] = _write_json(d / "updates.json", {"cycle": cycle, "withdrawn": pub})
    lg.append_batch([ev], expect_last_seq=_last_seq(events))
    return {"cycle": cycle, "closed": stage, "missing": missing, "next": cycle_status(lg.read(), cycle)["stage"]}


# ================================================================================================ final: revelação e p_cons
def reveal(lg: Ledger, cycle: str) -> tuple[list[dict], dict, list[dict]]:
    """Abre o cofre, confere os hashes e monta a linha final de cada ticket.

    Devolve (eventos monthly_reveal, documentos por etapa e trader, tickets finais). Sem crítica (o crítico perdeu o
    prazo), o p_critico vale a base rate do pool do ticket: o crítico ausente não ajuda nem atrapalha além da taxa
    histórica, e o ticket fica marcado."""
    events = lg.read()
    status = cycle_status(events, cycle)
    if status["stage"] != "final":
        raise CycleError(f"o ciclo está na etapa {status['stage']}")
    batch, docs = [], {s: {} for s in STAGES}
    for s in STAGES:
        for t, c in status["commits"][s].items():
            box = vault_read(cycle, c)
            docs[s][t] = box["doc"]
            batch.append({"type": "monthly_reveal", "date": _today(), "cycle": cycle, "stage": s, "trader": t,
                          "commit": c["commit"], "salt": box["salt"], "doc": box["doc"]})
    crit = {c["ticket_id"]: c for t in TRADERS for c in docs["critique"].get(t, {}).get("critiques", [])}
    upd = {u["ticket_id"]: u for t in TRADERS for u in docs["update"].get(t, {}).get("updates", [])}
    finals = []
    for t in TRADERS:
        for tk in docs["draft"].get(t, {}).get("tickets", []):
            tid = tk["ticket_id"]
            u = upd.get(tid, {"action": "keep", "p_post": tk["p"], "p6_post": tk["p6"]})
            c = crit.get(tid)
            br = tk["base_rate"]
            pc = c["p_critico"] if c else br["p12"]
            p6c = c["p6_critico"] if c else br["p6"]
            rec = {"ticket_id": tid, "trader": t, "book": tk["book"], "market": tk["market"], "symbol": tk["symbol"],
                   "pool": tk["pool"], "fora_do_pacote": tk.get("fora_do_pacote", False), "p_pre": tk["p"], "p6_pre": tk["p6"], "p_critico": pc, "p6_critico": p6c,
                   "critic_missing": c is None, "action": u["action"], "new_fact": u.get("new_fact"),
                   "p_post": u["p_post"], "p6_post": u["p6_post"], "base_rate": br,
                   "p_cons": round((u["p_post"] + pc) / 2, 4), "p6_cons": round((u["p6_post"] + p6c) / 2, 4),
                   "milestones": [{**m, "p_critico": (c["milestones_p_critico"][j] if c else None)}
                                  for j, m in enumerate(tk["milestones"])]}
            rec["edge"] = round(rec["p_cons"] - br["p12"], 4)
            rec["admissible"] = u["action"] != "withdraw" and rec["p_cons"] >= br["admissao"] - 1e-9
            finals.append(rec)
    return batch, docs, finals


# ================================================================================================ final: vagas e ordens
MAX_ENTRIES_MONTH1 = 8
TRADER_STYLE = {"WB": "W", "CM": "C"}


def _tiebreak(cycle: str, key: str) -> str:
    return hashlib.sha256(f"{cycle}|{key}".encode()).hexdigest()


def sell_fraction(decisions: dict[str, str], authors: list[str]) -> float:
    """Fração da posição a vender. Cada autor responde pela sua parte (atribuição 50/50 na posição dos dois):
    VENDER = 1, TRIM = metade, MANTER = 0; autor sem decisão conta como MANTER."""
    from .mecfund import AUTHOR_TRIM
    value = {"VENDER": 1.0, "TRIM": AUTHOR_TRIM, "MANTER": 0.0}
    authors = [a for a in authors if a] or sorted(decisions)
    f = [value[decisions.get(a, "MANTER")] for a in authors]
    return round(sum(f) / len(f), 4) if f else 0.0


def allocate(cycle: str, finals: list[dict], book, month1: bool, sectors: dict[str, str]) -> tuple[list[dict], list[dict]]:
    """Escolhe as entradas de um book FUND (plano, Seção 4). Devolve (grupos escolhidos, registro dos demais).

    - Mesmo ativo pelos dois traders: uma posição, os tickets admissíveis dos dois como autores (50/50).
    - Vagas: 12 − posições − ordens pendentes; no ciclo de montagem, no máximo 8 entradas.
    - Cada trader com ticket admissível tem 1 vaga reservada (o melhor edge dele); sem ticket admissível, a vaga
      fica para o outro. O resto vai por maior edge (p_cons − base rate), desempate por sorteio com semente.
    - Teto setorial de 30% na entrada, com o peso de 1/10 por entrada, como no MEC-FUND."""
    prm = book.params
    free = prm["max_positions"] - len(book.positions) - len(book.pending)
    cap = max(0, min(free, MAX_ENTRIES_MONTH1) if month1 else free)
    held = {p.symbol for p in book.positions.values()} | {o["symbol"] for o in book.pending.values()}
    groups: dict[str, dict] = {}
    log = []
    for r in finals:
        if not r["admissible"]:
            continue
        if r["symbol"] in held:
            log.append({"symbol": r["symbol"], "ticket_id": r["ticket_id"], "status": "passed",
                        "reason": "já há posição ou ordem no ativo"})
            continue
        g = groups.setdefault(r["symbol"], {"symbol": r["symbol"], "tickets": [], "edge": -1.0})
        g["tickets"].append(r)
        g["edge"] = max(g["edge"], r["edge"])
    for g in groups.values():
        g["authors"] = sorted({r["trader"] for r in g["tickets"]})
        g["sector"] = sectors.get(g["symbol"], "")
    order = sorted(groups.values(), key=lambda g: (-g["edge"], _tiebreak(cycle, g["symbol"])))
    nav = book.nav or book.capital
    sec_w: dict[str, float] = {}
    for p in book.positions.values():
        sec_w[p.sector] = sec_w.get(p.sector, 0.0) + p.qty * (p.last_close or p.entry) / nav
    chosen: list[dict] = []

    def take(g, why) -> bool:
        if g in chosen or len(chosen) >= cap:
            return False
        sec = g["sector"]
        if sec and sec_w.get(sec, 0.0) + prm["weight"] > prm["sector_cap"] + 1e-9:
            g.setdefault("blocked", f"setor {sec} passaria de {prm['sector_cap']:.0%}")
            return False
        chosen.append(g)
        g["slot"] = why
        if sec:
            sec_w[sec] = sec_w.get(sec, 0.0) + prm["weight"]
        return True

    best = {t: next((g for g in order if t in g["authors"]), None) for t in TRADERS}
    for t in sorted(TRADERS, key=lambda t: (-(best[t]["edge"] if best[t] else -9), _tiebreak(cycle, f"vaga|{t}"))):
        if any(t in g["authors"] for g in chosen):      # já entrou como autor (nome dos dois): a vaga dele está dada
            continue
        for g in (g for g in order if t in g["authors"]):
            if take(g, f"vaga reservada de {TRADER_NAME[t]}"):
                break
    for g in order:
        take(g, "maior edge")
    for g in order:
        if g not in chosen:
            why = g.get("blocked") or (f"sem vaga ({cap} entrada(s) neste ciclo)" if len(chosen) >= cap else "não escolhido")
            for r in g["tickets"]:
                log.append({"symbol": g["symbol"], "ticket_id": r["ticket_id"], "status": "passed", "reason": why})
    return chosen, log


def final(lg: Ledger, cycle: str, adtv_fn=None) -> dict:
    """Fecha o ciclo num único lote: revelação, ordens dos books FUND, vendas decididas pelos autores, sorteio pareado
    do MEC-FUND (mesmo número de entradas e mesma proporção de estilos) e o evento monthly_final."""
    from . import mecfund
    adtv_fn = adtv_fn or mecfund.adtv
    events = lg.read()
    status = cycle_status(events, cycle)
    packet = load_packet(cycle, status["open"])
    st = mecfund.replay(events)
    for m, mk in packet["markets"].items():      # ordem para um pregão já processado seria pulada: não grava nada
        b = st.books.get(mk["book"])
        if b is not None and b.last_date is not None and b.last_date >= packet["entry_date"][m]:
            raise CycleError(f"{mk['book']} já processou o pregão de entrada {packet['entry_date'][m]} "
                             f"(marcado até {b.last_date}): o final não grava ordens para um pregão passado")
    batch, docs, finals = reveal(lg, cycle)
    orders, mec, sells, per_market = [], [], [], {}
    for m, mk in packet["markets"].items():
        bk = mk["book"]
        if bk not in st.books:
            raise CycleError(f"{bk} não está aberto no ledger: rode `mecfund init --books {bk}` antes do final")
        book = st.books[bk]
        as_of = date.fromisoformat(packet["screen_as_of"][m])
        fm = [r for r in finals if r["market"] == m]
        sectors = {}
        for r in fm:
            d = load_dossier(cycle, m, r["symbol"], expect=mk["dossiers"].get(r["symbol"])) or {}
            sectors[r["symbol"]] = (d.get("screen") or {}).get("sector") or ""
        chosen, log = allocate(cycle, fm, book, packet["month1"], sectors)
        liq = adtv_fn(m, as_of)
        for k, g in enumerate(chosen, 1):
            lead = max(g["tickets"], key=lambda r: (r["edge"], _tiebreak(cycle, r["ticket_id"])))
            orders.append({"type": "order", "book": bk, "date": _today(), "order_id": f"{bk}-{cycle}-{k}-{g['symbol']}",
                           "cycle": cycle, "symbol": g["symbol"], "pool": lead["pool"], "sector": g["sector"],
                           "entry_date": packet["entry_date"][m], "cost_rate": mecfund.cost_per_side(m, liq.get(g["symbol"], 0.0)),
                           "slot": g["slot"],
                           "meta": {"cycle": cycle, "authors": g["authors"], "tickets": [r["ticket_id"] for r in g["tickets"]],
                                    "p_cons": {r["ticket_id"]: r["p_cons"] for r in g["tickets"]},
                                    "edge": g["edge"]}})
        # estilo de cada entrada pelo autor (W do Wharlie, C da Carren); ativo dos dois conta meio a meio
        n = len(chosen)
        w_share = sum(sum(TRADER_STYLE[a] == "W" for a in g["authors"]) / len(g["authors"]) for g in chosen)
        mix_w = round(w_share / n, 4) if n else None
        per_market[m] = {"entries": n, "mix_w": mix_w, "passed": log,
                         "chosen": [{"symbol": g["symbol"], "authors": g["authors"], "edge": g["edge"], "slot": g["slot"]}
                                    for g in chosen]}
        mb = f"MEC-FUND-{m}"
        if n and mb in st.books:
            pk = monthly.pools_dir() / f"{m}_{as_of.isoformat()}.csv"
            drawn = mecfund.plan(st, mb, pk, as_of, liq, {"W": mix_w, "C": round(1 - mix_w, 4)}, n,
                                 date.fromisoformat(cycle))
            mec += drawn
            got = sum(1 for o in drawn if o["type"] == "order")
            per_market[m]["mec_fund"] = {"n": n, "mix_w": mix_w, "orders": got}
            if got < n:     # decisão 26: aceito em janeiro (o MEC-FUND já tem posições; vagas ou candidatos faltam)
                per_market[m]["mec_fund"]["note"] = (f"{got} ordem(ns) para {n} entrada(s) do FUND: faltaram vagas ou "
                                                     "candidatos no MEC-FUND (a comparação pareada fica parcial neste mês)")
        elif mb in st.books:
            per_market[m]["mec_fund"] = {"n": 0, "note": "o book compartilhado não admitiu nada: o MEC-FUND não sorteia"}
    # decisões dos autores sobre as posições abertas (executadas na abertura seguinte); posição de dois autores:
    # cada um decide a sua metade (fração vendida = média das decisões; quem não decidiu conta como MANTER)
    pos_info = {p["pos_id"]: p for p in packet.get("positions", [])}
    reviews = []
    by_pos: dict[str, dict] = {}
    for t in TRADERS:
        for rv in docs["draft"].get(t, {}).get("reviews", []) or []:
            reviews.append({"trader": t, "pos_id": rv["pos_id"], "decision": rv["decision"], "p_updated": rv["p_updated"],
                            "reason": rv.get("reason")})
            by_pos.setdefault(rv["pos_id"], {})[t] = rv
    for pid, decs in by_pos.items():
        info = pos_info[pid]
        authors = info.get("authors") or [info.get("author")]
        pos = st.books[info["book"]].positions.get(pid)
        authors = (pos.meta.get("authors") if pos else None) or authors
        frac = sell_fraction({t: d["decision"] for t, d in decs.items()}, authors)
        if frac > 0 and pos and pos.sell_on:
            reviews.append({"pos_id": pid, "note": f"venda já marcada para {pos.sell_on[0]} ({pos.sell_on[2]}): "
                                                   "a decisão do ciclo não grava segunda venda"})
        elif frac > 0 and pos:
            m = st.books[info["book"]].market
            out = [a for a in authors if decs.get(a, {}).get("decision") == "VENDER"] if frac < 1 else []
            sells.append({"type": "sell_order", "book": info["book"], "date": _today(), "pos_id": pid,
                          "exec_date": packet["entry_date"][m], "kind": "autor", "fraction": frac, "cycle": cycle,
                          **({"exit_authors": out} if out else {}),
                          "by": sorted(decs), "reason": " | ".join(f"{t}: {d['decision']} ({d.get('reason')})"
                                                                   for t, d in sorted(decs.items()))})
    objections = []
    for t in TRADERS:
        for o in docs["critique"].get(t, {}).get("objections", []):
            info = pos_info.get(o["pos_id"], {})
            m = st.books[info["book"]].market if info.get("book") in st.books else None
            objections.append(dict(o, critic=t, symbol=info.get("symbol"), market=m,
                                   entry_date=packet["entry_date"].get(m) if m else None,
                                   base_rate_p12=(packet["markets"].get(m, {}).get("base_rates", {})
                                                  .get("universo", {}).get("p12") if m else None)))
    nothing = {t: docs["draft"].get(t, {}).get("nothing", []) for t in TRADERS}
    forced = [{"stage": s, "missing": e["missing"], "forfeited": e.get("forfeited"), "reason": e.get("forced_reason")}
              for s, e in status["closed"].items() if e["missing"] or e.get("forfeited")]
    fin = {"type": "monthly_final", "date": _today(), "cycle": cycle, "tickets": finals, "markets": per_market,
           "reviews": reviews, "objections": objections, "nothing": nothing, "forced": forced,
           "orders": [o["order_id"] for o in orders], "mec_fund_orders": [o["order_id"] for o in mec if o["type"] == "order"],
           "sells": [s["pos_id"] for s in sells]}
    written = lg.append_batch(batch + orders + sells + mec + [fin], expect_last_seq=_last_seq(events))
    report = cycles_dir() / cycle / "report.md"
    report.write_text(report_markdown(cycle, packet, docs, fin), encoding="utf-8")
    return {"cycle": cycle, "events": len(written), "orders": len(orders), "sells": len(sells),
            "mec_fund_orders": len(fin["mec_fund_orders"]), "report": str(report),
            "admissible": sum(1 for r in finals if r["admissible"]), "tickets": len(finals)}


def report_markdown(cycle: str, packet: dict, docs: dict, fin: dict) -> str:
    L = [f"# Relatório do ciclo mensal {cycle}", ""]
    if fin["forced"]:
        L += ["> **Etapas fechadas com envio faltando (revisão do Vitor):**"]
        L += [f"> - {f['stage']}: faltou {', '.join(TRADER_NAME[t] for t in f['missing']) or '—'}; perdeu o prazo: "
              f"{', '.join(TRADER_NAME[t] for t in f['forfeited'] or []) or '—'}; motivo: {f['reason'] or '—'}" for f in fin["forced"]]
        L.append("")
    for m, x in fin["markets"].items():
        L += [f"## {packet['markets'][m]['book']}", ""]
        L += [f"- **Entra:** {g['symbol']} ({' + '.join(TRADER_NAME[a] for a in g['authors'])}; edge {g['edge']:+.3f}; {g['slot']})"
              for g in x["chosen"]] or ["- Nenhuma entrada."]
        L += [f"- Não entra: {r['ticket_id']} ({r['reason']})" for r in x["passed"]]
        mf = x.get("mec_fund")
        if mf:
            L.append(f"- MEC-FUND: {mf.get('n')} sorteio(s)" + (f", {mf['mix_w']:.0%} do Pool W" if mf.get("mix_w") is not None else "")
                     + (f" ({mf['note']})" if mf.get("note") else ""))
        L.append("")
    L += ["## Tickets", "", "| Ticket | Pool | p pré | p_critico | p pós | p_cons | Linha | Edge | Update | Admissível |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for r in fin["tickets"]:
        L.append(f"| {r['ticket_id']} | {r['pool']}{' (fora do pacote)' if r.get('fora_do_pacote') else ''} | {r['p_pre']} | {r['p_critico']}{' (sem crítica)' if r['critic_missing'] else ''} "
                 f"| {r['p_post']} | {r['p_cons']} | {r['base_rate']['admissao']} | {r['edge']:+.3f} | {r['action']} | "
                 f"{'sim' if r['admissible'] else 'não'} |")
    if not fin["tickets"]:
        L.append("| — | | | | | | | | | |")
    L += ["", "## Fazer nada", ""]
    L += [f"- {TRADER_NAME[t]}, {x.get('book')}: {x.get('reason')} (melhor rejeitado: {x.get('best_rejected') or '—'})"
          for t, xs in fin["nothing"].items() for x in xs] or ["- —"]
    L += ["", "## Posições abertas", ""]
    L += [f"- {r['pos_id']}: {r['decision']} ({TRADER_NAME[r['trader']]}, p atualizado {r['p_updated']}): {r['reason']}"
          for r in fin["reviews"]] or ["- Nenhuma."]
    L += [f"- Objeção de {TRADER_NAME[o['critic']]} a {o['pos_id']} (p {o['p']}): {o['text']}" for o in fin["objections"]]
    L += ["", "## Bear cases e updates", ""]
    crit = {c["ticket_id"]: c for t in TRADERS for c in docs["critique"].get(t, {}).get("critiques", [])}
    for r in fin["tickets"]:
        c = crit.get(r["ticket_id"])
        L.append(f"- **{r['ticket_id']}**: {c['bear_case'] if c else '— (sem crítica)'} | update: {r['action']}"
                 + (f" ({r['new_fact']})" if r.get("new_fact") else ""))
    return "\n".join(L) + "\n"


# ================================================================================================ textos publicados
def tickets_markdown(cycle: str, tickets: list[dict]) -> str:
    L = [f"# Tickets do ciclo {cycle}: versão do red team (sem p, p6 nem ajuste)", ""]
    if not tickets:
        L.append("Nenhum ticket neste ciclo.")
    for t in tickets:
        fv = t.get("fair_value") or {}
        L += [f"## {t['ticket_id']} ({TRADER_NAME[t['trader']]}, {t['book']}, pool {t['pool']})", "",
              f"- Tese: {t.get('thesis')}",
              f"- Variant perception: {t.get('variant_perception')}",
              f"- Preço justo: {fv.get('per_share')} por ação ({fv.get('method')}); preço de referência {t.get('price_ref')}",
              f"- Base rate do pool: p12 {t['base_rate'].get('p12')}, linha de admissão {t['base_rate'].get('admissao')}",
              f"- Kill criteria: {json.dumps(t.get('kill_criteria'), ensure_ascii=False)}",
              "- Marcos (na ordem do milestones_p_critico): " + ("; ".join(
                  f"{j}. {m.get('text')} [{m.get('metric')} {m.get('op')} {m.get('value')}]"
                  f"{' (padronizado)' if m.get('kind') == 'standard' else ' (variante)' if m.get('variant') else ''}"
                  for j, m in enumerate(t["milestones"], 1)) or "nenhum"),
              f"- Pre-mortem: {t.get('pre_mortem')}",
              f"- Dossiê: {t['market']}/{t['symbol']} (sha256 {str(t.get('dossier_sha256'))[:12]}…)", ""]
    return "\n".join(L) + "\n"


def bear_markdown(cycle: str, bears: list[dict], objs: list[dict]) -> str:
    L = [f"# Bear cases do ciclo {cycle}", "", "O p_critico e o p6_critico ficam no cofre até o final do ciclo.", ""]
    for b in bears:
        L += [f"## {b['ticket_id']} (crítico: {TRADER_NAME[b['critic']]})", "", b["bear_case"] or "—", ""]
    if objs:
        L += ["## Objeções às posições abertas", ""]
        L += [f"- {o['pos_id']} ({TRADER_NAME[o['critic']]}): {o['text']}" for o in objs]
    return "\n".join(L) + "\n"


def fund_positions(events: list[dict]) -> list[dict]:
    """Posições abertas dos books FUND, para as páginas de revisão do pacote (com autores e ticket de origem)."""
    from . import mecfund
    st = mecfund.replay(events)
    out = []
    for b in st.books.values():
        if b.kind != "fund":
            continue
        for p in b.positions.values():
            out.append({"pos_id": p.pos_id, "book": b.book, "symbol": p.symbol, "authors": p.meta.get("authors", []),
                        "tickets": p.meta.get("tickets", []), "entry_date": p.entry_date, "entry": p.entry,
                        "last_close": p.last_close, "exit_date": p.exit_date, "sell_on": p.sell_on})
    return out


# ================================================================================================ linha de comando
def check_submit_path(path, cycle: str) -> Path:
    """O arquivo do envio fica fora do repositório (Drive), da pasta pública do ciclo e da pasta dos dossiês: lá a
    Carren (ou o Drive) poderia ler o rascunho do Wharlie antes do fechamento da etapa."""
    from ..config import REPO_ROOT
    p = Path(path).resolve()
    for root in (REPO_ROOT, cycles_dir(), monthly.dossiers_dir(cycle, "BR").parent):   # = carren_fund.dossier_root
        r = Path(root).resolve()
        if p == r or r in p.parents:
            raise CycleError(f"o envio não pode ficar em {r}: grave o JSON fora do Drive (ex.: na pasta temporária)")
    return p


def status_text(lg: Ledger, cycle: str) -> str:
    """Situação do ciclo sem conteúdo: etapa, quem enviou, quem perdeu o prazo."""
    st = cycle_status(lg.read(), cycle)
    if not st["open"]:
        return f"ciclo {cycle}: não aberto"
    L = [f"ciclo {cycle}: etapa {st['stage'] or 'encerrado'}"]
    for s in STAGES:
        sent = ", ".join(TRADER_NAME[t] for t in st["commits"][s]) or "ninguém"
        lost = ", ".join(TRADER_NAME[t] for t in st["forfeits"][s])
        L.append(f"  {s}: enviou {sent}" + (f"; perdeu o prazo: {lost}" if lost else "")
                 + (" (fechada)" if s in st["closed"] else ""))
    return "\n".join(L)


def main(argv=None) -> int:
    import argparse
    from .mecfund import LEDGER_PATH
    ap = argparse.ArgumentParser(prog="python -m desk.fundamental.blind", description="Ciclo mensal cego do Fundamental v2")
    ap.add_argument("--ledger", default=str(LEDGER_PATH))
    sub = ap.add_subparsers(dest="cmd", required=True)
    o = sub.add_parser("open")
    o.add_argument("cycle")
    o.add_argument("--screen", action="append", required=True, help="MERCADO=AAAA-MM-DD (uma vez por mercado)")
    o.add_argument("--month1", action="store_true", default=None,
                   help="ciclo de montagem (sem a opção, vem do ledger; tem de bater com ele)")
    o.add_argument("--force", action="store_true", help="abre fora da agenda (screen ou month1); exige --reason")
    o.add_argument("--reason")
    s = sub.add_parser("submit", help="envio do Wharlie (arquivo JSON fora do Drive)")
    s.add_argument("cycle")
    s.add_argument("stage", choices=STAGES)
    s.add_argument("file")
    s.add_argument("--model", default="claude-opus-5-5")
    c = sub.add_parser("carren")
    c.add_argument("cycle")
    c.add_argument("stage", choices=STAGES)
    a = sub.add_parser("advance")
    a.add_argument("cycle")
    a.add_argument("--force", action="store_true")
    a.add_argument("--reason")
    f = sub.add_parser("forfeit")
    f.add_argument("cycle")
    f.add_argument("stage", choices=STAGES)
    f.add_argument("trader", choices=TRADERS)
    f.add_argument("--reason", required=True)
    w = sub.add_parser("feedback", help="avisos do próprio envio do Wharlie")
    w.add_argument("cycle")
    w.add_argument("stage", choices=STAGES)
    t = sub.add_parser("status")
    t.add_argument("cycle")
    x = sub.add_parser("final")
    x.add_argument("cycle")
    args = ap.parse_args(argv)
    lg = Ledger(args.ledger)
    if args.cmd == "open":
        scr = {k: date.fromisoformat(v) for k, v in (x.split("=", 1) for x in args.screen)}
        res = monthly.open_cycle(lg, date.fromisoformat(args.cycle), scr, positions=fund_positions(lg.read()),
                                 month1=args.month1, force=args.force, reason=args.reason,
                                 progress=lambda m, i, n, sym: print(f"{m} {i}/{n}", flush=True) if i % 25 == 0 or i == n else None)
    elif args.cmd == "submit":
        doc = json.loads(check_submit_path(args.file, args.cycle).read_text(encoding="utf-8"))
        res = submit(lg, args.cycle, args.stage, "WB", doc, args.model)
    elif args.cmd == "carren":
        from . import carren_fund
        res = carren_fund.run_stage(lg, args.cycle, args.stage)
    elif args.cmd == "advance":
        res = advance(lg, args.cycle, force=args.force, reason=args.reason)
    elif args.cmd == "forfeit":
        res = forfeit(lg, args.cycle, args.stage, args.trader, args.reason)
    elif args.cmd == "final":
        res = final(lg, args.cycle)
    elif args.cmd == "feedback":
        res = feedback(lg, args.cycle, args.stage, "WB")
    else:
        print(status_text(lg, args.cycle))
        return 0
    print(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    return 0 if not (isinstance(res, dict) and res.get("ok") is False) else 1


if __name__ == "__main__":
    raise SystemExit(main())
