"""Dossiê por empresa do pacote mensal (desenho da camada dos traders, Seção 1; decisão 24).

Tudo point-in-time na data de corte (`as_of`): nada publicado depois entra. O dossiê é a única fonte de números do
ticket; o desk congela o JSON (hash no ledger) e o markdown que o trader lê.

Conteúdo:
- 5 anos de TTM trimestral (as métricas do screen e do vocabulário dos kill criteria), com os avisos;
- múltiplos de hoje e de cada trimestre (no preço do dia em que o trimestre ficou público), com a mediana;
- base rate aplicável (Pool W, Pool C, universo) e a linha de admissão (base rate + 5 p.p.);
- quais métricas podem entrar num kill criterion (`predicate_allowed`);
- o último release de resultado: B3 pelo IPE da CVM (PDF); EUA pelo 8-K item 2.02, anexo 99.1 (decisão 24, escolha 6).
- os marcos padronizados do ticket (decisão 29): os 2 predicados do próximo balanço que o desk monta a partir do
  dossiê congelado (`standard_milestones`); o trader só dá o p de cada um.
"""
from __future__ import annotations

import csv
import hashlib
import html
import json
import math
import re
import statistics
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

from ..config import REPO_ROOT
from . import edgar, facts, valuation

QUARTERS = 20                  # 5 anos
EXCERPT_CHARS = 12_000         # trecho do release no dossiê; o texto inteiro fica ao lado
ADMISSION_MARGIN = 0.05        # plano, Seção 4
BASE_RATE_DIR = REPO_ROOT / "base_rates"
US_RELEASE_DIR = edgar.RAW_DIR.parent / "releases_us"
HIST_COLS = ("revenue_ttm", "revenue_ttm_yoy", "gross_margin", "operating_margin", "net_income_parent_ttm",
             "fcf_ttm", "net_debt_ebitda", "roic", "shares_yoy", "receivables_minus_revenue_yoy")
MULT_COLS = ("pe", "ev_ebitda", "earnings_yield", "fcf_yield")

# Marcos padronizados (decisão 29, item 6 do 02n): todo ticket leva 2 marcos do próximo balanço que o desk monta a
# partir do dossiê congelado: "a métrica TTM no próximo balanço passa da de hoje". O trader dá só o p; a métrica, o
# operador e o limite saem daqui, então ninguém escolhe um limite trivial. Ordem de preferência: receita TTM a/a e
# margem operacional TTM; se uma delas faltar no dossiê, entra a próxima disponível (margem bruta, depois FCF TTM).
# Sem nenhuma disponível, o ticket fica só com o marco variante (se houver).
STD_MILESTONES = (
    ("std_rev_yoy", "revenue_ttm_yoy", "Receita TTM a/a no próximo balanço > receita TTM a/a atual"),
    ("std_op_margin", "operating_margin", "Margem operacional TTM no próximo balanço > margem operacional TTM atual"),
    ("std_gross_margin", "gross_margin", "Margem bruta TTM no próximo balanço > margem bruta TTM atual"),
    ("std_fcf_ttm", "fcf_ttm", "FCF TTM no próximo balanço > FCF TTM atual"),
)
STD_MILESTONE_COUNT = 2


# ---------------------------------------------------------------------------------------------- base rate
_BASE_RATES: dict[str, list[dict]] = {}


def base_rates(market: str) -> dict[str, dict]:
    """{conjunto: {p12, p6, ic90}} da tabela gerada por baserates.run_all; nos EUA, a taxa com haircut.
    A tabela é lida uma vez por processo: na abertura do ciclo são ~120 dossiês (decisão 28), e o Drive falha às vezes."""
    if market not in _BASE_RATES:
        with open(BASE_RATE_DIR / f"fund_base_rates_{market}.csv", encoding="utf-8") as fh:
            _BASE_RATES[market] = list(csv.DictReader(fh))
    out: dict[str, dict] = {}
    for r in _BASE_RATES[market]:
        p = float(r["p_ajustada"] or r["p"])
        d = out.setdefault(r["conjunto"], {})
        d[r["taxa"]] = round(p, 4)
        if r["taxa"] == "p12":
            d["ic90"] = [float(r["ic90_lo"]), float(r["ic90_hi"])]
            d["admissao"] = round(p + ADMISSION_MARGIN, 4)
    return out


# ---------------------------------------------------------------------------------------------- releases
class _Text(HTMLParser):
    BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "table", "td"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append("\n" if tag != "td" else " | ")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(raw: bytes) -> str:
    p = _Text()
    p.feed(raw.decode("utf-8", errors="replace"))
    t = html.unescape("".join(p.out)).replace("\xa0", " ")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\s*\n\s*", "\n", t)
    return t.strip()


