"""Ciclo de domingo (Rulebook v1.2, Seção 7): pacote → rascunhos cegos → lock → red team → update →
re-crítica → final check → ordens (books dos traders e de consenso).

Cegueira. A Carren lê a pasta do projeto inteira, inclusive o ledger. Por isso, até o final do ciclo,
nada com p entra no repositório:
- cada envio vai para o cofre (fora do Drive) e o ledger recebe só o compromisso SHA-256(sal + JSON canônico),
  sem contagens — o sal impede adivinhar o p pelo hash;
- no lock, o desk publica os tickets por LISTA DE CAMPOS PERMITIDOS (nada de p, Δp_macro, ajuste, EV, gap);
- no fim do red team, publica só os textos do Steelman; no fim do update, só retiradas e níveis novos;
- no final, abre o cofre, confere cada hash contra o ledger e grava tudo em claro, junto com as ordens,
  num único lote atômico.

Ordem. O Wharlie (Claude) orquestra o ciclo: em cada etapa cega o compromisso dele entra no ledger antes de a
Carren gerar o dela. Um envio por trader por etapa (erro de validação não conta como envio).

Limite conhecido (red team da Carren, 2026-12-02): o cofre fica na mesma conta do Windows em que o Wharlie roda
os comandos. A codificação do cofre evita leitura acidental, não um orquestrador desonesto: contra ele a
cegueira é procedimental, garantida pela ordem dos compromissos no ledger e pela auditoria do Vitor.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import re
import secrets
import zlib
from datetime import date, timedelta
from pathlib import Path

from . import admission, calendars, engine, mechanical
from .base_rates import cost_per_side
from .books import State, replay, summary
from .config import LOCAL_DIR, REPO_ROOT
from .ledger import Ledger

TRADERS = ("WB", "CM")
OTHER = {"WB": "CM", "CM": "WB"}
TRADER_NAME = {"WB": "Wharlie Bunger", "CM": "Carren Muffet"}
TRADER_SETUP = {"WB": "W", "CM": "C"}
TRADER_BOOKS = {"WB": {"BR": "WB-BR", "US": "WB-US"}, "CM": {"BR": "CM-BR", "US": "CM-US"}}
CONS_BOOK = {"BR": "CONS-BR", "US": "CONS-US"}
STAGES = ("draft", "critique", "update", "recritique")
MAX_TICKETS_PER_BOOK = 3
DP_MACRO_MAX = 0.05
PRED_HORIZON_DAYS = 28
SHADOW_QUOTA = {"US": 3, "BR": 2}
SHADOW_MAX = 5
VERIFIABLE_SERIES = ("SPY", "BOVA11", "^VIX", "USDBRL", "CDI")
_PRED_SERIES_RE = re.compile(r"(?:^|[^A-Za-z0-9_])(SPY|BOVA11|\^?VIX|USDBRL|CDI)(?:[^A-Za-z0-9_]|$)", re.I)
_PRED_OPS = (">", ">=", "<", "<=")
PUBLIC_TICKET = ("ticket_id", "trader", "book", "market", "symbol", "setup", "thesis", "band", "stop", "target",
                 "kill_criteria", "pre_mortem", "cls", "sector", "adtv20", "tier", "regime", "ref_close", "atr14", "m",
                 "rr", "signal_fired", "l_rule", "grid_cell", "loss_avg_r_used", "earnings", "entry_date", "micro")
PUBLIC_BASE_RATE = ("regime", "tier", "p", "ci90", "n")
PUBLISHED = {"tickets_redacted.json": "draft", "steelman.json": "critique", "updates.json": "update"}


def cycles_dir() -> Path:
    return Path(os.environ.get("ROBOTSTREET_CYCLES", REPO_ROOT / "cycles"))


def vault_dir() -> Path:
    return Path(os.environ.get("ROBOTSTREET_VAULT", LOCAL_DIR / "vault"))


class CycleError(RuntimeError):
    pass


# ----------------------------------------------------------------------------- utilidades

def canonical(doc) -> str:
    return json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def commitment(doc, salt: str) -> str:
    return hashlib.sha256((salt + canonical(doc)).encode("utf-8")).hexdigest()


def _pack(obj) -> str:
    return base64.b64encode(zlib.compress(canonical(obj).encode("utf-8"))).decode("ascii")


def _unpack(s: str):
    return json.loads(zlib.decompress(base64.b64decode(s)).decode("utf-8"))


def _sentences(text: str) -> int:
    return len([x for x in re.split(r"(?<=[.!?])\s+", (text or "").strip()) if x.strip()])


def _r(x, n=4):
    return None if x is None else round(float(x), n)


def _num(x, what: str, errs: list, lo: float | None = None, hi: float | None = None) -> float | None:
    """Converte para float finito; erro de formato ou fora de (lo, hi) vira mensagem, não exceção."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        errs.append(f"{what}: número inválido ({x!r})")
        return None
    if isinstance(x, bool) or not math.isfinite(v):
        errs.append(f"{what}: número inválido ({x!r})")
        return None
    if (lo is not None and not v > lo) or (hi is not None and not v < hi):
        errs.append(f"{what}: fora de ({lo}, {hi})")
        return None
    return v


def _iso(x, what: str, errs: list) -> str | None:
    try:
        return date.fromisoformat(str(x)).isoformat()
    except ValueError:
        errs.append(f"{what}: data inválida ({x!r}); use AAAA-MM-DD")
        return None


def _write_json(path: Path, obj) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, indent=1)
    path.write_text(text, encoding="utf-8")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ----------------------------------------------------------------------------- shadow forecasts e números sem fonte

def _draw_shadow_candidates(cycle: str, markets: dict) -> list[dict]:
    """Sorteia por hash independente até 5 candidatos (3 US + 2 BR, ou o que houver) para shadow forecasts
    obrigatórios (Item 1, decisão 2026-12-08). Não revela nada sobre o sorteio do Baseline Mecânico."""
    by_mkt: dict[str, list[tuple[str, dict]]] = {}
    for mkt, M in markets.items():
        seen_sym = set()
        pool = []
        for c in M.get("candidates") or []:
            if c.get("cls") == "FII":
                continue
            stop, ref, tgt = c.get("default_stop"), c.get("close"), c.get("default_target")
            if not (stop and ref and tgt and 0 < stop < ref < tgt):
                continue
            sym = c["symbol"]
            h = hashlib.sha256(f"shadow|{cycle}|{mkt}|{c['setup']}|{sym}".encode()).hexdigest()
            u = (M.get("universe") or {}).get(sym) or {}
            rec = {
                "shadow_id": f"{cycle}-SH-{mkt}-{c['setup']}-{sym}",
                "market": mkt, "symbol": sym, "setup": c["setup"],
                "close": ref, "atr14": c.get("atr14"), "band": c.get("band"),
                "stop": stop, "target": tgt, "m": c.get("default_m", 2.0), "rr": c.get("default_rr", 2.0),
                "regime": M.get("regime", "all"), "tier": c.get("tier") or u.get("tier", "all"),
                "entry_date": M.get("entry_date"), "base_rate_default": c.get("base_rate_default"),
            }
            pool.append((h, sym, rec))
        pool.sort(key=lambda x: x[0])
        uniq = []
        for h, sym, rec in pool:
            if sym not in seen_sym:
                seen_sym.add(sym)
                uniq.append((h, rec))
        by_mkt[mkt] = uniq

    chosen, leftover = [], []
    for mkt in ("US", "BR"):
        q = SHADOW_QUOTA.get(mkt, 2)
        items = by_mkt.get(mkt, [])
        chosen.extend(rec for _, rec in items[:q])
        leftover.extend(items[q:])
    for mkt, items in by_mkt.items():
        if mkt not in ("US", "BR"):
            leftover.extend(items)
    if len(chosen) < SHADOW_MAX and leftover:
        leftover.sort(key=lambda x: x[0])
        chosen.extend(rec for _, rec in leftover[:SHADOW_MAX - len(chosen)])
    return chosen[:SHADOW_MAX]


_STRIP_RE = re.compile(
    r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b|"
    r"\b[A-Z]{3,5}\d{1,2}F?\b|\b(?:MM|MA|EMA|SMA|ATR|ADTV|RSI)\d+\b|"
    r"\b\d+[dD]\b|\b\d+(?:[.,]\d+)?[rR]\b|\b[mk]\s*=\s*\d+(?:[.,]\d+)?\b"
)
_NUM_RE = re.compile(r"(?<![A-Za-z0-9_])-?\d+(?:[.,]\d+)?(?![A-Za-z0-9_])")
_TRIVIAL_NUMS = {0, 1, 2, 3, 4, 5, 25, 100} | set(range(2020, 2036))


