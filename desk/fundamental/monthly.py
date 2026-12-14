"""Ciclo mensal dos traders do Fundamental v2 (desenho aprovado, decisão 24): pacote e validação do ticket.

Esta parte cobre a abertura do ciclo (pacote congelado com os dossiês) e o validador do rascunho. As etapas cegas
(cofre, compromissos, lock, red team, update, final) seguem o protocolo do domingo do v1.2 e entram em seguida.

Arquivos públicos do ciclo: `cycles_fund/{ciclo}/` (a Carren lê). O ciclo é a data do domingo (AAAA-MM-DD).

Dossiês (decisão 28, que reverte a 25): gerados na abertura só para os nomes dos pacotes W e C (top 50 de cada pool,
com o teto setorial) e para os ativos das posições abertas dos books FUND (revisões e objeções com dossiê novo), e
guardados fora do Drive (`dossiers_dir`). Ticket novo só de nome dos pacotes do ciclo; como os dois traders veem o
mesmo conjunto, não há pedido de dossiê durante o rascunho (não há o que revelar).

Marcos (decisão 29): 2 padronizados, que o desk monta do dossiê congelado (`dossier.standard_milestones`; o trader
dá só o p), mais no máximo 1 marco variante livre (`variant_milestone`).
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
from datetime import date, timedelta
from pathlib import Path

from .. import calendars
from ..config import LOCAL_DIR, REPO_ROOT
from ..ledger import Ledger
from . import dossier, facts

MARKETS = ("BR", "US")
FUND_BOOK = {"BR": "FUND-BR", "US": "FUND-US"}
TRADERS = ("WB", "CM")
TRADER_POOL = {"WB": "W", "CM": "C"}
MAX_TICKETS = 2            # por trader por mercado (plano, Seção 4)
MAX_TICKETS_MONTH1 = 4     # ciclo de montagem
MAX_KILL = 3
MAX_VARIANT_MILESTONES = 1   # decisão 29: 2 marcos padronizados do desk + 0 ou 1 marco variante do trader
P_RANGE = (0.01, 0.99)
TEXT_LIMITS = {"thesis": 4, "variant_perception": 1}   # frases


def cycles_dir() -> Path:
    return Path(os.environ.get("ROBOTSTREET_CYCLES_FUND", REPO_ROOT / "cycles_fund"))


def dossiers_dir(cycle: str, market: str) -> Path:
    root = Path(os.environ.get("ROBOTSTREET_DOSSIES_FUND", LOCAL_DIR / "fundamental" / "dossies"))
    return root / cycle / market


def pools_dir() -> Path:
    return Path(os.environ.get("ROBOTSTREET_POOLS", REPO_ROOT / "fundamental" / "pools"))


class CycleError(RuntimeError):
    pass


def _true(v) -> bool:
    return str(v).strip().lower() in ("1", "true")


def screen_rows(market: str, as_of: date) -> list[dict]:
    p = pools_dir() / f"{market}_{as_of.isoformat()}.csv"
    if not p.exists():
        raise CycleError(f"sem screen {p.name}: rode o screen do último pregão do mês antes")
    with open(p, encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def packet_names(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r.get("status") == "ok" and (_true(r.get("pacote_w")) or _true(r.get("pacote_c")))]


def held_symbols(positions: list[dict] | None, market: str) -> list[str]:
    """Ativos das posições abertas do book FUND do mercado (têm dossiê no ciclo mesmo fora dos pacotes; decisão 28)."""
    return sorted({p["symbol"] for p in positions or [] if p.get("book") == FUND_BOOK[market] and p.get("symbol")})


# ================================================================================================ abertura
def open_cycle(lg: Ledger, cycle: date, screen_as_of: dict[str, date], positions: list[dict] | None = None,
               month1: bool | None = None, progress=None, force: bool = False, reason: str | None = None) -> dict:
    """Gera o pacote (dossiês dos nomes dos pacotes e das posições abertas, tabela, regras) e grava o hash no ledger.

    `screen_as_of`: pregão do screen de cada mercado. `positions`: posições abertas dos books FUND
    (pos_id, book, symbol, author, entry_date…), para as páginas de revisão.
    `month1`: ciclo de montagem. Sem valor, vem do ledger (nenhum `monthly_open` anterior); com valor, tem de bater
    com o ledger. O pregão do screen de cada mercado tem de ser o da agenda (`agenda.screen_date`). Fora disso, só
    com `force` e `reason` (o motivo vai para o evento do ledger)."""
    cid = cycle.isoformat()
    events = lg.read()
    if any(e.get("type") == "monthly_open" and e.get("cycle") == cid for e in events):
        raise CycleError(f"ciclo {cid} já aberto")
    done = {e["cycle"] for e in events if e.get("type") == "monthly_final"}
    unfinished = [e["cycle"] for e in events if e.get("type") == "monthly_open" and e["cycle"] not in done]
    if unfinished:
        raise CycleError(f"ciclo {unfinished[-1]} ainda não terminou")
    from .agenda import screen_date                          # import tardio: a agenda importa este módulo
    first = not any(e.get("type") == "monthly_open" for e in events)
    deviations = []
    if month1 is None:
        month1 = first
    elif bool(month1) != first:
        deviations.append(f"month1={bool(month1)}, mas o ledger diz {'primeiro ciclo' if first else 'já houve ciclo'}")
    for m, as_of in screen_as_of.items():
        want = screen_date(m, cycle)
        if as_of != want:
            deviations.append(f"screen de {m} em {as_of}, a agenda pede {want}")
    if deviations and not (force and str(reason or "").strip()):
        raise CycleError("abertura fora da agenda: " + "; ".join(deviations) + " (para abrir assim: force e reason)")
    out = cycles_dir() / cid
    entry = {m: calendars.next_session(m, cycle + timedelta(days=1), include_today=True).isoformat() for m in MARKETS}
    pk = {"cycle": cid, "month1": month1, "screen_as_of": {m: d.isoformat() for m, d in screen_as_of.items()},
          "entry_date": entry, "max_tickets": MAX_TICKETS_MONTH1 if month1 else MAX_TICKETS, "markets": {}}
    for m, as_of in screen_as_of.items():
        rows = screen_rows(m, as_of)
        names = packet_names(rows)
        # decisão 28: só os pacotes W e C, mais os ativos das posições abertas (mesmo fora dos pacotes ou do screen)
        held = held_symbols(positions, m)
        in_pk = {r["symbol"] for r in names}
        by_sym = {r["symbol"]: r for r in rows}
        todo = names + [by_sym.get(s) or {"symbol": s} for s in held if s not in in_pk]
        ddir = dossiers_dir(cid, m)
        fss = {}
        if m == "BR":
            from . import cvm
            fss = cvm.load([r["symbol"] for r in todo], as_of)
        hashes, errors = {}, {}
        for i, r in enumerate(todo, 1):
            s = r["symbol"]
            try:
                hashes[s] = _reuse(ddir, s, as_of) or dossier.write(dossier.build(m, s, as_of, r, fs=fss.get(s)), ddir)["sha256"]
            except Exception as e:  # noqa: BLE001 — o nome fica sem dossiê, com o erro registrado
                errors[s] = f"{type(e).__name__}: {str(e)[:120]}"
            if progress:
                progress(m, i, len(todo), s)
        for s in list(errors):                                     # segunda tentativa (rede ou Drive instável)
            r = next(x for x in todo if x["symbol"] == s)
            try:
                hashes[s] = dossier.write(dossier.build(m, s, as_of, r, fs=fss.get(s)), ddir)["sha256"]
                del errors[s]
            except Exception as e:  # noqa: BLE001
                errors[s] = f"{type(e).__name__}: {str(e)[:120]}"
        hashes = dict(sorted(hashes.items()))
        table = [{k: r.get(k) for k in ("symbol", "name", "sector", "pool_w", "pool_c", "pacote_w", "pacote_c",
                                        "score_w", "score_c", "roic", "revenue_ttm_yoy", "fcf_yield",
                                        "earnings_yield", "net_debt_ebitda", "flags")} for r in names]
        pk["markets"][m] = {"book": FUND_BOOK[m], "base_rates": dossier.base_rates(m), "table": table,
                            "dossiers": hashes, "dossier_errors": errors, "held": held,
                            "universe": sorted(r["symbol"] for r in rows)}
    pk["positions"] = positions or []
    out.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(pk, ensure_ascii=False, sort_keys=True, indent=1).encode("utf-8")
    (out / "packet.json").write_bytes(raw)
    (out / "packet.md").write_text(packet_markdown(pk, {m: dossiers_dir(cid, m) for m in pk["markets"]}), encoding="utf-8")
    sha = hashlib.sha256(raw).hexdigest()
    md_sha = hashlib.sha256((out / "packet.md").read_bytes()).hexdigest()   # o que a Carren lê também fica no ledger
    ev = {"type": "monthly_open", "date": date.today().isoformat(), "cycle": cid, "orchestrator": "WB", "packet_sha256": sha,
          "packet_md_sha256": md_sha,
          "screen_as_of": pk["screen_as_of"], "entry_date": entry,
          "dossiers": {m: len(pk["markets"][m]["dossiers"]) for m in pk["markets"]},   # os hashes estão no pacote
          **({"forced": deviations, "forced_reason": reason} if deviations else {})}
    lg.append_batch([ev], expect_last_seq=events[-1]["seq"] if events else 0)
    return {"cycle": cid, "packet_sha256": sha, "dir": str(out),
            "dossiers": {m: len(v["dossiers"]) for m, v in pk["markets"].items()},
            "dossier_errors": {m: v["dossier_errors"] for m, v in pk["markets"].items() if v["dossier_errors"]}}


def load_packet(cycle: str) -> dict:
    return json.loads((cycles_dir() / cycle / "packet.json").read_text(encoding="utf-8"))


def _reuse(ddir: Path, symbol: str, as_of: date) -> str | None:
    """Abertura interrompida: reaproveita o dossiê já gravado com a mesma data de corte."""
    p = ddir / f"{symbol}.json"
    if not p.exists():
        return None
    raw = p.read_bytes()
    try:
        if json.loads(raw).get("as_of") != as_of.isoformat():
            return None
    except ValueError:
        return None
    return hashlib.sha256(raw).hexdigest()


def load_dossier(cycle: str, market: str, symbol: str, expect: str | None = None) -> dict | None:
    """O dossiê do ciclo, ou None se não existe. Com `expect` (o SHA-256 gravado no pacote), confere o arquivo:
    dossiê sumido ou mudado depois da abertura é erro (CycleError), não dado."""
    p = dossiers_dir(cycle, market) / f"{symbol}.json"
    if not p.exists():
        if expect is not None:
            raise CycleError(f"dossiê {market}/{symbol} do ciclo {cycle} sumiu (hash esperado no pacote)")
        return None
    raw = p.read_bytes()
    if expect is not None and hashlib.sha256(raw).hexdigest() != expect:
        raise CycleError(f"dossiê {market}/{symbol} do ciclo {cycle} não confere com o hash do pacote")
    return json.loads(raw.decode("utf-8"))


def _f(x, pct=True):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return "—"
    return f"{v * 100:.0f}%" if pct else f"{v:.1f}"


def packet_markdown(pk: dict, ddirs: dict | None = None) -> str:
    L = [f"# Pacote do ciclo mensal {pk['cycle']}", "",
         f"Screens: {', '.join(f'{m} em {d}' for m, d in pk['screen_as_of'].items())}. Entradas na abertura de "
         f"{', '.join(f'{m} {d}' for m, d in pk['entry_date'].items())}.", "",
         "## Regras do ciclo", "",
         f"- Até {pk['max_tickets']} tickets novos por trader por mercado{' (ciclo de montagem)' if pk['month1'] else ''}.",
         "- Tickets só de nomes dos pacotes W e C deste ciclo (decisão 28). Nome do seu pacote usa a base rate do seu pool "
         "(W para o Wharlie, C para a Carren); nome só no pacote do outro estilo usa a mais alta entre a do seu pool e a "
         "do universo (decisão 26).",
         "- Admissão: p_cons (média do seu p pós-debate e do p_critico) ≥ base rate da linha do ticket + 5 p.p.",
         "- Todo número do ticket vem do dossiê. Número citado no texto que não aparece no dossiê é registrado como aviso.",
         "- Kill criteria só sobre métricas permitidas no dossiê da empresa.",
         "- Marcos (decisão 29): os 2 padronizados do dossiê (seção \"Marcos padronizados\"; você dá só o p de cada um em "
         "standard_milestones) e, se quiser, 1 marco variante (variant_milestone) da sua variant perception.",
         "- Dossiês: só os nomes dos pacotes e os ativos das posições abertas. Não há pedido de dossiê durante o rascunho.", ""]
    for m, mk in pk["markets"].items():
        br = mk["base_rates"]
        L += [f"## {mk['book']}", "", "| Conjunto | p12 | Admissão |", "|---|---|---|"]
        for k in ("W", "C", "universo"):
            L.append(f"| {k} | {_f(br[k]['p12'])} | {_f(br[k]['admissao'])} |")
        extra = [s for s in mk.get("held", []) if s not in {r["symbol"] for r in mk["table"]}]
        L += ["", f"Pacotes: {len(mk['table'])} nomes; universo do screen: {len(mk['universe'])}; "
                  f"dossiês: {len(mk['dossiers'])}" + (f", em `{ddirs[m]}`" if ddirs else "") + "."
              + (f" Fora dos pacotes, só para revisão e objeção (posições abertas): {', '.join(extra)}." if extra else ""), "",
              "| Ativo | Empresa | Setor | Pacote | Score W | Score C | ROIC | Rec a/a | FCF yield | E. yield | DL/EBITDA | Avisos |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in sorted(mk["table"], key=lambda r: -max(float(r["score_w"] or 0), float(r["score_c"] or 0))):
            tag = "+".join(p for p in ("W", "C") if _true(r[f"pacote_{p.lower()}"]))
            L.append(f"| {r['symbol']} | {(r['name'] or '')[:40]} | {r['sector']} | {tag} | "
                     f"{_f(r['score_w'], False)[:4] if r['score_w'] else '—'} | {_f(r['score_c'], False)[:4] if r['score_c'] else '—'} | "
                     f"{_f(r['roic'])} | {_f(r['revenue_ttm_yoy'])} | {_f(r['fcf_yield'])} | {_f(r['earnings_yield'])} | "
                     f"{_f(r['net_debt_ebitda'], False)} | {r['flags'] or ''} |")
        if mk["dossier_errors"]:
            L += ["", "Sem dossiê (erro na geração): " + ", ".join(f"{s} ({e})" for s, e in mk["dossier_errors"].items())]
        L.append("")
    L += ["## Posições abertas", ""]
    if pk["positions"]:
        for p in pk["positions"]:
            L.append(f"- {p.get('pos_id')}: {p.get('symbol')} ({p.get('book')}, autor {p.get('author')}, entrada {p.get('entry_date')})")
    else:
        L.append("Nenhuma.")
    return "\n".join(L) + "\n"


# ================================================================================================ validação
_NUM = re.compile(r"(?<![\w.])[-−]?\d{1,3}(?:[.\s]\d{3})*(?:,\d+)?(?!\d|[.,]\d)|(?<![\w.,])[-−]?\d+(?:[.,]\d+)?(?!\d)")
_NUM_EN = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")     # release em inglês: 3,400.5


def _sentences(text: str) -> int:
    return len([s for s in re.split(r"(?<=[.!?])\s+", (text or "").strip()) if s])


def _parse_num(tok: str) -> tuple[float, int] | None:
    """(valor, casas decimais citadas). Aceita 1.596 e 1.596,3 (milhar pt-BR), 40,1 e 40.1."""
    t = tok.replace("−", "-").replace(" ", "")
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", t):
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", ".")
    try:
        v = float(t)
    except ValueError:
        return None
    return v, (len(t.split(".")[1]) if "." in t else 0)


def _dossier_numbers(d: dict) -> tuple[list[float], set[tuple[float, int]]]:
    """Números do dossiê: (valores dos campos, nas escalas em que um texto os citaria; números do release como
    escritos, com as casas decimais). O release tem milhares de números, então ali vale só a citação literal."""
    out = []

    def walk(x):
        if isinstance(x, bool):
            return
        if isinstance(x, (int, float)):
            v = float(x)
            if abs(v) >= 1e5:                 # dinheiro e ações: citados em milhões ou bilhões
                out.extend((v / 1e6, v / 1e9))
            elif abs(v) <= 10:                # razões: citadas como fração, em % ou como múltiplo (ROIC de 352%)
                out.extend((v, v * 100))
            else:                             # preços, múltiplos, contagens
                out.append(v)
        elif isinstance(x, dict):
            for k, y in x.items():
                if k != "release":
                    walk(y)
        elif isinstance(x, list):
            for y in x:
                walk(y)
        elif isinstance(x, str):
            if _ISO_DATE.fullmatch(x.strip()):        # datas: "2026-09-30" não pode virar 9, 30 e −30
                return
            for tok in _NUM.findall(x[:200]):
                v = _parse_num(tok)
                if v is not None:
                    out.append(v[0])

    walk(d)
    lit: set[tuple[float, int]] = set()
    rel = (d.get("release") or {}).get("text") or ""
    for tok in _NUM.findall(rel):                  # leitura pt-BR (release da CVM)
        v = _parse_num(tok)
        if v is not None:
            lit.add((round(v[0], v[1]), v[1]))
    for tok in _NUM_EN.findall(rel):               # leitura em inglês (8-K da SEC): vírgula de milhar
        t = tok.replace(",", "")
        try:
            lit.add((round(float(t), len(t.split(".")[1]) if "." in t else 0), len(t.split(".")[1]) if "." in t else 0))
        except ValueError:
            pass
    lit |= {(-v, dec) for v, dec in lit if v < 0}        # "caiu 3,2%" cita o −3,2% do release em valor absoluto
    return out, lit


_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def has_quantity(text: str) -> bool:
    """Pelo menos um número que não é ano nem contagem pequena (até 12): um dado quantitativo de verdade."""
    for tok in _NUM.findall(text or ""):
        pv = _parse_num(tok)
        if pv and not ((1990 <= pv[0] <= 2100 and pv[1] == 0) or (abs(pv[0]) <= 12 and pv[1] == 0)):
            return True
    return False


def unsourced_numbers(text: str, dossier_doc: dict, extra: tuple = ()) -> list[str]:
    """Números do texto que não aparecem no dossiê. Nos campos do dossiê, um número citado com d casas decimais
    confere se algum valor, arredondado a d casas, dá o mesmo número. No release, só a citação literal (mesmo valor,
    mesmas casas). Anos e contagens pequenas (até 12) não contam."""
    vals, lit = _dossier_numbers(dossier_doc)
    known = vals + [float(x) for x in extra]
    known += [-k for k in known if k < 0]     # "caiu 8,0%" cita o −8,0% do dossiê em valor absoluto
    miss = []
    for tok in _NUM.findall(text or ""):
        pv = _parse_num(tok)
        if pv is None:
            continue
        v, dec = pv
        if (1990 <= v <= 2100 and dec == 0) or (abs(v) <= 12 and dec == 0):
            continue
        if (round(v, dec), dec) in lit:
            continue
        tol = 0.5 * 10 ** -dec + 1e-9
        if not any(abs(v - k) <= tol for k in known):
            miss.append(tok)
    return miss


def _num(x, what, errs, lo=None, hi=None):
    try:
        v = float(x)
    except (TypeError, ValueError):
        errs.append(f"{what}: número obrigatório")
        return None
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        errs.append(f"{what}: fora de [{lo}, {hi}]")
        return None
    return v


def _predicate(k: dict, where: str, entry_metrics: dict, errs: list, milestone: bool = False) -> None:
    metric = k.get("metric")
    ok, why = facts.predicate_allowed(metric, entry_metrics)
    if not ok:
        errs.append(f"{where}: {why}")
    if k.get("op") not in ("<", ">", "<=", ">="):
        errs.append(f"{where}: op deve ser <, >, <= ou >=")
    _num(k.get("value"), f"{where}.value", errs)
    cq = k.get("consecutive_quarters", 1)
    if milestone and "consecutive_quarters" in k:
        errs.append(f"{where}: marco é o próximo trimestre; consecutive_quarters não se aplica")
    elif not isinstance(cq, int) or not 1 <= cq <= 4:
        errs.append(f"{where}: consecutive_quarters entre 1 e 4")


def _milestones(t: dict, w: str, d: dict, entry_metrics: dict, errs: list, warns: list, sym: str) -> list[dict]:
    """Marcos do ticket (decisão 29), na ordem em que o crítico dá o milestones_p_critico: primeiro os padronizados
    (métrica, operador e limite montados pelo desk a partir do dossiê congelado; do trader, só o p), depois o marco
    variante opcional. O campo `milestones` não é aceito no rascunho: quem monta a lista é o desk."""
    if "milestones" in t:
        errs.append(f"{w}.milestones: o desk monta os marcos (decisão 29); envie standard_milestones "
                    "({métrica: p}) e, se quiser, um variant_milestone")
    std = dossier.standard_milestones(d["current"])
    want = [x["metric"] for x in std]
    sm = t.get("standard_milestones")
    if sm is None and not std:
        sm = {}
    out = []
    if not isinstance(sm, dict) or set(sm) != set(want):
        got = ", ".join(sorted(sm)) if isinstance(sm, dict) else type(sm).__name__
        errs.append(f"{w}.standard_milestones: um p para cada marco padronizado do dossiê de {sym}: "
                    f"{{{', '.join(want) or 'nenhum'}}} (recebido: {got or 'nada'})")
    else:
        for x in std:
            out.append({**x, "p": _num(sm[x["metric"]], f"{w}.standard_milestones.{x['metric']}", errs, *P_RANGE)})
    if not std:
        warns.append(f"{w} ({sym}): dossiê sem métrica para marco padronizado; o ticket fica só com o marco variante")
    vm = t.get("variant_milestone")
    if isinstance(vm, list):
        errs.append(f"{w}.variant_milestone: no máximo {MAX_VARIANT_MILESTONES} marco variante (um objeto, não lista)")
    elif vm is not None:
        where = f"{w}.variant_milestone"
        if not isinstance(vm, dict):
            errs.append(f"{where}: objeto com text, metric, op, value e p")
            return out
        if not (vm.get("text") or "").strip():
            errs.append(f"{where}.text: obrigatório")
        _predicate(vm, where, entry_metrics, errs, milestone=True)
        p = _num(vm.get("p"), f"{where}.p", errs, *P_RANGE)
        try:
            val = float(vm.get("value"))
        except (TypeError, ValueError):
            val = None
        if any(x["metric"] == vm.get("metric") and x["op"] == vm.get("op") and val is not None
               and abs(x["value"] - val) < 1e-12 for x in std):
            errs.append(f"{where}: igual a um marco padronizado; o marco variante testa a sua variant perception")
        out.append({"kind": "variant", "variant": True, "text": str(vm.get("text") or "").strip(),
                    "metric": vm.get("metric"), "op": vm.get("op"), "value": val, "p": p})
    return out


def validate_draft(doc: dict, trader: str, packet: dict, cycle: str, model: str) -> tuple[dict, list[str], list[str]]:
    """Confere o rascunho e devolve (documento enriquecido, erros, avisos). Erro recusa o envio; aviso só registra."""
    errs: list[str] = []
    warns: list[str] = []
    if trader not in TRADERS:
        raise CycleError(f"trader {trader}?")
    tickets_out = []
    by_market: dict[str, int] = {}
    positions = {p["pos_id"]: p for p in packet.get("positions", [])}
    for i, t in enumerate(doc.get("tickets") or []):
        w = f"tickets[{i}]"
        m = next((mk for mk, v in packet["markets"].items() if v["book"] == t.get("book")), None)
        if m is None:
            errs.append(f"{w}: book deve ser {' ou '.join(v['book'] for v in packet['markets'].values())}")
            continue
        by_market[m] = by_market.get(m, 0) + 1
        sym = str(t.get("symbol") or "").upper()
        mk = packet["markets"][m]
        if sym not in mk["universe"]:
            errs.append(f"{w}: {sym} fora do universo do screen de {m}")
            continue
        sc = next((r for r in mk["table"] if r["symbol"] == sym), None)
        in_w, in_c = bool(sc and _true(sc["pacote_w"])), bool(sc and _true(sc["pacote_c"]))
        if not (in_w or in_c):      # decisão 28: ticket novo só de nome dos pacotes do ciclo
            errs.append(f"{w}: {sym} fora dos pacotes W e C do ciclo em {m}: tickets novos só de nomes dos pacotes "
                        "(decisão 28; a tabela do packet.md lista os nomes)")
            continue
        if any(p["symbol"] == sym and p["book"] == mk["book"] for p in positions.values()):
            errs.append(f"{w}: já há posição em {sym} no {mk['book']}")
        want = mk["dossiers"].get(sym)
        d = load_dossier(cycle, m, sym, expect=want) if want else None    # sem hash no pacote: sem dossiê
        if d is None:
            errs.append(f"{w}: {sym} sem dossiê no ciclo (fora do status ok do screen ou erro na geração)")
            continue
        for fld, n in TEXT_LIMITS.items():
            if not (t.get(fld) or "").strip():
                errs.append(f"{w}.{fld}: obrigatório")
            elif _sentences(t[fld]) > n:
                errs.append(f"{w}.{fld}: no máximo {n} frase(s)")
        for fld in ("adjust_reason", "pre_mortem"):
            if not (t.get(fld) or "").strip():
                errs.append(f"{w}.{fld}: obrigatório")
        p = _num(t.get("p"), f"{w}.p", errs, *P_RANGE)
        p6 = _num(t.get("p6"), f"{w}.p6", errs, *P_RANGE)
        fv = t.get("fair_value") or {}
        _num(fv.get("per_share"), f"{w}.fair_value.per_share", errs, 0.0001)
        if not (fv.get("method") or "").strip():
            errs.append(f"{w}.fair_value.method: obrigatório")
        entry_metrics = {**d["current"], "flags": d["flags"]}
        kc = t.get("kill_criteria") or []
        if not 1 <= len(kc) <= MAX_KILL:
            errs.append(f"{w}.kill_criteria: de 1 a {MAX_KILL} predicados")
        for j, k in enumerate(kc):
            _predicate(k, f"{w}.kill_criteria[{j}]", entry_metrics, errs)
        ms = _milestones(t, w, d, entry_metrics, errs, warns, sym)
        own = TRADER_POOL[trader]
        outside = not (in_w if trader == "WB" else in_c)
        pool = own
        if outside:     # decisão 26: fora do próprio pacote, a linha mais dura entre o próprio pool e o universo
            pool = max((own, "universo"), key=lambda k: mk["base_rates"][k]["admissao"])
        br = mk["base_rates"][pool]
        text = " ".join(str(t.get(k) or "") for k in ("thesis", "variant_perception", "adjust_reason", "pre_mortem"))
        text += " " + str(fv.get("method") or "")
        extra = [br["p12"] * 100, br["p6"] * 100, br["admissao"] * 100, (p or 0) * 100, (p6 or 0) * 100,
                 float(fv.get("per_share") or 0)] + [float(k.get("value") or 0) * s for k in kc + ms for s in (1, 100)]
        miss = unsourced_numbers(text, d, tuple(extra))
        if miss:
            warns.append(f"{w} ({sym}): números sem fonte no dossiê: {', '.join(miss[:8])}")
        base = {k: v for k, v in t.items() if k not in ("standard_milestones", "variant_milestone")}
        tickets_out.append({**base, "milestones": ms, "symbol": sym, "market": m, "trader": trader, "cycle": cycle,
                            "ticket_id": f"{cycle}-{trader}-{m}-{sym}", "pool": pool, "fora_do_pacote": outside,
                            "in_pacote_w": in_w, "in_pacote_c": in_c,
                            "base_rate": {"p12": br["p12"], "p6": br["p6"], "admissao": br["admissao"]},
                            "entry_metrics": {k: d["current"].get(k) for k in facts.KILL_METRICS},
                            "entry_flags": d["flags"], "price_ref": d["current"].get("price"),
                            "entry_period_end": d["current"].get("period_end"),
                            "dossier_sha256": packet["markets"][m]["dossiers"].get(sym), "model": model,
                            "unsourced_numbers": miss})
    for m, n in by_market.items():
        if n > packet["max_tickets"]:
            errs.append(f"{FUND_BOOK[m]}: no máximo {packet['max_tickets']} tickets por trader")
    ids = [t["ticket_id"] for t in tickets_out]
    if len(ids) != len(set(ids)):
        errs.append("ticket repetido no mesmo ativo e mercado")
    nothing = {x.get("book"): x for x in doc.get("nothing") or []}
    for m, mk in packet["markets"].items():
        has = by_market.get(m, 0) > 0
        if has and mk["book"] in nothing:
            errs.append(f"nothing: {mk['book']} tem ticket")
        if not has and not (nothing.get(mk["book"], {}).get("reason") or "").strip():
            errs.append(f"nothing: obrigatório para {mk['book']} (motivo e melhor rejeitado)")
    mine = {k: p for k, p in positions.items() if p.get("author") == trader or trader in (p.get("authors") or [])}
    seen = set()
    for j, r in enumerate(doc.get("reviews") or []):
        pid = r.get("pos_id")
        if pid not in mine:
            errs.append(f"reviews[{j}]: {pid} não é posição sua")
            continue
        if pid in seen:
            errs.append(f"reviews[{j}]: revisão repetida de {pid}")
            continue
        seen.add(pid)
        if r.get("decision") not in ("MANTER", "VENDER", "TRIM"):
            errs.append(f"reviews[{j}].decision: MANTER, VENDER ou TRIM")
        _num(r.get("p_updated"), f"reviews[{j}].p_updated", errs, *P_RANGE)
        if not (r.get("reason") or "").strip():
            errs.append(f"reviews[{j}].reason: obrigatório")
    for pid in set(mine) - seen:
        errs.append(f"reviews: falta a revisão de {pid}")
    enriched = {**doc, "tickets": tickets_out, "trader": trader, "cycle": cycle, "model": model}
    return enriched, errs, warns