_EX99 = re.compile(r"ex[-_]?99[-_.]?0?1\b|ex991|exhibit99[-_.]?1|ex99\.htm", re.I)


def us_release(symbol: str, as_of: date) -> dict | None:
    """Último 8-K com item 2.02 (resultado) arquivado até `as_of`, texto do anexo 99.1."""
    tm = edgar.ticker_map()
    cik = tm.get(symbol.upper(), {}).get("cik")
    if not cik:
        return None
    sub = edgar._cached_json(f"sub_CIK{cik:010d}.json.gz", f"https://data.sec.gov/submissions/CIK{cik:010d}.json", 12)
    rec = sub.get("filings", {}).get("recent", {})
    best = None
    for i, form in enumerate(rec.get("form", [])):
        if form not in ("8-K", "8-K/A") or "2.02" not in (rec["items"][i] or ""):
            continue
        if rec["filingDate"][i] > as_of.isoformat():
            continue
        if best is None or rec["filingDate"][i] > rec["filingDate"][best]:
            best = i
    if best is None:
        return None
    acc = rec["accessionNumber"][best]
    base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}"
    US_RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    cache = US_RELEASE_DIR / f"{acc}.txt"
    meta = {"source": "SEC 8-K item 2.02", "filed": rec["filingDate"][best], "accession": acc, "url": base}
    if cache.exists():
        return {**meta, "text": cache.read_text(encoding="utf-8")}
    items = edgar._get(f"{base}/index.json").json()["directory"]["item"]
    names = [x["name"] for x in items if x["name"].lower().endswith((".htm", ".html", ".txt"))]
    pick = next((n for n in names if _EX99.search(n)), None)
    if pick is None:   # sem anexo identificável: o documento principal do 8-K
        pick = rec["primaryDocument"][best]
        meta["note"] = "anexo 99.1 não identificado; texto do documento principal"
    text = html_to_text(edgar._get(f"{base}/{pick}").content)
    cache.write_text(text, encoding="utf-8")
    return {**meta, "document": pick, "text": text}


def br_release(symbol: str, as_of: date) -> dict | None:
    from . import cvm, releases
    tm = cvm.resolve([symbol], as_of.year)
    cnpj = tm.get(symbol.upper(), {}).get("cnpj")
    if not cnpj:
        return None
    row = releases.latest(cnpj, as_of)
    if row is None:
        return None
    ex = releases.extract(releases.fetch(row))
    meta = {"source": f"CVM IPE ({row.get('Tipo') or row.get('Categoria')})", "filed": row["Data_Entrega"],
            "subject": row.get("Assunto", ""), "url": row["Link_Download"]}
    if not ex.get("ok"):
        meta["note"] = f"extração falhou: {ex.get('why') or 'pouco texto'}"
    return {**meta, "text": ex.get("text", "")}


# ---------------------------------------------------------------------------------------------- dossiê
def _median(xs):
    xs = [x for x in xs if isinstance(x, (int, float))]
    return statistics.median(xs) if xs else None


def _load_fs(market: str, symbol: str, as_of: date):
    if market == "US":
        return edgar.load(symbol)
    from . import cvm
    return cvm.load([symbol], as_of)[symbol]


def build(market: str, symbol: str, as_of: date, screen_row: dict | None = None, fs=None,
          with_release: bool = True) -> dict:
    fs = fs or _load_fs(market, symbol, as_of)
    # Histórico: os valores como são conhecidos hoje (com reapresentações). O "conhecido desde" de um trimestre
    # antigo é o do último arquivo que o reapresentou, então não serve para datar preço.
    rows = [{"period_end": str(m["period_end"]), **{k: m.get(k) for k in HIST_COLS}, "flags": list(m.get("flags") or [])}
            for m in fs.history(as_of, QUARTERS)]
    # Múltiplos ao longo do tempo: a cada 3 meses, o que se sabia naquela data e o preço daquela data.
    mult_hist = []
    for k in range(QUARTERS):
        y, mo = divmod(as_of.year * 12 + as_of.month - 1 - 3 * k, 12)
        d = date(y, mo + 1, min(as_of.day, 28))
        try:
            v = valuation.valuation(fs, symbol, d)
        except Exception:  # noqa: BLE001 — sem preço ou sem trimestre na data: fica de fora
            continue
        if v.get("period_end") is None:
            continue
        mult_hist.append({"date": d.isoformat(), "period_end": str(v.get("period_end")),
                          "price": v.get("price"), **{c: v.get(c) for c in MULT_COLS}})
    mult_hist.sort(key=lambda r: r["date"])
    now = valuation.valuation(fs, symbol, as_of)
    current = {k: now.get(k) for k in ("period_end", "known_since", "price", "price_date", "market_cap", "ev",
                                         *HIST_COLS, *MULT_COLS, "net_debt", "ebitda_ttm")}
    current = {k: (str(v) if isinstance(v, date) else v) for k, v in current.items()}
    medians = {k: _median(r[k] for r in mult_hist) for k in MULT_COLS}
    kill = {}
    for k in facts.KILL_METRICS:
        ok, why = facts.predicate_allowed(k, now)
        kill[k] = {"permitido": ok, "motivo": why, "valor": now.get(k),
                   "acao_se_disparar": facts.kill_action(k, list(now.get("flags") or []))}
    rel = None
    if with_release:
        try:
            rel = us_release(symbol, as_of) if market == "US" else br_release(symbol, as_of)
        except Exception as e:  # noqa: BLE001 — sem release o dossiê sai assim mesmo, com aviso
            rel = {"note": f"release indisponível: {type(e).__name__}: {str(e)[:120]}", "text": ""}
    return {
        "market": market, "symbol": symbol, "name": fs.name, "as_of": as_of.isoformat(),
        "screen": screen_row or {}, "base_rates": base_rates(market), "current": current,
        "flags": list(now.get("flags") or []), "history": rows, "multiples_history": mult_hist,
        "multiples_median_5y": medians,
        "kill_metrics": kill, "release": rel,
    }