def _collect_numbers(obj, out: list[float]) -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        v = float(obj)
        if math.isfinite(v):
            out.append(v)
            if -5.0 <= v <= 5.0:
                out.append(v * 100.0)
    elif isinstance(obj, dict):
        for v in obj.values():
            _collect_numbers(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _collect_numbers(v, out)


def unsourced_numbers(text: str, source_obj, extra: list[float] | None = None) -> list[str]:
    """Devolve números citados no texto livre que não batem (na precisão escrita) com os números do escopo
    relevante congelado (`source_obj`, não o pacote inteiro — evita falso negativo por colisão com ~2.950 ativos)."""
    if not text:
        return []
    allowed: list[float] = []
    _collect_numbers(source_obj, allowed)
    if extra:
        allowed.extend(float(x) for x in extra if x is not None and not isinstance(x, bool) and math.isfinite(float(x)))
    cleaned = _STRIP_RE.sub(" ", text)
    bad = []
    for tok in _NUM_RE.findall(cleaned):
        norm = tok.replace(",", ".")
        try:
            v = float(norm)
        except ValueError:
            continue
        av = abs(v)
        if "." not in norm and int(av) in _TRIVIAL_NUMS:
            continue
        dec = len(norm.split(".")[1]) if "." in norm else 0
        tol = 0.5 * (10.0 ** -dec) + 1e-9
        if any(abs(v - a) <= tol or abs(av - abs(a)) <= tol for a in allowed):
            continue
        if tok not in bad:
            bad.append(tok)
    return bad


# ----------------------------------------------------------------------------- estado do ciclo (só do ledger)

def cycle_events(events: list[dict], cycle: str) -> list[dict]:
    return [e for e in events if e["type"].startswith("cycle_") and e.get("cycle") == cycle]


def cycle_status(events: list[dict], cycle: str) -> dict:
    evs = cycle_events(events, cycle)
    opened = next((e for e in evs if e["type"] == "cycle_open"), None)
    commits: dict[str, dict[str, dict]] = {s: {} for s in STAGES}
    order: dict[str, list[str]] = {s: [] for s in STAGES}
    forfeits: dict[str, dict[str, dict]] = {s: {} for s in STAGES}
    closed: dict[str, dict] = {}
    final = None
    for e in evs:
        if e["type"] == "cycle_commit":
            commits[e["stage"]][e["trader"]] = e
            order[e["stage"]].append(e["trader"])
        elif e["type"] == "cycle_forfeit":
            forfeits[e["stage"]][e["trader"]] = e
        elif e["type"] == "cycle_stage_close":
            closed[e["stage"]] = e
        elif e["type"] == "cycle_final":
            final = e
    stage = None
    if opened and not final:
        stage = next((s for s in STAGES if s not in closed), "final")
    return {"cycle": cycle, "open": opened, "commits": commits, "order": order, "forfeits": forfeits,
            "closed": closed, "final": final, "stage": stage}


def _load_packet(cycle: str, opened: dict) -> dict:
    path = cycles_dir() / cycle / "packet.json"
    text = path.read_text(encoding="utf-8")
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != opened["packet_sha256"]:
        raise CycleError(f"{path} não confere com o hash gravado no cycle_open")
    return json.loads(text)


def _public(cycle: str, name: str, status: dict | None = None) -> dict:
    """Arquivo publicado numa etapa, conferido contra o hash gravado no fechamento dela."""
    path = cycles_dir() / cycle / name
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    if status is not None:
        close = status["closed"].get(PUBLISHED[name])
        if close and hashlib.sha256(text.encode("utf-8")).hexdigest() != close.get("published_sha256"):
            raise CycleError(f"{path} não confere com o hash gravado no fechamento da etapa")
    return json.loads(text)


def _vault_path(cycle: str, stage: str, trader: str, commit: str) -> Path:
    return vault_dir() / cycle / f"{stage}_{trader}_{commit[:16]}.vault"


def _vault_read(cycle: str, commit: dict) -> dict:
    path = _vault_path(cycle, commit["stage"], commit["trader"], commit["commit"])
    if not path.exists():
        raise CycleError(f"cofre sem o envio {commit['stage']}/{commit['trader']} ({path})")
    box = _unpack(path.read_text(encoding="ascii"))
    if commitment(box["doc"], box["salt"]) != commit["commit"]:
        raise CycleError(f"o envio {commit['stage']}/{commit['trader']} no cofre não confere com o hash do ledger")
    return box


def vault_note(cycle: str, name: str, obj) -> Path:
    """Guarda no cofre (codificado) algo que não pode aparecer na tela antes do final."""
    path = vault_dir() / cycle / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_pack(obj), encoding="ascii")
    return path


# ----------------------------------------------------------------------------- abertura e pacote

def _position_view(b, p, market: str, asof: date) -> dict:
    peq = engine.p_equilibrium(p.last_close, p.stop, p.target) if p.last_close else None
    left = len(calendars.sessions(market, calendars.next_session(market, asof), date.fromisoformat(p.time_stop_date)))
    return {"book": b.book, "pos_id": p.pos_id, "symbol": p.symbol, "setup": p.setup, "entry_date": p.entry_date,
            "entry": p.entry, "qty": p.qty, "stop": _r(p.stop), "initial_stop": _r(p.initial_stop), "target": _r(p.target),
            "last_close": p.last_close, "p_at_entry": p.p, "p_eq": _r(peq), "time_stop_date": p.time_stop_date,
            "sessions_left": left, "pending_stop": p.pending_stop, "sell_on": p.sell_on, "frozen": p.frozen,
            "r_now": _r((p.last_close - p.entry) / (p.entry - p.initial_stop), 2) if p.last_close else None}


def _past_post_mortems(events: list[dict], limit_loss: int = 3, limit_win: int = 2) -> dict:
    out = {t: [] for t in TRADERS}
    for e in events:
        if e["type"] == "cycle_reveal" and e.get("stage") == "draft":
            for pm in e["doc"].get("post_mortems", []):
                out[e["trader"]].append(pm | {"cycle": e["cycle"]})
    res = {}
    for t, pms in out.items():
        losses = [x for x in pms if x.get("result") == "perda"][-limit_loss:]
        wins = [x for x in pms if x.get("result") == "ganho"][-limit_win:]
        matrix = {f"{q}/{r}": sum(1 for x in pms if x.get("decision_quality") == q and x.get("result") == r)
                  for q in ("boa", "ruim") for r in ("ganho", "perda")}
        res[t] = {"recent": losses + wins, "matrix": matrix}
    return res


def build_packet(st: State, events: list[dict], cycle: date, scans: dict[str, dict], orchestrator: str) -> dict:
    prev_open = [e for e in events if e["type"] == "cycle_open" and e["cycle"] < cycle.isoformat()]
    since = prev_open[-1]["cycle"] if prev_open else "0000-00-00"
    markets = {}
    for mkt, scan in scans.items():
        asof = date.fromisoformat(scan["asof"])
        books = []
        for b in st.books.values():
            if b.market != mkt:
                continue
            if b.last_date and b.last_date < scan["asof"]:
                raise CycleError(f"{b.book} processado só até {b.last_date}; rode `desk.py daily` até {scan['asof']} antes")
            if b.last_date and b.last_date > scan["asof"]:
                raise CycleError(f"{b.book} já processou {b.last_date}, depois do domingo {cycle}: o ciclo chegou tarde")
            if b.kind == "mechanical":   # o Baseline fica fora do pacote: os rascunhos não veem o robô
                continue
            sm = summary(b)
            sm["positions"] = [_position_view(b, p, mkt, asof) for p in b.positions.values()]
            sm["closed_since_last_cycle"] = [c for c in b.closed if c["date"] > since]
            books.append(sm)
        markets[mkt] = {**{k: scan.get(k) for k in ("asof", "universe_asof", "universe_lookahead", "universe_size", "regime",
                                                      "regime_label", "macro", "blackout_window", "stale_symbols", "candidates",
                                                      "base_rates", "universe", "earnings_us", "earnings_synced")},
                        "entry_date": calendars.next_session(mkt, cycle).isoformat(), "books": books}
    return {"cycle": cycle.isoformat(), "orchestrator": orchestrator,
            "previous_cycle": None if since == "0000-00-00" else since, "markets": markets,
            "shadow_candidates": _draw_shadow_candidates(cycle.isoformat(), markets),
            "post_mortems": _past_post_mortems(events),
            "rules": {"max_tickets_per_book": MAX_TICKETS_PER_BOOK, "ev_min": admission.EV_MIN, "dp_macro_max": DP_MACRO_MAX,
                      "time_stop_sessions": 25, "setups": TRADER_SETUP, "verifiable_series": list(VERIFIABLE_SERIES)}}


def open_cycle(ledger: Ledger, cycle: date, scan_fn, orchestrator: str = "WB", markets=("BR", "US")) -> dict:
    if cycle.weekday() != 6:
        raise CycleError(f"{cycle} não é domingo")
    events = ledger.read()
    if not events:
        raise CycleError("ledger vazio: rode `desk.py ledger-init` antes")
    if cycle_status(events, cycle.isoformat())["open"]:
        raise CycleError(f"ciclo {cycle} já aberto")
    unfinished = [e["cycle"] for e in events if e["type"] == "cycle_open" and not cycle_status(events, e["cycle"])["final"]]
    if unfinished:
        raise CycleError(f"ciclo {unfinished[-1]} ainda não terminou")
    st = replay(events)
    scans = {m: scan_fn(m, cycle) for m in markets}
    packet = build_packet(st, events, cycle, scans, orchestrator)
    # Baseline Mecânico: o plano fica fixado agora (só o hash vai para o ledger) e as ordens entram no final.
    mech_orders, mech_log = mechanical.plan(st, packet, cycle.isoformat())
    d = cycles_dir() / cycle.isoformat()
    sha = _write_json(d / "packet.json", packet)
    (d / "packet.md").write_text(packet_markdown(packet), encoding="utf-8")
    M = packet["markets"]
    ev = {"type": "cycle_open", "cycle": cycle.isoformat(), "date": cycle.isoformat(), "orchestrator": orchestrator,
          "packet_sha256": sha, "asof": {m: M[m]["asof"] for m in markets}, "entry_date": {m: M[m]["entry_date"] for m in markets},
          "universe_lookahead": {m: M[m]["universe_lookahead"] for m in markets},
          "earnings_synced": {m: M[m]["earnings_synced"] for m in markets if m == "US"},
          "mechanical_sha256": hashlib.sha256(canonical({"orders": mech_orders, "log": mech_log}).encode()).hexdigest()}
    ledger.append_batch([ev], expect_last_seq=st.last_seq)
    return {"cycle": cycle.isoformat(), "packet": str(d / "packet.md"),
            "candidates": {m: len(M[m]["candidates"]) for m in markets},
            "mechanical_orders": sum(1 for x in mech_log if x["status"] == "ordered"),
            "warnings": [f"US: calendário de resultados não sincronizado (--no-sync)" for m in markets
                         if m == "US" and not M[m]["earnings_synced"]]}


# ----------------------------------------------------------------------------- validação e enriquecimento

