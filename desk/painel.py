"""Painel de uma página do desk (`PAINEL.md` na raiz do projeto), para o Vitor ler em 2 minutos.

Gerado no fim de cada rotina diária do v2 (`scripts/rotina_fundamental.cmd`) e quando se quiser:
`python -m desk.painel [--alerta]`. Só leitura: ledgers, logs das rotinas e relatórios.

Blocos:
1. Semáforo: as duas rotinas diárias rodaram no horário e sem erro? As cadeias de hash conferem? Há alerta de dado,
   pregão esperando, book em kill switch, posição congelada ou revisão aberta?
2. Pendências do Vitor: só o que precisa de decisão dele.
3. Books: uma linha por book (cota, drawdown, posições, caixa).
4. Placar: tickets e previsões pontuados (de `reports/pontuacao_v12.md`, se existir) e os últimos relatórios.

Com `--alerta`, se o semáforo não estiver verde, dispara `scripts/alerta.ps1` (notificação do Windows).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

from .config import REPO_ROOT
from .ledger import Ledger

LOGS = Path(os.environ.get("LOCALAPPDATA", "")) / "robotstreet" / "logs"
OUT = REPO_ROOT / "PAINEL.md"
# horários das rotinas no Agendador do Windows: dias da semana (0 = segunda) → hora
SCHEDULE = {"diaria": {**{d: (22, 0) for d in range(5)}, 5: (9, 0)},
            "mecfund": {**{d: (22, 30) for d in range(5)}, 5: (9, 30)}}
GRACE = timedelta(minutes=45)
IN_PROGRESS_WINDOW = timedelta(hours=2)   # log recente sem RC = outra rotina ainda rodando (amarelo, não vermelho)


def last_due(kind: str, now: datetime) -> datetime:
    """Último horário agendado da rotina até agora."""
    for back in range(8):
        d = (now - timedelta(days=back)).date()
        hm = SCHEDULE[kind].get(d.weekday())
        if hm:
            t = datetime(d.year, d.month, d.day, *hm)
            if t <= now:
                return t
    raise RuntimeError("sem horário agendado na última semana")


def _sections(text: str) -> list[tuple[str, object]]:
    """O log é uma sequência de '=== título' seguidos da saída (JSON, quando der para ler)."""
    out = []
    for part in re.split(r"^=== ", text, flags=re.M)[1:]:
        head, _, body = part.partition("\n")
        try:
            out.append((head.strip(), json.loads(body)))
        except ValueError:
            out.append((head.strip(), body.strip()))
    return out


def _problems(obj, path="") -> list[str]:
    """Procura `waiting` preenchido e listas/dicionários de erros não vazios em qualquer nível."""
    found = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "waiting" and v:
                found.append(f"{path}{k}: {json.dumps(v, ensure_ascii=False)[:160]}")
            elif k in ("errors", "erros") and v:
                found.append(f"{path}{k}: {json.dumps(v, ensure_ascii=False)[:160]}")
            else:
                found += _problems(v, f"{path}{k}.")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            found += _problems(v, path)
    return found


def routine_status(kind: str, now: datetime) -> dict:
    logs = sorted(LOGS.glob(f"{kind}_*.log"), key=lambda p: p.stat().st_mtime)
    due = last_due(kind, now)
    if not logs:
        return {"ok": False, "msg": "nenhum log encontrado"}
    lg = logs[-1]
    ran = datetime.fromtimestamp(lg.stat().st_mtime)
    text = lg.read_text(encoding="utf-8", errors="replace")
    rc = re.findall(r"^=== RC=(\d+)", text, flags=re.M)
    probs = [f"{h}: {p}" for h, body in _sections(text) for p in _problems(body)]
    issues = []
    if ran + GRACE < due:
        issues.append(f"não rodou no horário de {due:%d/%m %H:%M} (último log: {ran:%d/%m %H:%M})")
    if not rc:
        if now - ran < IN_PROGRESS_WINDOW:
            issues.append("em andamento (sem linha RC ainda)")
        else:
            issues.append("log incompleto (sem linha RC)")
    elif rc[-1] != "0":
        issues.append(f"terminou com erro (código {rc[-1]})")
    if "Traceback" in text:
        issues.append("o log tem um Traceback")
    issues += probs
    return {"ok": not issues, "log": lg.name, "ran": ran.strftime("%d/%m %H:%M"), "issues": issues}


def ledger_status(path: str, since: date) -> dict:
    try:
        ev = Ledger(REPO_ROOT / path).read(verify=True)
    except Exception as e:
        return {"ok": False, "issues": [f"cadeia de hash: {type(e).__name__}: {e}"], "events": []}
    alerts = [e for e in ev if e.get("type") == "data_alert" and str(e.get("date", "")) >= since.isoformat()]
    return {"ok": True, "n": len(ev), "events": ev,
            "issues": [f"data_alert {e.get('kind')} em {e.get('symbol')} ({e.get('date')})" for e in alerts]}


def _dec(s: str) -> str:
    return s.replace(".", ",")


def _money(x, cur):
    sym = "R$" if cur == "BRL" else "US$"
    return f"{sym} {x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _ascii(s: str) -> str:
    """Transliteração limpa para ASCII (alerta.ps1 / PowerShell 5.1 sem trocar acentos por '?')."""
    s = s.replace("—", "-").replace("–", "-")
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")


def build(now: datetime | None = None) -> dict:
    now = now or datetime.now()
    today = now.date()
    since = (now - timedelta(days=14)).date()
    from . import books, scoring
    from .fundamental import mecfund, reviews
    red, yellow, pend = [], [], []
    rot = {k: routine_status(k, now) for k in ("diaria", "mecfund")}
    for k, s in rot.items():
        if s["ok"]:
            continue
        issues = s.get("issues") or [s.get("msg", "")]
        # pregão esperando dado ou outra rotina ainda em andamento é amarelo; o resto é vermelho
        soft = all("waiting" in i or "em andamento" in i for i in issues)
        (yellow if soft else red).extend(f"rotina {k}: {i}" for i in issues)
    led = {"v1.2": ledger_status("ledger/ledger.jsonl", since),
           "v2": ledger_status("ledger/fundamental.jsonl", since)}
    for k, s in led.items():
        if not s["ok"]:
            red += [f"ledger {k}: {i}" for i in s["issues"]]
        else:
            yellow += [f"ledger {k}: {i}" for i in s["issues"]]
    rows = []
    if led["v1.2"]["ok"]:
        ev1 = led["v1.2"]["events"]
        st = books.replay(ev1)
        for b in st.books.values():
            s = books.summary(b)
            frozen = [p["symbol"] for p in s["positions"] if p.get("frozen")]
            if s["killed"]:
                pend.append(f"{b.book}: kill switch ativo (`desk.py kill-reset`, decisão sua)")
            if frozen:
                pend.append(f"{b.book}: posição congelada por desdobramento suspeito em {', '.join(frozen)} "
                            f"(`desk.py unfreeze`, decisão sua)")
            rows.append(("v1.2", s["book"], s["nav_unit"], s["drawdown_pct"], len(s["positions"]),
                         _money(s["cash"], s["currency"]), s["last_date"]))
        opened1 = {e["cycle"] for e in ev1 if e.get("type") == "cycle_open"}
        finals1 = {e["cycle"] for e in ev1 if e.get("type") == "cycle_final"}
        for cyc in sorted(opened1 - finals1):
            yellow.append(f"v1.2: ciclo de domingo {cyc} aberto sem fechamento")
        try:
            res = scoring.load_resolutions(REPO_ROOT / "cycles" / "resolucoes_previsoes.json")
        except Exception as e:
            red.append(f"v1.2: resolucoes_previsoes.json inválido ({type(e).__name__}: {e})")
        else:
            late = [p["id"] for p in scoring.predictions(ev1)
                    if (res.get(p["id"]) or {}).get("o") not in (0, 1) and p["resolve_by"] < today.isoformat()]
            if late:
                pend.append(f"v1.2: {len(late)} previsão(ões) vencida(s) sem resolução em "
                            f"`cycles/resolucoes_previsoes.json` ({', '.join(late[:5])}"
                            + (f" +{len(late) - 5}" if len(late) > 5 else "") + ")")
    if led["v2"]["ok"]:
        ev2 = led["v2"]["events"]
        st2 = mecfund.replay(ev2)
        for b in st2.books.values():
            s = mecfund.summary(b)
            if s.get("review"):
                pend.append(f"{b.book}: queda de 25% da cota, revisão do Vitor pendente")
            rows.append(("v2", s["book"], s["nav_unit"], s["drawdown_pct"], len(s["positions"]),
                         _money(s["cash"], s["currency"]), s["last_date"]))
        opened2 = {e["cycle"] for e in ev2 if e.get("type") == "monthly_open"}
        finals2 = {e["cycle"] for e in ev2 if e.get("type") == "monthly_final"}
        for cyc in sorted(opened2 - finals2):
            yellow.append(f"v2: ciclo mensal {cyc} aberto sem fechamento")
        open_rv = reviews.open_reviews(ev2)
        if open_rv:
            labels = sorted(f"{r['book']} {r['symbol']} ({pid})" for pid, r in open_rv.items())
            pend.append(f"v2: {len(labels)} revisão(ões) extraordinária(s) aberta(s) ({', '.join(labels[:5])}"
                        + (f" +{len(labels) - 5}" if len(labels) > 5 else "") + ")")
    level = "VERMELHO" if red else ("AMARELO" if yellow or pend else "VERDE")
    return {"now": now, "level": level, "red": red, "yellow": yellow, "pend": pend, "rot": rot, "led": led,
            "rows": rows}


def _latest(pattern: str) -> Path | None:
    xs = sorted(REPO_ROOT.glob(pattern))
    return xs[-1] if xs else None


def markdown(p: dict) -> str:
    icon = {"VERDE": "🟢", "AMARELO": "🟡", "VERMELHO": "🔴"}[p["level"]]
    L = [f"# Painel do desk: {icon} {p['level']}", "",
         f"Atualizado em {p['now']:%d/%m/%Y %H:%M} por `python -m desk.painel` (roda no fim da rotina diária do v2).",
         "Se estiver verde, não precisa abrir log nenhum.", "", "## 1. Semáforo", ""]
    for k, s in p["rot"].items():
        nome = {"diaria": "Rotina diária do v1.2", "mecfund": "Rotina diária do v2 (MEC-FUND)"}[k]
        L.append(f"- {'✅' if s['ok'] else '⚠️'} **{nome}**: último log {s.get('ran', '—')}"
                 + ("" if s["ok"] else " — " + "; ".join(s.get("issues") or [s.get("msg", "")])))
    for k, s in p["led"].items():
        L.append(f"- {'✅' if s['ok'] and not s['issues'] else '⚠️'} **Ledger {k}**: "
                 + (f"cadeia ok, {s['n']} eventos" if s["ok"] else "") + ("; " + "; ".join(s["issues"]) if s["issues"] else ""))
    L += ["", "## 2. Pendências suas", ""]
    L += [f"- {x}" for x in p["pend"]] or ["- Nenhuma."]
    L += ["", "## 3. Books", "", "| Frente | Book | Cota | Drawdown | Posições | Caixa | Último pregão |",
          "|---|---|---|---|---|---|---|"]
    for fr, bk, nu, dd, npos, cash, last in p["rows"]:
        L.append(f"| {fr} | {bk} | {_dec(f'{nu:.4f}')} | {_dec(f'{dd:+.2f}')}% | {npos} | {cash} | {last or '—'} |")
    L += ["", "## 4. Placar e relatórios", ""]
    sc = REPO_ROOT / "reports" / "pontuacao_v12.md"
    if sc.exists():
        txt = sc.read_text(encoding="utf-8")
        for line in txt.splitlines():
            if line.startswith("- ") and ("placar oficial" in line or "tickets de trader" in line or "resolvidas" in line):
                L.append(line)
        L.append(f"- Pontuação completa: `reports/pontuacao_v12.md`")
    for label, pat in (("Último domingo do v1.2", "cycles/2*/report.md"),
                       ("Último ciclo do v2", "cycles_fund/2*/report.md"),
                       ("Pontuação do v2", "cycles_fund/pontuacao.md"),
                       ("Benchmarks", "reports/benchmarks_*.md")):
        f = _latest(pat)
        L.append(f"- {label}: " + (f"`{f.relative_to(REPO_ROOT).as_posix()}`" if f else "ainda não há"))
    return "\n".join(L) + "\n"


def alert(p: dict) -> None:
    if p["level"] == "VERDE":
        return
    first = (p["red"] + p["yellow"] + p["pend"] or [""])[0]
    msg = f"Painel {p['level']}: {first}"[:220]
    subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                    str(REPO_ROOT / "scripts" / "alerta.ps1"), "-Titulo", "RobotStreet", "-Mensagem",
                    _ascii(msg)], check=False, timeout=60)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--alerta", action="store_true", help="notificação do Windows se não estiver verde")
    ap.add_argument("--out", help="outro arquivo de saída")
    a = ap.parse_args(argv)
    p = build()
    out = Path(a.out) if a.out else OUT
    out.write_text(markdown(p), encoding="utf-8")
    if a.alerta:
        alert(p)
    print(json.dumps({"nivel": p["level"], "arquivo": str(out), "vermelho": p["red"], "amarelo": p["yellow"],
                      "pendencias": p["pend"]}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