def standard_milestones(current: dict) -> list[dict]:
    """Os marcos padronizados do ticket a partir das métricas atuais do dossiê (`d["current"]`), na ordem do ticket:
    [{key, kind: "standard", metric, op: ">", value, text, variant: False}], no máximo STD_MILESTONE_COUNT."""
    out = []
    for key, metric, text in STD_MILESTONES:
        v = current.get(metric)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            continue
        shown = _mi(v) + " mi" if metric == "fcf_ttm" else _pct(v)
        out.append({"key": key, "kind": "standard", "metric": metric, "op": ">", "value": float(v),
                    "text": f"{text} ({shown})", "variant": False})
        if len(out) == STD_MILESTONE_COUNT:
            break
    return out


# ---------------------------------------------------------------------------------------------- saída
def _pct(x, d=1):
    return "—" if not isinstance(x, (int, float)) else f"{x * 100:.{d}f}%"


def _x(x):
    return "—" if not isinstance(x, (int, float)) else f"{x:.1f}×"


def _mi(x):
    return "—" if not isinstance(x, (int, float)) else f"{x / 1e6:,.0f}".replace(",", ".")


def markdown(d: dict) -> str:
    cur = d["current"]
    ccy = "R$" if d["market"] == "BR" else "US$"
    sc = d["screen"]
    L = [f"# {d['symbol']}: {d['name']}", "",
         f"Dossiê com corte em {d['as_of']} (point-in-time). Último trimestre: {cur.get('period_end')}, público desde "
         f"{cur.get('known_since')}. Preço {ccy} {cur.get('price')} em {cur.get('price_date')}. Valores em milhões de {ccy}.", ""]
    if sc:
        f2 = lambda v: f"{float(v):.2f}" if v not in (None, "") else "—"   # noqa: E731
        L += [f"**Screen:** score W {f2(sc.get('score_w'))}, score C {f2(sc.get('score_c'))}; "
              f"Pool W {sc.get('pool_w')}, Pool C {sc.get('pool_c')}; pacote W {sc.get('pacote_w')}, pacote C "
              f"{sc.get('pacote_c')}; setor {sc.get('sector')}.", ""]
    L += ["## Base rate e linha de admissão", "", "| Conjunto | p12 (IC 90%) | p6 | Admissão (p_cons ≥) |", "|---|---|---|---|"]
    for k in ("W", "C", "universo"):
        b = d["base_rates"].get(k, {})
        ic = b.get("ic90") or [None, None]
        L.append(f"| {k} | {_pct(b.get('p12'))} ({_pct(ic[0])}–{_pct(ic[1])}) | {_pct(b.get('p6'))} | {_pct(b.get('admissao'))} |")
    L += ["", "Ticket de nome do pacote do autor usa a base rate do pool dele; fora do próprio pacote, a mais alta entre a do pool do autor e a do universo (decisão 26).", ""]
    L += ["## Hoje", "",
          f"Valor de mercado {_mi(cur.get('market_cap'))} · EV {_mi(cur.get('ev'))} · dívida líquida {_mi(cur.get('net_debt'))} · "
          f"EBITDA TTM {_mi(cur.get('ebitda_ttm'))}", "",
          f"| Múltiplo | Hoje | Mediana ({len(d['multiples_history'])} datas, até 5 anos) |", "|---|---|---|",
          f"| P/L | {_x(cur.get('pe'))} | {_x(d['multiples_median_5y'].get('pe'))} |",
          f"| EV/EBITDA | {_x(cur.get('ev_ebitda'))} | {_x(d['multiples_median_5y'].get('ev_ebitda'))} |",
          f"| Earnings yield | {_pct(cur.get('earnings_yield'))} | {_pct(d['multiples_median_5y'].get('earnings_yield'))} |",
          f"| FCF yield | {_pct(cur.get('fcf_yield'))} | {_pct(d['multiples_median_5y'].get('fcf_yield'))} |", ""]
    if d["flags"]:
        L += [f"**Avisos:** {', '.join(d['flags'])}", ""]
    L += ["## Histórico trimestral (TTM, valores como conhecidos hoje, com reapresentações)", "",
          "| Trimestre | Receita TTM | Rec a/a | M. bruta | M. oper. | Lucro contr. | FCF | DL/EBITDA | ROIC | Ações a/a | Receb.−rec a/a | Avisos |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in d["history"]:
        L.append(f"| {r['period_end']} | {_mi(r['revenue_ttm'])} | {_pct(r['revenue_ttm_yoy'])} | "
                 f"{_pct(r['gross_margin'])} | {_pct(r['operating_margin'])} | {_mi(r['net_income_parent_ttm'])} | "
                 f"{_mi(r['fcf_ttm'])} | {_x(r['net_debt_ebitda'])} | {_pct(r['roic'])} | {_pct(r['shares_yoy'])} | "
                 f"{_pct(r['receivables_minus_revenue_yoy'])} | {', '.join(r['flags']) or ''} |")
    L += ["", "## Múltiplos ao longo do tempo (point-in-time: o que se sabia e o preço de cada data)", "",
          "| Data | Último trimestre conhecido | Preço | P/L | EV/EBITDA | Earnings yield | FCF yield |", "|---|---|---|---|---|---|---|"]
    for r in d["multiples_history"]:
        L.append(f"| {r['date']} | {r['period_end']} | {r['price']} | {_x(r['pe'])} | {_x(r['ev_ebitda'])} | "
                 f"{_pct(r['earnings_yield'])} | {_pct(r['fcf_yield'])} |")
    L += ["", "## Kill criteria: métricas permitidas", "", "| Métrica | Hoje | Permitida | Se disparar |", "|---|---|---|---|"]
    for k, v in d["kill_metrics"].items():
        val = _x(v["valor"]) if k == "net_debt_ebitda" else (_mi(v["valor"]) if k == "fcf_ttm" else _pct(v["valor"]))
        L.append(f"| {k} | {val} | {'sim' if v['permitido'] else 'não: ' + v['motivo']} | {v['acao_se_disparar']} |")
    std = standard_milestones(cur)
    L += ["", "## Marcos padronizados do ticket (decisão 29)", "",
          "O desk monta estes marcos a partir deste dossiê; no rascunho você dá só o p de cada um em "
          "`standard_milestones` (chave = métrica). Pontuados contra 0,50 fixo.", ""]
    if std:
        L += ["| Ordem | Métrica | Predicado | Limite (hoje) |", "|---|---|---|---|"]
        L += [f"| {i} | {x['metric']} | {x['text']} | {x['value']:.6g} |" for i, x in enumerate(std, 1)]
    else:
        L.append("Nenhuma métrica disponível: o ticket fica só com o marco variante (opcional).")
    rel = d.get("release") or {}
    L += ["", "## Último release de resultado", ""]
    if rel.get("text"):
        L.append(f"Fonte: {rel.get('source')}, arquivado em {rel.get('filed')}. {rel.get('note', '')}".strip())
        txt = rel["text"]
        L += ["", "```text", txt[:EXCERPT_CHARS] + ("\n[...] (texto completo no arquivo _release.txt)" if len(txt) > EXCERPT_CHARS else ""), "```"]
    else:
        L.append(rel.get("note") or "Sem release de resultado até a data de corte.")
    return "\n".join(L) + "\n"


def write(d: dict, out_dir: Path) -> dict:
    """Grava {ATIVO}.json, {ATIVO}.md e {ATIVO}_release.txt; devolve o SHA-256 do JSON (o que vai para o ledger)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(d, ensure_ascii=False, sort_keys=True, default=str, indent=1).encode("utf-8")
    (out_dir / f"{d['symbol']}.json").write_bytes(raw)
    (out_dir / f"{d['symbol']}.md").write_text(markdown(d), encoding="utf-8")
    rel = (d.get("release") or {}).get("text")
    if rel:
        (out_dir / f"{d['symbol']}_release.txt").write_text(rel, encoding="utf-8")
    return {"symbol": d["symbol"], "sha256": hashlib.sha256(raw).hexdigest()}