def _enrich_ticket(t: dict, trader: str, packet: dict, cycle: str) -> tuple[dict, list[str], list[str]]:
    """Confere o ticket e acrescenta os campos que o desk calcula. Devolve (ticket, erros, avisos)."""
    errs, warns = [], []
    book = t.get("book")
    mkt = next((m for m, b in TRADER_BOOKS[trader].items() if b == book), None)
    if mkt is None or mkt not in packet["markets"]:
        return t, [f"book {book!r} não é de {trader} neste ciclo"], []
    M = packet["markets"][mkt]
    sym = t.get("symbol")
    u = M["universe"].get(sym)
    if not u:
        return t, [f"{sym}: fora do universo elegível de {mkt} desta semana"], []
    if u.get("cls") == "FII":
        return t, [f"{sym}: FII fora do universo elegível do v1.2 até graduação (decisão 2026-12-08)"], []
    for k in ("thesis", "kill_criteria", "pre_mortem", "adjust_reason"):
        if not str(t.get(k) or "").strip():
            errs.append(f"{sym}: campo {k} vazio" + (" (partir da taxa histórica e declarar o ajuste é obrigatório)"
                                                     if k == "adjust_reason" else ""))
    if _sentences(t.get("thesis", "")) > 3:
        warns.append(f"{sym}: tese com mais de 3 frases")
    band = t.get("band")
    if not isinstance(band, (list, tuple)) or len(band) != 2:
        return t, errs + [f"{sym}: band precisa ser [mín, máx]"], warns
    lo, hi = _num(band[0], f"{sym} band", errs), _num(band[1], f"{sym} band", errs)
    stop, target = _num(t.get("stop"), f"{sym} stop", errs, 0), _num(t.get("target"), f"{sym} target", errs, 0)
    p_base = _num(t.get("p_base"), f"{sym} p_base", errs, 0, 1)
    dpm = _num(t.get("dp_macro", 0.0), f"{sym} dp_macro", errs)
    if errs:
        return t, errs, warns
    if abs(dpm) > DP_MACRO_MAX + 1e-9:
        errs.append(f"{sym}: |Δp_macro| > {DP_MACRO_MAX}")
    p = round(p_base + dpm, 4)
    if t.get("p") is not None and abs(float(t["p"]) - p) > 1e-6:
        errs.append(f"{sym}: p deve ser p_base + dp_macro (o desk calcula; omita p)")
    if not 0 < p < 1:
        errs.append(f"{sym}: p = p_base + dp_macro fora de (0, 1)")
    if not (0 < stop < lo <= hi < target):
        errs.append(f"{sym}: níveis inválidos (precisa stop < banda_mín ≤ banda_máx < alvo)")
    ref, A = u["close"], u["atr14"]
    if not errs and not lo <= ref <= hi:
        errs.append(f"{sym}: fechamento de referência {ref} fora da banda: m e R:R do domingo não valeriam")
    if errs:
        return t, errs, warns
    setup = TRADER_SETUP[trader]
    risk = ref - stop
    m, rr = risk / A, (target - ref) / risk
    cand = next((c for c in M["candidates"] if c["symbol"] == sym and c["setup"] == setup), None)
    adm = admission.evaluate(mkt, setup, p, rr, m, M["regime"], u["tier"])
    if "error" in adm:
        return t, [f"{sym}: {adm['error']}"], warns
    # Fora do sinal da semana: a célula do setup não descreve o trade → regra antiga (não-alvo = −1R).
    conservative = not cand
    ev = adm["ev_conservative_old_rule"] if conservative else adm["ev_empirical"]
    if mkt == "US":
        earn, earn_src, checked = M["earnings_us"].get(sym), "Nasdaq", bool(M.get("earnings_synced", True))
        if not checked:
            warns.append(f"{sym}: calendário de resultados dos EUA não sincronizado neste ciclo")
    else:
        earn_src = str(t.get("earnings_source") or "").strip()
        if not earn_src:
            errs.append(f"{sym}: na B3, earnings_source é obrigatório (onde você conferiu o próximo resultado)")
        earn = _iso(t["earnings_date"], f"{sym} earnings_date", errs) if t.get("earnings_date") else None
        checked = bool(earn_src)
    if errs:
        return t, errs, warns
    bw = M["blackout_window"]
    blackout = bool(earn) and bw[0] <= earn <= bw[1]
    if blackout:
        warns.append(f"{sym}: resultado em {earn}, dentro do blackout {bw[0]}..{bw[1]}: não passa no final check")
    if ev < admission.EV_MIN:
        warns.append(f"{sym}: EV {ev} < {admission.EV_MIN} com o seu p: sem mudança no update, vira 'passed' no final check")
    if conservative:
        warns.append(f"{sym}: o setup {setup} não disparou nesta semana: EV pela regra conservadora (não-alvo = −1R)")
    if "warning" in adm:
        warns.append(f"{sym}: {adm['warning']}")
    out = {k: t[k] for k in ("thesis", "kill_criteria", "pre_mortem", "adjust_reason") if k in t}
    out.update({"ticket_id": f"{cycle}-{book}-{sym}", "trader": trader, "book": book, "market": mkt, "symbol": sym,
                "setup": setup, "band": [lo, hi], "stop": stop, "target": target, "p_base": p_base, "dp_macro": dpm, "p": p,
                "cls": u["cls"], "sector": u["sector"], "issuer": u.get("issuer"), "adtv20": u["adtv20"], "tier": u["tier"], "regime": M["regime"],
                "ref_close": ref, "atr14": A, "m": _r(m, 3), "rr": _r(rr, 3), "signal_fired": bool(cand),
                "l_rule": "conservative" if conservative else "empirical",
                "base_rate": adm.get("base_rate"), "grid_cell": adm["grid_cell"], "loss_avg_r_used": adm["loss_avg_r_used"],
                "ev": ev, "p_min": adm["p_min_for_admission"],
                "earnings": {"date": earn, "source": earn_src, "checked": checked, "blackout": blackout},
                "entry_date": M["entry_date"], "micro": (cand or {}).get("micro") or u.get("micro")})
    return out, [], warns


def _mine(packet: dict, trader: str):
    mine = set(TRADER_BOOKS[trader].values())
    books = [bk for M in packet["markets"].values() for bk in M["books"] if bk["book"] in mine]
    return mine, books


def validate_draft(doc: dict, trader: str, packet: dict, cycle: str) -> tuple[dict, list[str], list[str]]:
    errs, warns = [], []
    out = {k: doc.get(k) for k in ("outlook", "memory_review", "reviews", "nothing", "post_mortems")}
    ol = doc.get("outlook") or {}
    for mkt in packet["markets"]:
        if not str(ol.get(mkt) or "").strip():
            errs.append(f"outlook {mkt} vazio")
    if not str(doc.get("memory_review") or "").strip():
        errs.append("memory_review vazio")
    preds = ol.get("predictions") or []
    if not 2 <= len(preds) <= 3:
        errs.append(f"outlook com {len(preds)} previsões: o Rulebook pede 2 a 3")
    macro_refs: dict[str, float] = {}
    for M in packet["markets"].values():
        for k, mv in (M.get("macro") or {}).items():
            if k == "CDI" and mv.get("annualized_pct") is not None:
                macro_refs[k] = float(mv["annualized_pct"])
            elif isinstance(mv, dict) and mv.get("close") is not None:
                macro_refs[k] = float(mv["close"])
    horizon = (date.fromisoformat(cycle) + timedelta(days=PRED_HORIZON_DAYS)).isoformat()
    for i, pr in enumerate(preds):
        if not isinstance(pr, dict):
            errs.append(f"previsão {i + 1}: precisa ser objeto JSON")
            continue
        pr["id"] = f"{cycle}-{trader}-P{i + 1}"
        _num(pr.get("p"), f"previsão {pr['id']} p", errs, 0, 1)
        rb = _iso(pr.get("resolve_by"), f"previsão {pr['id']} resolve_by", errs)
        if rb and not cycle < rb <= horizon:
            errs.append(f"previsão {pr['id']}: resolve_by precisa estar entre {cycle} e {horizon}")
        txt = str(pr.get("text") or "").strip()
        if not txt:
            errs.append(f"previsão {pr['id']}: texto vazio")
        ser, op, lvl = pr.get("series"), pr.get("op"), pr.get("level")
        if any(x is not None for x in (ser, op, lvl)):
            if ser is None or op is None or lvl is None:
                errs.append(f"previsão {pr['id']}: previsão estruturada exige series, op e level juntos")
            else:
                if ser not in VERIFIABLE_SERIES:
                    errs.append(f"previsão {pr['id']}: series inválida ({ser!r}); use {', '.join(VERIFIABLE_SERIES)}")
                if op not in _PRED_OPS:
                    errs.append(f"previsão {pr['id']}: op inválido ({op!r}); use {', '.join(_PRED_OPS)}")
                lv = _num(lvl, f"previsão {pr['id']} level", errs)
                ref_v = macro_refs.get(ser)
                if lv is not None and ref_v and ref_v > 0 and abs(lv / ref_v - 1.0) > 0.50:
                    errs.append(f"previsão {pr['id']}: level {lv} difere >50% do valor congelado de {ser} ({ref_v}) — conferir unidade")
        elif txt and not _PRED_SERIES_RE.search(txt):
            errs.append(f"previsão {pr['id']}: deve ser sobre série verificável ({', '.join(VERIFIABLE_SERIES)})")
    # shadow forecasts obrigatórios (Item 1, 2026-12-08)
    shadows = {s["shadow_id"]: s for s in packet.get("shadow_candidates") or []}
    sh_out, sh_seen = [], set()
    if shadows:
        raw_sh = doc.get("shadow_forecasts")
        if raw_sh is not None and not isinstance(raw_sh, list):
            errs.append("shadow_forecasts: precisa ser uma lista de objetos {shadow_id, p}")
            raw_sh = []
        for sf in raw_sh or []:
            if not isinstance(sf, dict):
                errs.append("shadow_forecasts: cada item precisa ser objeto {shadow_id, p}")
                continue
            sid = sf.get("shadow_id")
            if sid not in shadows:
                errs.append(f"shadow_forecast {sid}: não está na lista sorteada do pacote")
                continue
            if sid in sh_seen:
                errs.append(f"shadow_forecast {sid}: repetido")
                continue
            sh_seen.add(sid)
            sp = _num(sf.get("p"), f"shadow_forecast {sid} p", errs, 0, 1)
            sh_out.append({"shadow_id": sid, "p": sp, "note": sf.get("note")})
        for sid in [s["shadow_id"] for s in packet.get("shadow_candidates") or [] if s["shadow_id"] not in sh_seen]:
            errs.append(f"shadow_forecast {sid}: obrigatório (mesmo em FAZER NADA)")
    out["shadow_forecasts"] = sh_out
    # números sem fonte no outlook e FAZER NADA (escopo estrito: só o bloco relevante, Item 2)
    for mkt in packet["markets"]:
        macro_scope = [packet["markets"][mkt].get("macro"), packet.get("rules")]
        bad_n = unsourced_numbers(str(ol.get(mkt) or ""), macro_scope)
        if bad_n:
            warns.append(f"números sem fonte em outlook.{mkt}: {', '.join(bad_n[:8])}")
    for x in doc.get("nothing") or []:
        if not isinstance(x, dict):
            continue
        bk_mkt = next((m for m, b in TRADER_BOOKS[trader].items() if b == x.get("book")), None)
        nothing_scope = ([packet["markets"][bk_mkt].get("macro"), packet["markets"][bk_mkt].get("candidates"),
                          packet.get("rules")] if bk_mkt and bk_mkt in packet["markets"] else [packet.get("rules")])
        bad_n = unsourced_numbers(str(x.get("reason") or ""), nothing_scope)
        if bad_n:
            warns.append(f"números sem fonte em nothing.{x.get('book')}: {', '.join(bad_n[:8])}")
    # posições abertas: exatamente uma revisão por posição
    mine, books = _mine(packet, trader)
    open_pos = {p["pos_id"]: p for bk in books for p in bk["positions"]}
    seen = set()
    for rv in doc.get("reviews") or []:
        pid = rv.get("pos_id")
        pos = open_pos.get(pid)
        if not pos:
            errs.append(f"revisão de posição desconhecida ou de outro trader: {pid}")
            continue
        if pid in seen:
            errs.append(f"{pid}: revisão repetida")
            continue
        seen.add(pid)
        dec = rv.get("decision")
        if dec not in ("MANTER", "VENDER"):
            errs.append(f"{pid}: decisão deve ser MANTER ou VENDER")
        pu = _num(rv.get("p_updated"), f"{pid} p_updated", errs, 0, 1)
        if not str(rv.get("reason") or "").strip():
            errs.append(f"{pid}: motivo vazio")
        if pos.get("frozen") and (dec == "VENDER" or rv.get("new_stop") is not None):
            errs.append(f"{pid}: posição congelada (desdobramento suspeito): só MANTER sem novo stop até o Vitor liberar")
        if dec == "VENDER":
            if pos.get("sell_on"):
                errs.append(f"{pid}: já tem venda marcada para {pos['sell_on']}")
            if pu is not None and pos["p_eq"] is not None and not pu < pos["p_eq"]:
                errs.append(f"{pid}: VENDER exige p_updated < p_eq ({pos['p_eq']}); a decisão é MANTER")
            if rv.get("new_stop") is not None:
                errs.append(f"{pid}: VENDER não leva novo stop")
        elif rv.get("new_stop") is not None:
            ns = _num(rv.get("new_stop"), f"{pid} new_stop", errs, 0)
            cur = pos["pending_stop"][1] if pos["pending_stop"] else pos["stop"]
            if ns is not None and (not ns > cur or (pos["last_close"] and ns >= pos["last_close"])):
                errs.append(f"{pid}: novo stop precisa ficar entre o stop atual {cur} e o último fechamento")
    for pid in set(open_pos) - seen:
        errs.append(f"falta revisão (MANTER/VENDER) da posição {pid}")
    # tickets
    tickets, per_book, keys = [], {}, set()
    pending = {(bk["book"], o["symbol"]) for bk in books for o in bk["pending_orders"]}
    held = {(p["book"], p["symbol"]) for p in open_pos.values()}
    for t in doc.get("tickets") or []:
        et, e, w = _enrich_ticket(t, trader, packet, cycle)
        errs += e
        warns += w
        if e:
            continue
        key = (et["book"], et["symbol"])
        if key in keys:
            errs.append(f"{et['symbol']}: ticket repetido no mesmo book")
        if key in held or key in pending:
            errs.append(f"{et['symbol']}: já há posição ou ordem aberta em {et['book']}")
        keys.add(key)
        per_book[et["book"]] = per_book.get(et["book"], 0) + 1
        mkt_m = packet["markets"][et["market"]]
        tk_scope = [mkt_m["universe"].get(et["symbol"]), mkt_m.get("macro"), et.get("base_rate"), et.get("micro"),
                    et.get("grid_cell"), et.get("loss_avg_r_used"), et.get("ev"), et.get("p_min"),
                    packet.get("rules")]
        bad_n = unsourced_numbers(f"{et.get('thesis', '')} {et.get('adjust_reason', '')}", tk_scope,
                                  extra=[et["p_base"], et["dp_macro"], et["p"], et["stop"], et["target"], *et["band"]])
        if bad_n:
            warns.append(f"números sem fonte em ticket {et['symbol']}: {', '.join(bad_n[:8])}")
        tickets.append(et)
    for bk, n in per_book.items():
        if n > MAX_TICKETS_PER_BOOK:
            errs.append(f"{bk}: {n} tickets (máximo {MAX_TICKETS_PER_BOOK})")
    out["tickets"] = tickets
    # FAZER NADA justificado em cada book sem ticket, e só neles
    nothing = {x.get("book"): x for x in doc.get("nothing") or []}
    for mkt in packet["markets"]:
        bk = TRADER_BOOKS[trader][mkt]
        x = nothing.get(bk)
        if bk in per_book:
            if x:
                errs.append(f"{bk}: tem ticket e FAZER NADA ao mesmo tempo")
        elif not x or not str(x.get("reason") or "").strip():
            errs.append(f"{bk}: sem ticket e sem FAZER NADA justificado (reason + best_rejected)")
        elif not str(x.get("best_rejected") or "").strip():
            errs.append(f"{bk}: FAZER NADA sem o melhor candidato rejeitado (ou 'nenhum elegível')")
    # post-mortems: um por trade fechado desde o último ciclo
    closed = {c["pos_id"]: c for bk in books for c in bk["closed_since_last_cycle"]}
    pm_seen = set()
    for pm in doc.get("post_mortems") or []:
        pid = pm.get("pos_id")
        if pid not in closed:
            errs.append(f"post-mortem de {pid}: não é trade seu fechado desde o último ciclo")
            continue
        pm_seen.add(pid)
        if pm.get("result") not in ("ganho", "perda"):
            errs.append(f"post-mortem de {pid}: result deve ser 'ganho' ou 'perda'")
        if pm.get("decision_quality") not in ("boa", "ruim"):
            errs.append(f"post-mortem de {pid}: decision_quality deve ser 'boa' ou 'ruim'")
        if not str(pm.get("text") or "").strip():
            errs.append(f"post-mortem de {pid}: texto vazio")
    for pid in set(closed) - pm_seen:
        errs.append(f"falta post-mortem do trade fechado {pid} ({closed[pid]['symbol']}, {closed[pid]['kind']})")
    return out, errs, warns


def _public_ticket(t: dict) -> dict:
    out = {k: t[k] for k in PUBLIC_TICKET if k in t}
    if t.get("base_rate"):
        out["base_rate"] = {k: t["base_rate"][k] for k in PUBLIC_BASE_RATE if k in t["base_rate"]}
    return out


def validate_critique(doc: dict, critic: str, cycle: str, status: dict, recritique: bool = False,
                      packet: dict | None = None):
    errs, warns = [], []
    if recritique:
        upd = _public(cycle, "updates.json", status)
        targets = {x["ticket_id"] for x in upd.get("recritique", []) if x["trader"] == OTHER[critic]}
        pub_by_tid = {}
    else:
        pub = _public(cycle, "tickets_redacted.json", status)
        pub_by_tid = {t["ticket_id"]: t for t in pub.get("tickets", []) if t["trader"] == OTHER[critic]}
        targets = set(pub_by_tid)
    out, seen = [], set()
    for c in doc.get("critiques") or []:
        tid = c.get("ticket_id")
        if tid not in targets:
            errs.append(f"{tid}: não é ticket a criticar nesta etapa")
            continue
        if tid in seen:
            errs.append(f"{tid}: crítica repetida")
            continue
        seen.add(tid)
        pc = _num(c.get("p_critico"), f"{tid} p_critico", errs, 0, 1)
        rec = {"ticket_id": tid, "p_critico": pc}
        if not recritique:
            st = str(c.get("steelman") or "").strip()
            if not st:
                errs.append(f"{tid}: Steelman do Stop vazio")
            else:
                n = _sentences(st)
                if not 2 <= n <= 4:
                    warns.append(f"{tid}: steelman com {n} frases (pedido: 2 a 4)")
                if not re.search(r"\d", st):
                    warns.append(f"{tid}: steelman sem dado quantitativo")
                if packet is not None:
                    tk_pub = pub_by_tid.get(tid) or {}
                    tk_mkt = tk_pub.get("market")
                    st_scope = [tk_pub, (packet["markets"].get(tk_mkt) or {}).get("macro") if tk_mkt else None,
                                packet.get("rules")]
                    bad_n = unsourced_numbers(st, st_scope)
                    if bad_n:
                        warns.append(f"números sem fonte em steelman {tid}: {', '.join(bad_n[:8])}")
            rec["steelman"] = st
            ec = c.get("earnings_claim")
            if ec:   # o crítico achou resultado dentro do blackout que o dono não declarou (B3)
                d = _iso(ec.get("date"), f"{tid} earnings_claim.date", errs)
                if not str(ec.get("source") or "").strip():
                    errs.append(f"{tid}: earnings_claim sem fonte")
                rec["earnings_claim"] = {"date": d, "source": ec.get("source")}
        out.append(rec)
    for tid in targets - seen:
        errs.append(f"{tid}: sem crítica. Omitir crítica só pelo prazo (advance --force), nunca por envio parcial")
    return {"critiques": out}, errs, warns


def validate_update(doc: dict, trader: str, cycle: str, own_draft: dict, packet: dict, status: dict):
    errs, warns = [], []
    mine = {t["ticket_id"]: t for t in own_draft.get("tickets", [])}
    steel = {s["ticket_id"] for s in _public(cycle, "steelman.json", status).get("steelman", [])}
    out, seen = [], set()
    for u in doc.get("updates") or []:
        tid = u.get("ticket_id")
        t = mine.get(tid)
        if not t:
            errs.append(f"{tid}: não é ticket seu neste ciclo")
            continue
        if tid in seen:
            errs.append(f"{tid}: update repetido")
            continue
        seen.add(tid)
        act = u.get("action")
        if act not in ("keep", "revise", "withdraw"):
            errs.append(f"{tid}: action deve ser keep, revise ou withdraw")
            continue
        rec = {"ticket_id": tid, "action": act, "note": u.get("note")}
        if "dp_macro" in u:
            errs.append(f"{tid}: Δp_macro não muda no update (o outlook é o do rascunho)")
            continue
        if act == "revise":
            fact = str(u.get("new_fact") or "").strip()
            if not fact:
                errs.append(f"{tid}: revise exige o fato novo trazido pelo red team (sem fato novo, sem mudança)")
                continue
            if tid not in steel:
                errs.append(f"{tid}: sem Steelman publicado não há fato novo do red team: só keep ou withdraw")
                continue
            p_post = t["p"] if u.get("p_post") is None else _num(u.get("p_post"), f"{tid} p_post", errs, 0, 1)
            if p_post is None:
                continue
            if p_post > t["p"] + 1e-9:
                errs.append(f"{tid}: p_post ({p_post}) não pode subir em relação ao rascunho ({t['p']}): "
                            "o red team só mantém ou baixa a convicção")
                continue
            new = {k: t[k] for k in ("book", "symbol", "thesis", "kill_criteria", "pre_mortem", "adjust_reason",
                                     "band", "stop", "target", "dp_macro") if k in t}
            new["p_base"] = round(p_post - t["dp_macro"], 4)
            for k in ("band", "stop", "target"):
                if u.get(k) is not None:
                    new[k] = u[k]
            if t["market"] == "BR":
                new["earnings_source"], new["earnings_date"] = t["earnings"]["source"], t["earnings"]["date"]
            et, e, w = _enrich_ticket(new, trader, packet, cycle)
            errs += e
            warns += w
            if e:
                continue
            levels_changed = (list(map(float, et["band"])) != list(map(float, t["band"]))
                              or float(et["stop"]) != float(t["stop"]) or float(et["target"]) != float(t["target"]))
            if not levels_changed and abs(et["p"] - t["p"]) < 1e-9:
                warns.append(f"{tid}: revise sem mudança: tratado como keep")
                rec.update(action="keep", p_post=t["p"])
            else:
                rec.update(new_fact=fact, p_post=et["p"], levels_changed=levels_changed, final=et)
        elif act == "keep":
            if u.get("p_post") is not None and abs(float(u["p_post"]) - t["p"]) > 1e-9:
                errs.append(f"{tid}: mudar p é revise com fato novo, não keep")
            rec["p_post"] = t["p"]
        else:
            rec["p_post"] = t["p"] if u.get("p_post") is None else _num(u.get("p_post"), f"{tid} p_post", errs, 0, 1)
        out.append(rec)
    for tid in set(mine) - seen:
        out.append({"ticket_id": tid, "action": "keep", "p_post": mine[tid]["p"], "note": "sem update: mantido"})
    return {"updates": out}, errs, warns


# ----------------------------------------------------------------------------- envio

def required(status: dict, stage: str, trader: str) -> bool:
    """Quem precisa enviar em cada etapa."""
    if stage == "draft":
        return True
    n = status["closed"].get("draft", {}).get("tickets_by_trader", {})
    if stage == "critique":
        return n.get(OTHER[trader], 0) > 0
    if stage == "update":
        return n.get(trader, 0) > 0
    rec = status["closed"].get("update", {}).get("recritique_by_trader", {})
    return rec.get(OTHER[trader], 0) > 0


def may_submit(status: dict, stage: str, trader: str) -> None:
    """Trava de ordem e de envio único. Levanta CycleError se o trader não pode enviar agora."""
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
    orch = status["open"]["orchestrator"]
    if (trader != orch and orch not in status["commits"][stage] and orch not in status["forfeits"][stage]
            and required(status, stage, orch)):
        raise CycleError(f"{TRADER_NAME[orch]} orquestra o ciclo: o envio dele nesta etapa vai para o ledger antes do seu")


def submit(ledger: Ledger, cycle: str, stage: str, trader: str, doc: dict, raw: str | None = None) -> dict:
    """Valida, guarda no cofre e grava o compromisso. Devolve um resumo sem conteúdo (pode ser exibido)."""
    if trader not in TRADERS or stage not in STAGES:
        raise CycleError("trader deve ser WB ou CM; etapa: draft, critique, update ou recritique")
    events = ledger.read()
    status = cycle_status(events, cycle)
    may_submit(status, stage, trader)
    packet = _load_packet(cycle, status["open"])
    if stage == "draft":
        clean, errs, warns = validate_draft(doc, trader, packet, cycle)
    elif stage in ("critique", "recritique"):
        clean, errs, warns = validate_critique(doc, trader, cycle, status, recritique=stage == "recritique", packet=packet)
    else:
        own = _vault_read(cycle, status["commits"]["draft"][trader])["doc"] if trader in status["commits"]["draft"] else {}
        clean, errs, warns = validate_update(doc, trader, cycle, own, packet, status)
    if errs:
        return {"ok": False, "stage": stage, "trader": trader, "errors": errs, "warnings": warns}
    salt = secrets.token_hex(16)
    h = commitment(clean, salt)
    path = _vault_path(cycle, stage, trader, h)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_pack({"doc": clean, "salt": salt, "raw": raw, "warnings": warns}), encoding="ascii")
    ev = {"type": "cycle_commit", "cycle": cycle, "date": cycle, "stage": stage, "trader": trader, "commit": h}
    ledger.append_batch([ev], expect_last_seq=replay(events).last_seq)
    return {"ok": True, "stage": stage, "trader": trader, "commit": h, "warnings": len(warns)}


def feedback(cycle: str, stage: str, trader: str, ledger: Ledger) -> dict:
    """Avisos do próprio envio (podem citar o seu EV). Para o dono ler; nunca para o outro trader."""
    status = cycle_status(ledger.read(), cycle)
    c = status["commits"][stage].get(trader)
    if not c:
        raise CycleError(f"{trader} não enviou {stage}")
    box = _vault_read(cycle, c)
    return {"warnings": box.get("warnings", []),
            "tickets": [{k: t.get(k) for k in ("ticket_id", "p", "m", "rr", "ev", "p_min", "l_rule", "signal_fired")}
                        for t in box["doc"].get("tickets", [])] if stage == "draft" else None}


def forfeit(ledger: Ledger, cycle: str, stage: str, trader: str, reason: str) -> dict:
    """Prazo perdido (decisão do Vitor): libera o outro trader e aplica o padrão da etapa a quem faltou."""
    if not str(reason or "").strip():
        raise CycleError("forfeit exige motivo")
    events = ledger.read()
    status = cycle_status(events, cycle)
    if status["stage"] != stage:
        raise CycleError(f"o ciclo está na etapa {status['stage']}, não em {stage}")
    if trader in status["commits"][stage] or trader in status["forfeits"][stage]:
        raise CycleError(f"{TRADER_NAME[trader]} já enviou ou já perdeu o prazo nesta etapa")
    ev = {"type": "cycle_forfeit", "cycle": cycle, "date": cycle, "stage": stage, "trader": trader,
          "by": "Vitor", "reason": reason}
    ledger.append_batch([ev], expect_last_seq=replay(events).last_seq)
    return {"cycle": cycle, "stage": stage, "forfeit": trader}


# ----------------------------------------------------------------------------- fechamento das etapas

def advance(ledger: Ledger, cycle: str, force: bool = False, reason: str | None = None) -> dict:
    events = ledger.read()
    status = cycle_status(events, cycle)
    if not status["open"] or status["final"]:
        raise CycleError(f"ciclo {cycle} não está em andamento")
    stage = status["stage"]
    if stage == "final":
        return final(ledger, cycle)
    need = [t for t in TRADERS if required(status, stage, t)]
    missing = [t for t in need if t not in status["commits"][stage] and t not in status["forfeits"][stage]]
    if missing and not force:
        raise CycleError(f"faltam envios de {', '.join(TRADER_NAME[t] for t in missing)} na etapa {stage} "
                         f"(no prazo: advance --force --reason ..., e quem faltou fica com o padrão da etapa)")
    if missing and not str(reason or "").strip():
        raise CycleError("--force exige --reason (vai para o topo do relatório)")
    st = replay(events)
    d = cycles_dir() / cycle
    ev = {"type": "cycle_stage_close", "cycle": cycle, "date": cycle, "stage": stage, "missing": missing,
          "forfeited": sorted(status["forfeits"][stage]), "forced_reason": reason if missing else None,
          "commits": {t: c["commit"] for t, c in status["commits"][stage].items()}}
    batch = [ev]
    if stage == "draft":
        tickets = []
        for t in TRADERS:
            if t in status["commits"]["draft"]:
                tickets += [_public_ticket(x) for x in _vault_read(cycle, status["commits"]["draft"][t])["doc"]["tickets"]]
        ev["tickets_by_trader"] = {t: sum(1 for x in tickets if x["trader"] == t) for t in TRADERS}
        ev["published_sha256"] = _write_json(d / "tickets_redacted.json", {"cycle": cycle, "tickets": tickets})
        (d / "tickets.md").write_text(tickets_markdown(cycle, tickets), encoding="utf-8")
    elif stage == "critique":
        steel = []
        for t in TRADERS:
            if t in status["commits"]["critique"]:
                for c in _vault_read(cycle, status["commits"]["critique"][t])["doc"]["critiques"]:
                    steel.append({"ticket_id": c["ticket_id"], "critic": t, "steelman": c["steelman"],
                                  "earnings_claim": c.get("earnings_claim")})
        ev["published_sha256"] = _write_json(d / "steelman.json", {"cycle": cycle, "steelman": steel})
        (d / "steelman.md").write_text(steelman_markdown(cycle, steel), encoding="utf-8")
    elif stage == "update":
        pub, rec = [], []
        for t in TRADERS:
            if t in status["commits"]["update"]:
                for u in _vault_read(cycle, status["commits"]["update"][t])["doc"]["updates"]:
                    if u["action"] == "withdraw":
                        pub.append({"ticket_id": u["ticket_id"], "trader": t, "action": "withdraw"})
                    elif u.get("levels_changed"):
                        # sem new_fact e sem p: o texto livre poderia citar o p revisado
                        pub.append({"ticket_id": u["ticket_id"], "trader": t, "action": "revise", "levels_changed": True,
                                    **{k: v for k, v in _public_ticket(u["final"]).items()
                                       if k in ("band", "stop", "target", "m", "rr", "grid_cell", "base_rate", "l_rule")}})
                        rec.append({"ticket_id": u["ticket_id"], "trader": t})
        ev["recritique_by_trader"] = {t: sum(1 for x in rec if x["trader"] == t) for t in TRADERS}
        ev["published_sha256"] = _write_json(d / "updates.json", {"cycle": cycle, "updates": pub, "recritique": rec})
        if not rec:   # nada mudou de nível: re-crítica fecha junto
            batch.append({"type": "cycle_stage_close", "cycle": cycle, "date": cycle, "stage": "recritique",
                          "missing": [], "forfeited": [], "forced_reason": None, "commits": {},
                          "note": "sem tickets com nível alterado"})
    ledger.append_batch(batch, expect_last_seq=st.last_seq)
    return {"cycle": cycle, "closed": [e["stage"] for e in batch], "missing": missing,
            "next": cycle_status(ledger.read(), cycle)["stage"]}


# ----------------------------------------------------------------------------- final

def _tiebreak(cycle: str, tid: str) -> str:
    return hashlib.sha256(f"{cycle}|{tid}".encode()).hexdigest()


def _book_block(st: State, book: str, symbol: str) -> str | None:
    b = st.books[book]
    if b.killed:
        return f"kill switch ativo em {book}"
    if any(p.symbol == symbol for p in b.positions.values()) or any(o["symbol"] == symbol for o in b.pending.values()):
        return f"já há posição ou ordem em {symbol} no {book}"
    return None


def _cost_block(t: dict) -> str | None:
    c = cost_per_side(t["market"], t["adtv20"])
    ratio = 2 * c * t["ref_close"] / (t["ref_close"] - t["stop"])
    return f"custo de ida e volta = {ratio:.0%} do risco > {engine.COST_VETO:.0%}" if ratio > engine.COST_VETO else None


def final(ledger: Ledger, cycle: str) -> dict:
    events = ledger.read()
    status = cycle_status(events, cycle)
    if status["stage"] != "final":
        raise CycleError(f"o ciclo está na etapa {status['stage']}")
    st = replay(events)
    packet = _load_packet(cycle, status["open"])
    asof = date.fromisoformat(cycle)
    batch = []
    docs: dict[str, dict[str, dict]] = {s: {} for s in STAGES}
    unsourced: list[dict] = []
    for s in STAGES:
        for t, c in status["commits"][s].items():
            box = _vault_read(cycle, c)
            docs[s][t] = box["doc"]
            for w in box.get("warnings") or []:
                if "números sem fonte" in w:
                    unsourced.append({"stage": s, "trader": t, "warning": w})
            batch.append({"type": "cycle_reveal", "cycle": cycle, "date": cycle, "stage": s, "trader": t,
                          "commit": c["commit"], "salt": box["salt"], "doc": box["doc"]})
    crit = {c["ticket_id"]: c for t in TRADERS for c in docs["critique"].get(t, {}).get("critiques", [])}
    recrit = {c["ticket_id"]: c for t in TRADERS for c in docs["recritique"].get(t, {}).get("critiques", [])}
    upd = {u["ticket_id"]: u for t in TRADERS for u in docs["update"].get(t, {}).get("updates", [])}
    finals, orders, decisions, fin_tk = [], [], {}, {}
    # Baseline Mecânico: o mesmo plano da abertura (estado e pacote iguais), conferido pelo hash.
    mech_orders, mech_log = mechanical.plan(st, packet, cycle)
    mech_sha = hashlib.sha256(canonical({"orders": mech_orders, "log": mech_log}).encode()).hexdigest()
    mech_ok = mech_sha == status["open"].get("mechanical_sha256")

    def order_for(book: str, fin: dict, p: float):
        return engine.order_event(st, {
            "book": book, "symbol": fin["symbol"], "cls": fin["cls"], "sector": fin["sector"],
            "issuer": fin.get("issuer"), "setup": fin["setup"],
            "p": p, "m": fin["m"], "adtv": fin["adtv20"], "entry_date": fin["entry_date"], "band": fin["band"],
            "stop": fin["stop"], "target": fin["target"], "ticket_id": fin["ticket_id"], "etf_cap": False,
            "atr14": fin["atr14"], "l_rule": fin["l_rule"]})

    def ev_of(fin: dict, p: float) -> float:
        adm = admission.evaluate(fin["market"], fin["setup"], p, fin["rr"], fin["m"], fin["regime"], fin["tier"])
        return adm["ev_conservative_old_rule"] if fin["l_rule"] == "conservative" else adm["ev_empirical"]

    for t in TRADERS:
        for tk in docs["draft"].get(t, {}).get("tickets", []):
            tid = tk["ticket_id"]
            u = upd.get(tid, {"action": "keep", "p_post": tk["p"]})
            fin = u.get("final") or tk
            fin_tk[tid] = fin
            p_post = float(u.get("p_post") if u.get("p_post") is not None else tk["p"])
            pc = (crit.get(tid) or {}).get("p_critico")
            pc_final = (recrit.get(tid) or {}).get("p_critico") if u.get("levels_changed") else pc
            claim = (crit.get(tid) or {}).get("earnings_claim")
            bw = packet["markets"][tk["market"]]["blackout_window"]
            claimed = bool(claim and claim.get("date") and bw[0] <= claim["date"] <= bw[1])
            rec = {"ticket_id": tid, "trader": t, "book": tk["book"], "market": tk["market"], "symbol": tk["symbol"],
                   "setup": tk["setup"], "p_base": tk["p_base"], "dp_macro": tk["dp_macro"], "p_pre": tk["p"],
                   "p_critico": pc, "p_post": p_post, "p_critico_final": pc_final, "action": u["action"],
                   "new_fact": u.get("new_fact"), "band": fin["band"], "stop": fin["stop"], "target": fin["target"],
                   "m": fin["m"], "rr": fin["rr"], "regime": fin["regime"], "tier": fin["tier"], "l_rule": fin["l_rule"],
                   "earnings": fin["earnings"], "earnings_claim": claim, "entry_date": fin["entry_date"],
                   "signal_fired": fin["signal_fired"]}
            if u["action"] == "withdraw":
                rec["status"] = "withdrawn"
                finals.append(rec)
                continue
            rec["ev"] = ev_of(fin, p_post)
            reasons = []
            if rec["ev"] < admission.EV_MIN:
                reasons.append(f"EV {rec['ev']} < {admission.EV_MIN}")
            if fin["earnings"]["blackout"] or claimed:
                reasons.append(f"blackout de resultado ({fin['earnings']['date'] or claim['date']})")
            for blk in (_book_block(st, tk["book"], tk["symbol"]), _cost_block(fin)):
                if blk:
                    reasons.append(blk)
            if not reasons:
                try:
                    orders.append(order_for(tk["book"], fin, p_post))
                except (ValueError, KeyError) as e:
                    reasons.append(f"ordem recusada pelo motor: {e}")
            rec["status"] = "passed" if reasons else "ordered"
            rec["blackout"] = bool(fin["earnings"]["blackout"] or claimed)
            if reasons:
                rec["passed_reasons"] = reasons
            finals.append(rec)
    # Consenso: todos os tickets finais (não retirados), inclusive os que o dono não admitiu (Seção 3.1).
    cons = []
    for mkt in packet["markets"]:
        cands = []
        for r in finals:
            if r["market"] != mkt or r["status"] == "withdrawn":
                continue
            if r["p_critico_final"] is None:
                cons.append({"ticket_id": r["ticket_id"], "book": CONS_BOOK[mkt], "status": "excluded",
                             "reason": "sem p_critico para a versão final"})
                continue
            p_cons = round((r["p_post"] + r["p_critico_final"]) / 2, 4)
            cands.append((ev_of(fin_tk[r["ticket_id"]], p_cons), p_cons, r))
        cands.sort(key=lambda x: (-x[0], -x[1], _tiebreak(cycle, x[2]["ticket_id"])))
        used = set()
        for ev_c, p_cons, r in cands:
            c = {"ticket_id": r["ticket_id"], "book": CONS_BOOK[mkt], "p_cons": p_cons, "ev": ev_c}
            blk = _book_block(st, CONS_BOOK[mkt], r["symbol"]) or _cost_block(fin_tk[r["ticket_id"]])
            if r["symbol"] in used:
                c.update(status="duplicate", reason="mesmo ativo já entrou por outro ticket de maior EV")
            elif ev_c < admission.EV_MIN:
                c.update(status="passed", reason=f"EV {ev_c} < {admission.EV_MIN}")
            elif r["blackout"]:
                c.update(status="passed", reason="blackout de resultado")
            elif blk:
                c.update(status="passed", reason=blk)
            else:
                try:
                    orders.append(order_for(CONS_BOOK[mkt], fin_tk[r["ticket_id"]], p_cons))
                    used.add(r["symbol"])
                    c["status"] = "ordered"
                except ValueError as e:
                    c.update(status="passed", reason=f"ordem recusada pelo motor: {e}")
            cons.append(c)
    # posições abertas: VENDER e subida de stop
    pos_book = {p["pos_id"]: bk["book"] for M in packet["markets"].values() for bk in M["books"] for p in bk["positions"]}
    reviews_out = []
    for t in TRADERS:
        for rv in docs["draft"].get(t, {}).get("reviews", []) or []:
            book = pos_book[rv["pos_id"]]
            r = {"trader": t, "book": book, "pos_id": rv["pos_id"], "decision": rv["decision"],
                 "p_updated": rv["p_updated"], "new_stop": rv.get("new_stop"), "reason": rv.get("reason")}
            try:
                e = None
                if rv["decision"] == "VENDER":
                    e = engine.sell_event(st, book, rv["pos_id"], float(rv["p_updated"]), rv["reason"], asof)
                elif rv.get("new_stop") is not None:
                    e = engine.stop_raise_event(st, book, rv["pos_id"], float(rv["new_stop"]), rv["reason"], asof)
                if e:
                    orders.append(e)
                    r["event"] = e["type"]
            except ValueError as e:
                r["error"] = str(e)
            reviews_out.append(r)
    for t in TRADERS:
        for mkt in packet["markets"]:
            bk = TRADER_BOOKS[t][mkt]
            mine = [r for r in finals if r["book"] == bk]
            dec = {"COMPRAR": [r["symbol"] for r in mine if r["status"] == "ordered"],
                   "VENDER": [r["pos_id"] for r in reviews_out if r["book"] == bk and r.get("event") == "sell_order"],
                   "MANTER": [r["pos_id"] for r in reviews_out if r["book"] == bk and r["decision"] == "MANTER"],
                   "ERRO": [f"{r['pos_id']}: {r['error']}" for r in reviews_out if r["book"] == bk and r.get("error")]}
            if not dec["COMPRAR"]:
                passed = sorted((r for r in mine if r["status"] == "passed"), key=lambda r: -r["ev"])
                nothing = next((x for x in docs["draft"].get(t, {}).get("nothing", []) or [] if x.get("book") == bk), None)
                if t not in docs["draft"]:
                    dec["FAZER_NADA"] = {"reason": "não submeteu rascunho no prazo", "best_rejected": None}
                elif nothing:
                    dec["FAZER_NADA"] = {"reason": nothing["reason"], "best_rejected": nothing.get("best_rejected")}
                elif mine and all(r["status"] == "withdrawn" for r in mine):
                    dec["FAZER_NADA"] = {"reason": "todos os tickets retirados no update", "best_rejected": None}
                else:
                    dec["FAZER_NADA"] = {"reason": "nenhum ticket passou no final check",
                                         "best_rejected": passed[0]["symbol"] if passed else None}
            decisions[bk] = dec
    outlook = {t: docs["draft"][t].get("outlook") for t in TRADERS if t in docs["draft"]}
    forced = [{"stage": s, "missing": e["missing"], "forfeited": e.get("forfeited"),
               "reason": "; ".join(x for x in [e.get("forced_reason")] + [f"{TRADER_NAME[t]}: {f['reason']}"
                                                                        for t, f in status["forfeits"][s].items()] if x) or None}
              for s, e in status["closed"].items() if e["missing"] or e.get("forfeited")]
    shadow_meta = {s["shadow_id"]: s for s in packet.get("shadow_candidates") or []}
    shadow_out = []
    for t in TRADERS:
        for sf in (docs["draft"].get(t) or {}).get("shadow_forecasts") or []:
            meta = shadow_meta.get(sf["shadow_id"])
            if meta:
                shadow_out.append({**meta, "trader": t, "p": sf["p"], "note": sf.get("note")})
    fin_ev = {"type": "cycle_final", "cycle": cycle, "date": cycle, "tickets": finals, "consensus": cons,
              "reviews": reviews_out, "decisions": decisions, "forced": forced,
              "predictions": [dict(p, trader=t) for t, o in outlook.items() for p in (o or {}).get("predictions", [])],
              "shadow_forecasts": shadow_out, "unsourced_warnings": unsourced,
              "orders": [o.get("order_id") or o.get("pos_id") for o in orders],
              "mechanical": mech_log, "mechanical_orders": [o["order_id"] for o in mech_orders],
              "mechanical_plan_matches_open": mech_ok}
    batch += orders + mech_orders + [fin_ev]
    ledger.append_batch(batch, expect_last_seq=st.last_seq)
    report = cycles_dir() / cycle / "report.md"
    report.write_text(report_markdown(cycle, packet, docs, fin_ev), encoding="utf-8")
    return {"cycle": cycle, "orders": len([o for o in orders if o["type"] == "order"]),
            "mechanical_orders": len(mech_orders), "mechanical_plan_matches_open": mech_ok,
            "sells": len([o for o in orders if o["type"] == "sell_order"]),
            "stop_raises": len([o for o in orders if o["type"] == "stop_raise"]),
            "tickets": {s: sum(1 for r in finals if r["status"] == s) for s in ("ordered", "passed", "withdrawn")},
            "forced": forced, "report": str(report)}


# ----------------------------------------------------------------------------- textos publicados

def _money(x, cur):
    return f"{'R$' if cur == 'BRL' else 'US$'}{x:,.2f}"


def _earn(e: dict) -> str:
    if not e.get("checked"):
        return "não verificado"
    base = f"{e['date']} ({e['source']})" if e.get("date") else f"nenhum na janela do blackout ({e['source']})"
    return base + (" — **BLACKOUT**" if e.get("blackout") else "")


def _br(br: dict | None) -> str:
    return f"{br['p']:.2f}, N {br['n']}" if br else "—"


def packet_markdown(pk: dict) -> str:
    L = [f"# Pacote do domingo {pk['cycle']}", "",
         f"Orquestrador: {TRADER_NAME[pk['orchestrator']]}. Ciclo anterior: {pk['previous_cycle'] or 'nenhum'}.", ""]
    for mkt, M in pk["markets"].items():
        L += [f"## {mkt}", "",
              f"- Dados até {M['asof']}; entrada na abertura de {M['entry_date']}.",
              f"- Regime: {M['regime_label']}. Universo de {M['universe_asof']} ({M['universe_size']} ativos)"
              + (" — **ensaio com universo posterior (lookahead)**" if M["universe_lookahead"] else "") + ".",
              f"- Blackout de resultado: {M['blackout_window'][0]} (só depois do fechamento) a {M['blackout_window'][1]}"
              + ((" — **calendário NÃO sincronizado**" if not M.get("earnings_synced") else "") + "." if mkt == "US"
                 else " (B3 sem fonte automática: o ticket declara data e fonte)."), ""]
        if M.get("macro"):
            L += ["### Macro e Mercado (congelado)", "",
                  "| série | data | fech. | MM200 | dist MM200 | vol 60d (dp/anual) | ATR14 | ret 5d / 20d |",
                  "|---|---|---|---|---|---|---|---|"]
            for name, mval in M["macro"].items():
                if name == "CDI":
                    L.append(f"| CDI | {mval['date']} | {mval['annualized_pct']:.2f}% a.a. ({mval['rate_pct_day']}%/dia) "
                             "| — | — | — | — | — |")
                else:
                    def _pct(x):
                        return "—" if x is None else f"{x}%"
                    d200 = mval.get("dist_mm200_pct")
                    d200_s = f"{d200:+.2f}%" if d200 is not None else "—"
                    mm200_s = "—" if mval.get("mm200") is None else mval["mm200"]
                    atr_s = "—" if mval.get("atr14") is None else mval["atr14"]
                    L.append(f"| {name} ({mval['symbol']}) | {mval['date']} | {mval['close']} | {mm200_s} | "
                             f"{d200_s} | {_pct(mval.get('std60_pct'))} / {_pct(mval.get('vol60_ann_pct'))} | "
                             f"{atr_s} | {_pct(mval.get('ret5_pct'))} / {_pct(mval.get('ret20_pct'))} |")
            L.append("")
        for bk in M["books"]:
            L.append(f"### {bk['book']} — cota {bk['nav_unit']:.4f}, patrimônio {_money(bk['nav'], bk['currency'])}, "
                     f"caixa {_money(bk['cash'], bk['currency'])}, drawdown {bk['drawdown_pct']}%"
                     + (" — **KILL SWITCH**" if bk["killed"] else ""))
            if bk["positions"]:
                L += ["", "| pos_id | ativo | entrada | stop | alvo | fech. | R agora | p entrada | p_eq | pregões até time stop |",
                      "|---|---|---|---|---|---|---|---|---|---|"]
                for p in bk["positions"]:
                    L.append(f"| {p['pos_id']} | {p['symbol']} | {p['entry']} | {p['stop']} | {p['target']} | {p['last_close']} "
                             f"| {p['r_now']} | {p['p_at_entry']} | {p['p_eq']} | {p['sessions_left']} |"
                             + (" congelada" if p["frozen"] else ""))
            for c in bk["closed_since_last_cycle"]:
                L.append(f"- Fechado: {c['pos_id']} {c['symbol']} ({c['kind']}, {c['r_trade']:+.2f}R)"
                         + (" — precisa de post-mortem" if bk["book"].startswith(("WB-", "CM-")) else ""))
            if bk["pending_orders"]:
                L.append(f"- Ordens pendentes: {', '.join(o['symbol'] for o in bk['pending_orders'])}")
            L.append("")
        for setup in ("W", "C"):
            cs = [c for c in M["candidates"] if c["setup"] == setup]
            L += [f"### Candidatos do setup {setup} ({len(cs)})", ""]
            if cs:
                L += ["| ativo | classe | setor | fech. | ATR14 | banda | stop m=2 | alvo R:R 2 | base rate (p, N) | resultado |",
                      "|---|---|---|---|---|---|---|---|---|---|"]
                for c in cs:
                    L.append(f"| {c['symbol']} | {c['cls']} | {c['sector'] or '—'} | {c['close']} | {c['atr14']} | "
                             f"{c['band'][0]:.2f}–{c['band'][1]:.2f} | {c['default_stop']:.2f} | {c['default_target']:.2f} | "
                             f"{_br(c['base_rate_default'])} | "
                             f"{c['earnings'] or ('não verificado' if mkt == 'BR' else '—')}{' **blackout**' if c['earnings_blackout'] else ''} |")
                micros = [c for c in cs if c.get("micro")]
                if micros:
                    L += ["", f"Microestrutura dos candidatos {setup} (dados congelados):", ""]
                    for c in micros:
                        mc = c["micro"]
                        L.append(f"- **{c['symbol']}**: dist MM20/50/200 = {mc.get('dist_mm20_pct')}% / "
                                 f"{mc.get('dist_mm50_pct')}% / {mc.get('dist_mm200_pct')}%, "
                                 f"ret 5d/20d = {mc.get('ret5_pct')}% / {mc.get('ret20_pct')}%, "
                                 f"dp60 = {mc.get('std60_pct')}%, "
                                 f"20d [{mc.get('lo20')} ({mc.get('lo20_date')}) .. {mc.get('hi20')} ({mc.get('hi20_date')})], "
                                 f"60d [{mc.get('lo60')} ({mc.get('lo60_date')}) .. {mc.get('hi60')} ({mc.get('hi60_date')})], "
                                 f"últimos 15 fech.: {', '.join(str(x) for x in mc.get('last15_closes') or [])}")
            L.append("")
        for setup in ("W", "C"):
            rows = [r for r in M["base_rates"][setup] if r["regime"] == M["regime"]]
            L += [f"### Base rates {setup}, regime atual ({M['regime']})", "", "| tier | m | k | N | p | IC 90% | L̄ |", "|---|---|---|---|---|---|---|"]
            for r in rows:
                L.append(f"| {r['tier']} | {r['m']} | {r['k']} | {r['n']} | {float(r['p']):.3f} | "
                         f"{float(r['ci90_lo']):.3f}–{float(r['ci90_hi']):.3f} | {r['loss_avg_r']} |")
            L.append("")
    if pk.get("shadow_candidates"):
        L += ["## Shadow forecasts obrigatórios (calibração às cegas)", "",
              "Ambos os traders atribuem `p` (0 a 1) nos níveis padrão (m=2, k=2) para cada item abaixo, mesmo em FAZER NADA.", "",
              "| shadow_id | mercado | ativo | setup | fech. | banda | stop | alvo | base rate (p, N) |",
              "|---|---|---|---|---|---|---|---|---|"]
        for s in pk["shadow_candidates"]:
            L.append(f"| {s['shadow_id']} | {s['market']} | {s['symbol']} | {s['setup']} | {s['close']} | "
                     f"{s['band'][0]:.2f}–{s['band'][1]:.2f} | {s['stop']:.2f} | {s['target']:.2f} | "
                     f"{_br(s.get('base_rate_default'))} |")
        L.append("")
    for t, pm in pk["post_mortems"].items():
        if pm["recent"] or any(pm["matrix"].values()):
            L += [f"## Memory review — {TRADER_NAME[t]}", "",
                  "Matriz Decisão × Resultado: " + ", ".join(f"{k} = {v}" for k, v in pm["matrix"].items()), ""]
            L += [f"- {x.get('pos_id')} ({x.get('result')}, decisão {x.get('decision_quality')}): {x.get('text')}" for x in pm["recent"]] + [""]
    L += ["## Regras desta semana", "",
          f"- Até {pk['rules']['max_tickets_per_book']} tickets por book. Setup: Wharlie = W, Carren = C.",
          f"- p = p_base + Δp_macro (o desk soma), com |Δp_macro| ≤ {pk['rules']['dp_macro_max']}.",
          f"- Admissão: EV = p × R:R + (1 − p) × L̄ ≥ +{pk['rules']['ev_min']}R. L̄ da célula agregada, interpolado na grade "
          "(m, R:R), nunca melhor que −0,5R; stop < 1,5 ATR: −1R. Fora do sinal da semana: não-alvo = −1R (FIIs vetados).",
          f"- Time stop {pk['rules']['time_stop_sessions']} pregões. VENDER só com p atualizado < p_eq. Stops só sobem. Alvos nunca mudam.",
          "- Um envio por etapa. O formato está em `cycles/SCHEMA.md`."]
    return "\n".join(L) + "\n"


def tickets_markdown(cycle: str, tickets: list[dict]) -> str:
    L = [f"# Tickets do domingo {cycle} — versão do red team (sem p)", ""]
    if not tickets:
        L.append("Nenhum ticket nesta semana.")
    for t in tickets:
        br = t.get("base_rate") or {}
        L += [f"## {t['ticket_id']} — {TRADER_NAME[t['trader']]}, {t['book']}, setup {t['setup']}", "",
              f"- Tese: {t['thesis']}",
              f"- Banda {t['band'][0]}–{t['band'][1]}, stop {t['stop']}, alvo {t['target']} "
              f"(fech. {t['ref_close']}, ATR {t['atr14']}, m = {t['m']}, R:R = {t['rr']})",
              f"- Regime {t['regime']}, tier {t['tier']}, sinal da semana: {'sim' if t['signal_fired'] else 'NÃO'}"
              + (" — EV pela regra conservadora (não-alvo = −1R)" if t.get("l_rule") == "conservative" else ""),
              f"- Base rate da célula: p = {br.get('p')}, IC 90% {br.get('ci90')}, N = {br.get('n')}",
              f"- Resultado: {_earn(t['earnings'])}",
              *(
                  [f"- Microestrutura congelada: dist MM20/50/200 = {t['micro'].get('dist_mm20_pct')}% / "
                   f"{t['micro'].get('dist_mm50_pct')}% / {t['micro'].get('dist_mm200_pct')}%, "
                   f"ret 5d/20d = {t['micro'].get('ret5_pct')}% / {t['micro'].get('ret20_pct')}%, "
                   f"dp60 = {t['micro'].get('std60_pct')}%, "
                   f"20d [{t['micro'].get('lo20')} ({t['micro'].get('lo20_date')}) .. "
                   f"{t['micro'].get('hi20')} ({t['micro'].get('hi20_date')})], "
                   f"60d [{t['micro'].get('lo60')} ({t['micro'].get('lo60_date')}) .. "
                   f"{t['micro'].get('hi60')} ({t['micro'].get('hi60_date')})], "
                   f"últimos 15 fech.: {', '.join(str(x) for x in t['micro'].get('last15_closes') or [])}"]
                  if t.get("micro") else []
              ),
              f"- Kill criteria: {t['kill_criteria']}",
              f"- Pre-mortem: {t['pre_mortem']}", ""]
    return "\n".join(L) + "\n"


def steelman_markdown(cycle: str, steel: list[dict]) -> str:
    L = [f"# Steelman do Stop — domingo {cycle}", "", "O p_critico fica no cofre até o final do ciclo.", ""]
    for s in steel:
        L += [f"## {s['ticket_id']} (crítico: {TRADER_NAME[s['critic']]})", "", s["steelman"] or "—", ""]
        if s.get("earnings_claim"):
            L += [f"Resultado apontado pelo crítico: {s['earnings_claim']['date']} ({s['earnings_claim']['source']})", ""]
    return "\n".join(L) + "\n"


def report_markdown(cycle: str, packet: dict, docs: dict, fin: dict) -> str:
    L = [f"# Relatório do domingo {cycle}", ""]
    if fin["forced"]:
        L += ["> **Etapas fechadas no prazo com envio faltando (revisão do Vitor):**"]
        L += [f"> - {f['stage']}: faltou {', '.join(TRADER_NAME[t] for t in f['missing']) or '—'}; "
              f"perdeu o prazo: {', '.join(TRADER_NAME[t] for t in f['forfeited'] or []) or '—'}; motivo: {f['reason'] or '—'}"
              for f in fin["forced"]]
        L.append("")
    L += ["## Decisões por book", "", "| Book | Decisão | Detalhe |", "|---|---|---|"]
    for bk, d in fin["decisions"].items():
        parts = [(k, ", ".join(d[k])) for k in ("COMPRAR", "VENDER", "MANTER", "ERRO") if d.get(k)]
        if "FAZER_NADA" in d:
            f = d["FAZER_NADA"]
            parts.append(("FAZER NADA", f"{f['reason']} (melhor rejeitado: {f['best_rejected'] or '—'})"))
        for a, b in parts:
            L.append(f"| {bk} | {a} | {b} |")
    L += ["", "## Tickets", "", "| Ticket | p base | Δp macro | p pré | p_critico | p pós | p_critico final | EV | Situação |",
          "|---|---|---|---|---|---|---|---|---|"]
    for r in fin["tickets"]:
        sit = r["status"] + (f": {'; '.join(r['passed_reasons'])}" if r.get("passed_reasons") else "")
        L.append(f"| {r['ticket_id']} | {r['p_base']} | {r['dp_macro']} | {r['p_pre']} | {r['p_critico']} | {r['p_post']} "
                 f"| {r['p_critico_final']} | {r.get('ev')} | {sit} |")
    L += ["", "## Consenso", ""]
    L += [f"- {c['book']}: {c['ticket_id']} — {c['status']}" + (f", p_cons {c['p_cons']}, EV {c['ev']}" if "p_cons" in c else "")
          + (f" ({c['reason']})" if c.get("reason") else "") for c in fin["consensus"]] or ["- Nenhum candidato."]
    L += ["", "## Posições abertas", ""]
    L += [f"- {r['book']} {r['pos_id']}: {r['decision']} (p atualizado {r['p_updated']})"
          + (f", novo stop {r['new_stop']}" if r.get("new_stop") is not None else "")
          + (f" — erro: {r['error']}" if r.get("error") else "") for r in fin["reviews"]] or ["- Nenhuma."]
    L += ["", "## Outlook e previsões", ""]
    for t, d in docs["draft"].items():
        o = d.get("outlook") or {}
        L += [f"### {TRADER_NAME[t]}", ""] + [f"- **{m}:** {o.get(m)}" for m in packet["markets"]]
        L += [f"- Previsão {p['id']} (p = {p['p']}, até {p['resolve_by']}): {p['text']}" for p in o.get("predictions", [])]
        L += [f"- Memory review: {d.get('memory_review')}", ""]
    L += ["## Baseline Mecânico desta semana", ""]
    if not fin.get("mechanical_plan_matches_open", True):
        L += ["> **O plano do Baseline mudou entre a abertura e o final (estado do ledger diferente). Revisar.**", ""]
    # 2026-12-08: as ordens uma a uma; os pulos agrupados por motivo (a lista completa fica no ledger,
    # cycle_final.mechanical). Antes, os pulos "fora do sorteio" ocupavam 70% do relatório.
    mech = fin.get("mechanical", [])
    for bk in dict.fromkeys(x["book"] for x in mech):
        xs = [x for x in mech if x["book"] == bk]
        L += [f"- {bk}: {x['symbol'] or '—'} — ordem" + (f" (p {x['p']}, EV {x['ev']})" if "p" in x else "")
              for x in xs if x["status"] == "ordered"]
        groups: dict = {}
        for x in xs:
            if x["status"] != "ordered":
                groups.setdefault(f"{x['status']}: {x['reason']}", []).append(x["symbol"] or "—")
        L += [f"- {bk}: {len(s)} {why}" + (f" ({', '.join(s)})" if len(s) <= 3 else "") for why, s in groups.items()]
    if not mech:
        L.append("- Nenhum sinal.")
    L += ["", "## Steelman e updates", ""]
    crit = {c["ticket_id"]: c for t in TRADERS for c in docs["critique"].get(t, {}).get("critiques", [])}
    for r in fin["tickets"]:
        c = crit.get(r["ticket_id"])
        L.append(f"- **{r['ticket_id']}** — steelman: {c['steelman'] if c else '—'} | update: {r['action']}"
                 + (f" — {r['new_fact']}" if r.get("new_fact") else ""))
    if fin.get("shadow_forecasts"):
        L += ["", "## Shadow forecasts", "", "| shadow_id | trader | mercado | ativo | setup | p | base rate |",
              "|---|---|---|---|---|---|---|"]
        for s in fin["shadow_forecasts"]:
            L.append(f"| {s['shadow_id']} | {TRADER_NAME[s['trader']]} | {s['market']} | {s['symbol']} | "
                     f"{s['setup']} | {s['p']} | {_br(s.get('base_rate_default'))} |")
    if fin.get("unsourced_warnings"):
        L += ["", "## Avisos de números sem fonte", ""]
        for u in fin["unsourced_warnings"]:
            L.append(f"- {TRADER_NAME[u['trader']]} ({u['stage']}): {u['warning']}")
    return "\n".join(L) + "\n"
