"""Base rates de 12 meses do Fundamental v2 (desenho aprovado em 2026-12-04, decisões 14 a 20 do plano).

Para cada mercado e conjunto (pacote do Pool W, pacote do Pool C, universo inteiro), a base rate é a fração de
entradas com desfecho `o = 1`: retorno total do ativo da abertura do pregão seguinte ao screen até o fechamento do
252º pregão, menos o retorno total do índice no mesmo intervalo, ≥ +5 p.p. (Seção 5.1). `p6`: 126 pregões.
Cada mês de entrada pesa igual; meses com menos de 10 desfechos ficam fora (decisão 17).

Retorno total:
- B3: COTAHIST sem ajuste. Desdobramentos e grupamentos pelos eventos do Yahoo do ticker atual da companhia, mais o
  detector de saltos do v1.2 (importado só para leitura) longe dos eventos do Yahoo. Proventos do Yahoo (dividendos
  + JCP brutos, decisão 16) levados à base de ações da época, reinvestidos no fechamento da data-ex.
- EUA: barras do Yahoo baixadas de uma vez (já ajustadas por desdobramento, como os dividendos), dividendos
  reinvestidos no fechamento da data-ex.
- Índice: BOVA11 (Ibovespa, que já reinveste proventos; o fundo não distribui) ou SPY com dividendos.
Saída da bolsa no horizonte (decisão 15): ticker renomeado (mesmo CNPJ) é emendado se o primeiro preço do novo
estiver a até 15% do último do antigo; senão, e em compra, fusão ou OPA, o ativo sai pelo último fechamento e o resto
do horizonte rende o índice.
"""
from __future__ import annotations

import csv
import json
import math
import random
import statistics
from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from ..config import REPO_ROOT

HORIZON = 252
HORIZON_6 = 126
THRESHOLD = 0.05
MIN_NAMES = 10
RENAME_GAP = 0.15
ENTRY_SLACK = 5            # pregões de tolerância para achar a primeira abertura do ativo depois da entrada
BENCH = {"BR": "BOVA11", "US": "SPY"}
BOOT_REPS, BOOT_BLOCK, BOOT_SEED = 2000, 12, 20261204
OUT_DIR = REPO_ROOT / "fundamental" / "base_rates"


@dataclass
class Series:
    symbol: str
    dates: list[str]
    o: list[float]
    c: list[float]
    splits: dict[str, float] = field(default_factory=dict)     # data → razão (novas/antigas), base dos preços
    divs: dict[str, float] = field(default_factory=dict)       # data-ex → provento por ação na base dos preços
    chained_to: str | None = None                              # ticker novo emendado (renomeado)
    jumps: list[str] = field(default_factory=list)             # saltos de preço sem evento: o retorno não é medível
    notes: list[str] = field(default_factory=list)


# ------------------------------------------------------------------------------------------------ séries
def _detect(dates, o, c):
    from ..base_rates import _detect_splits   # v1.2, só leitura
    return _detect_splits(dates, o, c)


def _bars(con, source: str, symbol: str):
    rows = con.execute("SELECT date, open, close FROM bars WHERE source = ? AND symbol = ? AND close > 0 ORDER BY date",
                       (source, symbol)).fetchall()
    return [r[0] for r in rows], [float(r[1] or r[2]) for r in rows], [float(r[2]) for r in rows]


def _events(con, symbol: str, kind: str) -> list[tuple[str, float]]:
    return [(d, float(v)) for d, v in con.execute(
        "SELECT date, value FROM events WHERE symbol = ? AND kind = ? ORDER BY date", (symbol, kind))]


CLASS_SUFFIXES = ("3", "4", "5", "6", "11")


def successors(symbol: str, current_root: str | None) -> list[str]:
    """Tickers onde a mesma companhia pode ter continuado: a raiz atual com a mesma classe primeiro (ELET3 → AXIA3),
    depois as outras classes (CPLE6 → CPLE3, conversão de PN em ON)."""
    root = current_root or symbol[:4]
    first = root + symbol[4:]
    return [first] + [root + x for x in CLASS_SUFFIXES if root + x != first]


JUMP = 3.0                  # salto diário (fechamento sobre fechamento, já com desdobramentos) acima disso: sem evento
MARKET_MOVE = 0.08          # dia em que o BOVA11 andou 8% ou mais: salto de preço é mercado, não desdobramento
_MOVES: dict[tuple, set[str]] = {}


def _market_moves(con) -> set[str]:
    """Pregões em que o BOVA11 subiu ou caiu ≥ 8% do fechamento anterior. Em 2026-10-26 a bolsa inteira caiu (BOVA11
    −16%, MGLU3 −58%) e o detector de saltos do v1.2 leu dezenas de "desdobramentos 2:1" nesse dia."""
    # id() de uma conexão fechada pode voltar numa nova: a chave inclui o tamanho e o fim da série do índice
    k = (id(con),) + tuple(con.execute("SELECT COUNT(*), MAX(date) FROM bars WHERE source = 'b3' AND symbol = ?",
                                       (BENCH["BR"],)).fetchone())
    if k not in _MOVES:
        rows = con.execute("SELECT date, close FROM bars WHERE source = 'b3' AND symbol = ? AND close > 0 ORDER BY date",
                           (BENCH["BR"],)).fetchall()
        _MOVES[k] = {d for (_, a), (d, b) in zip(rows, rows[1:]) if abs(b / a - 1) >= MARKET_MOVE}
    return _MOVES[k]


def b3_series(con, symbol: str, current=None) -> Series | None:
    """Série da B3 de `symbol`, emendada no ticker atual da mesma companhia. `current`: um ticker ou a lista de
    candidatos em ordem (`successors`); vale o primeiro que negocia depois do último pregão de `symbol` e abre a até
    15% do último fechamento dele."""
    d, o, c = _bars(con, "b3", symbol)
    if not d:
        return None
    s = Series(symbol, d, o, c)
    cands = [x for x in ([current] if isinstance(current, str) else (current or [])) if x and x != symbol]
    for cur in cands:
        d2, o2, c2 = _bars(con, "b3", cur)
        k = bisect_right(d2, d[-1])
        if k < len(d2) and (date.fromisoformat(d2[k]) - date.fromisoformat(d[-1])).days > 10:
            continue   # o outro ticker não continua a série: negocia, mas não logo depois
        if k < len(d2) and abs(o2[k] / c[-1] - 1) <= RENAME_GAP:
            s.dates += d2[k:]
            s.o += o2[k:]
            s.c += c2[k:]
            s.chained_to = cur
            break
        if k < len(d2):
            s.notes.append(f"renomeado_descontinuo {cur} ({o2[k] / c[-1]:.2f}×)")
    # Eventos do Yahoo: do ticker emendado; sem emenda, do ticker com a raiz nova e a mesma classe (os proventos de um
    # renomeado ficam no ticker novo); senão, do próprio. Nunca de outra classe não emendada (PETR3 não é PETR4).
    renamed = next((x for x in cands if x[:4] != symbol[:4] and x[4:] == symbol[4:]), None)
    ev = s.chained_to or renamed or symbol
    ysplits = _events(con, ev, "split") + ([] if ev == symbol else _events(con, symbol, "split"))
    near = {x for x, _ in ysplits}
    crash = _market_moves(con)
    det = [(x, r) for x, r in _detect(s.dates, s.o, s.c)
           if all(abs((date.fromisoformat(x) - date.fromisoformat(y)).days) > 5 for y in near) and x not in crash]
    for x, r in ysplits + det:
        if s.dates[0] < x <= s.dates[-1]:
            s.splits[x] = s.splits.get(x, 1.0) * r
    if det:
        s.notes.append("desdobramento_detectado")
    # Salto de mais de 3× num dia sem evento conhecido e sem o mercado andar (BRPR3 2023: grupamentos e redução de
    # capital fora da tabela de eventos, 6 → 235 num pregão): o retorno total não é medível com estes dados.
    for k in range(1, len(s.dates)):
        x = s.dates[k]
        r = s.c[k] * s.splits.get(x, 1.0) / s.c[k - 1] if s.c[k - 1] > 0 else 1.0
        if (r > JUMP or r < 1 / JUMP) and x not in crash:
            s.jumps.append(x)
    if s.jumps:
        s.notes.append(f"salto_sem_evento {s.jumps[0]}")
    # Proventos do Yahoo vêm na base de ações de hoje: multiplicar pelos desdobramentos do Yahoo depois da data-ex.
    ydivs = _events(con, ev, "dividend") or _events(con, symbol, "dividend")
    for x, v in ydivs:
        f = math.prod(r for y, r in ysplits if y > x and r > 0)
        if s.dates[0] < x <= s.dates[-1]:
            s.divs[x] = s.divs.get(x, 0.0) + v * f
    if not ydivs:
        s.notes.append("sem_proventos_yahoo")
    return s


def us_series(con, symbol: str) -> Series | None:
    d, o, c = _bars(con, "yahoo", symbol)
    if not d:
        return None
    s = Series(symbol, d, o, c)
    for x, v in _events(con, symbol, "dividend"):
        if d[0] < x <= d[-1]:
            s.divs[x] = s.divs.get(x, 0.0) + v
    return s


def add_divs(s: Series, extra: dict[str, float], note: str) -> None:
    """Proventos de outra fonte (CVM, decisão 20) para série sem proventos do Yahoo."""
    for x, v in extra.items():
        if s.dates[0] < x <= s.dates[-1]:
            s.divs[x] = s.divs.get(x, 0.0) + v
    s.notes.append(note)


# ------------------------------------------------------------------------------------------------ retorno
def growth(s: Series, start: str, end: str, at_open: bool = True) -> tuple[float, str] | None:
    """Riqueza final por real investido de `start` (abertura, ou fechamento se `at_open` falso) até o fechamento do
    último pregão do ativo ≤ `end`. Devolve (riqueza, data do último preço). Desdobramentos multiplicam as ações;
    proventos são reinvestidos no fechamento da data-ex."""
    i = bisect_left(s.dates, start)
    if i >= len(s.dates):
        return None
    j = bisect_right(s.dates, end) - 1
    if j < i:
        return None
    p0 = s.o[i] if at_open else s.c[i]
    if p0 <= 0:
        return None
    shares = 1.0
    # Comprado na abertura (ou no fechamento) do dia i: o desdobramento ou a data-ex do próprio dia i já está no
    # preço pago, então os eventos contam a partir do dia seguinte.
    for k in range(i + 1, j + 1):
        x = s.dates[k]
        if x in s.splits:
            shares *= s.splits[x]
        if x in s.divs and s.c[k] > 0:
            shares *= 1 + s.divs[x] / s.c[k]
    return shares * s.c[j] / p0, s.dates[j]


def outcome(s: Series, bench: Series, sessions: list[str], i0: int, horizon: int) -> dict | None:
    """Desfecho de uma entrada na abertura de sessions[i0], saída no fechamento de sessions[i0 + horizon − 1]."""
    if i0 + horizon - 1 >= len(sessions):
        return None
    entry_day, exit_day = sessions[i0], sessions[i0 + horizon - 1]
    k = bisect_left(s.dates, entry_day)
    if k >= len(s.dates) or s.dates[k] > sessions[min(i0 + ENTRY_SLACK, len(sessions) - 1)]:
        return {"status": "sem_preco_entrada"}
    start = s.dates[k]
    if any(start < x <= exit_day for x in s.jumps):
        return {"status": "salto_sem_evento", "entry_day": start, "exit_day": exit_day}
    g = growth(s, start, exit_day)
    b = growth(bench, start, exit_day)
    if not g or not b:
        return {"status": "sem_preco"}
    w, last = g
    exited = last < exit_day and bisect_right(sessions, last) < bisect_right(sessions, exit_day) - ENTRY_SLACK
    if exited:   # saiu da bolsa: o resto do horizonte rende o índice (decisão 15)
        rest = growth(bench, last, exit_day, at_open=False)
        w *= rest[0] if rest else 1.0
    r, rb = w - 1, b[0] - 1
    return {"status": "ok", "entry_day": start, "exit_day": exit_day, "last_price_day": last, "exited": exited,
            "ret": r, "bench": rb, "excess": r - rb, "o": int(r - rb >= THRESHOLD)}


# ------------------------------------------------------------------------------------------------ estatística
def monthly_rates(entries: list[dict], key: str = "o") -> dict[str, float]:
    by = defaultdict(list)
    for e in entries:
        if e.get(key) is not None:
            by[e["month"]].append(e[key])
    return {m: statistics.mean(v) for m, v in sorted(by.items()) if len(v) >= MIN_NAMES}


def block_bootstrap(rates: list[float], reps: int = BOOT_REPS, block: int = BOOT_BLOCK,
                    seed: int = BOOT_SEED) -> tuple[float, float]:
    """IC de 90% da média por bootstrap circular em blocos de `block` meses (semente fixa)."""
    if not rates:
        return (float("nan"), float("nan"))
    rng = random.Random(seed)
    n = len(rates)
    means = []
    for _ in range(reps):
        smp = []
        while len(smp) < n:
            st = rng.randrange(n)
            smp += [rates[(st + j) % n] for j in range(block)]
        means.append(statistics.mean(smp[:n]))
    means.sort()
    return means[int(0.05 * reps)], means[int(0.95 * reps) - 1]


def summarize(entries: list[dict]) -> dict:
    out = {}
    for key in ("o", "o6"):
        rates = monthly_rates(entries, key)
        vals = list(rates.values())
        lo, hi = block_bootstrap(vals)
        by_year = defaultdict(list)
        for m, v in rates.items():
            by_year[m[:4]].append(v)
        out[key] = {"p": statistics.mean(vals) if vals else None, "ic90": [lo, hi], "meses": len(vals),
                    "entradas": sum(1 for e in entries if e.get(key) is not None and e["month"] in rates),
                    "por_ano": {y: round(statistics.mean(v), 4) for y, v in sorted(by_year.items())}}
    return out


def haircut(p_all: float | None, p_surv: float | None) -> float:
    """p(todos) − p(só sobreviventes), aplicado aos EUA só quando reduz a taxa (decisão 19)."""
    if p_all is None or p_surv is None:
        return 0.0
    return min(p_all - p_surv, 0.0)


# ------------------------------------------------------------------------------------------------ execução
def load_pools(directory, market: str) -> dict[str, list[dict]]:
    out = {}
    for p in sorted(directory.glob(f"{market}_*.csv")):
        with open(p, encoding="utf-8") as fh:
            out[p.stem.split("_")[1]] = list(csv.DictReader(fh))
    return out


def _true(v) -> bool:
    return str(v).strip().lower() in ("1", "true")


def sets_of(rows: list[dict]) -> dict[str, list[str]]:
    """Pacote W, pacote C e universo inteiro (todo emissor do screen, com ou sem score: decisão 18)."""
    return {"W": [r["symbol"] for r in rows if _true(r.get("pacote_w"))],
            "C": [r["symbol"] for r in rows if _true(r.get("pacote_c"))],
            "universo": [r["symbol"] for r in rows]}


def compute(market: str, pools: dict[str, list[dict]], con, aliases: dict[str, str] | None = None,
            extra_divs=None) -> list[dict]:
    """Uma linha por mês × conjunto × ticker. `aliases`: ticker → raiz atual da companhia (B3, aliases_BR.csv). `extra_divs(symbol)` devolve
    proventos de outra fonte para quem não tem no Yahoo (decisão 20)."""
    sessions = [r[0] for r in con.execute("SELECT date FROM bars WHERE source = ? AND symbol = ? ORDER BY date",
                                          ("b3" if market == "BR" else "yahoo", BENCH[market]))]
    bench = b3_series(con, BENCH["BR"]) if market == "BR" else us_series(con, BENCH["US"])
    cache: dict[str, Series | None] = {}

    def series(sym):
        if sym not in cache:
            if market == "BR":
                s = b3_series(con, sym, successors(sym, (aliases or {}).get(sym)))
                if s and "sem_proventos_yahoo" in s.notes and extra_divs:
                    ex = extra_divs(sym)
                    if ex:
                        add_divs(s, ex, "proventos_cvm")
            else:
                s = us_series(con, sym)
            cache[sym] = s
        return cache[sym]

    entries = []
    for month, rows in sorted(pools.items()):
        i0 = bisect_right(sessions, month)
        for name, syms in sets_of(rows).items():
            for sym in syms:
                s = series(sym)
                e = {"month": month, "set": name, "symbol": sym}
                if s is None:
                    e["status"] = "sem_serie"
                    entries.append(e)
                    continue
                r12 = outcome(s, bench, sessions, i0, HORIZON)
                r6 = outcome(s, bench, sessions, i0, HORIZON_6)
                if r12 is None and r6 is None:
                    continue   # horizonte ainda aberto
                if r12:
                    e.update(r12)
                    e["o"] = r12.get("o")
                e["o6"] = (r6 or {}).get("o")
                e["notes"] = ";".join(s.notes)
                entries.append(e)
    return entries


ENTRY_FIELDS = ("month", "set", "symbol", "status", "entry_day", "exit_day", "last_price_day", "exited", "ret",
                "bench", "excess", "o", "o6", "notes")


def write(market: str, entries: list[dict], summary: dict, tag: str = "") -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    p = OUT_DIR / f"entradas_{market}{tag}.csv"
    with open(p, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=ENTRY_FIELDS, extrasaction="ignore")
        w.writeheader()
        for e in entries:
            w.writerow({k: (round(v, 6) if isinstance(v, float) else v) for k, v in e.items()})
    q = OUT_DIR / f"resumo_{market}{tag}.json"
    q.write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return {"entradas": str(p), "resumo": str(q)}


# ------------------------------------------------------------------------------------------------ tudo
SETS = ("W", "C", "universo")
TABLE_DIR = REPO_ROOT / "base_rates"


def run_all(pools_dir, con, aliases: dict[str, str]) -> dict:
    """B3 (todos), B3 só sobreviventes e EUA; haircut por conjunto aplicado aos EUA (decisão 19). Escreve a trilha
    de entradas em fundamental/base_rates/ e as tabelas em base_rates/fund_base_rates_{BR,US}.{csv,md}."""
    res: dict[str, dict] = {}
    ent: dict[str, list[dict]] = {}
    for name in ("BR", "BR-sobrev", "US"):
        mk = name[:2]
        ent[name] = entries = compute(mk, load_pools(pools_dir, name), con, aliases if mk == "BR" else None)
        res[name] = {s: summarize([e for e in entries if e["set"] == s]) for s in SETS}
        res[name]["_status"] = dict(_count(entries))
        write(name, entries, res[name])
    for s in SETS:
        for key in ("o", "o6"):
            # Mesmos meses dos dois lados: o pool só de sobreviventes é menor e perde mais meses no corte de 10 nomes;
            # comparar períodos diferentes mediria o mercado de cada período, não o viés.
            a = monthly_rates([e for e in ent["BR"] if e["set"] == s], key)
            b = monthly_rates([e for e in ent["BR-sobrev"] if e["set"] == s], key)
            common = sorted(set(a) & set(b))
            pa = statistics.mean(a[m] for m in common) if common else None
            pb = statistics.mean(b[m] for m in common) if common else None
            h = haircut(pa, pb)
            u = res["US"][s][key]
            u.update({"haircut": h, "haircut_meses": len(common), "p_br_todos": pa, "p_br_sobrev": pb,
                      "p_ajustada": None if u["p"] is None else u["p"] + h})
    (OUT_DIR / "resumo_US.json").write_text(json.dumps(res["US"], ensure_ascii=False, indent=1, default=str),
                                             encoding="utf-8")
    _tables(res)
    return res


def _count(entries):
    from collections import Counter
    c = Counter()
    for e in entries:
        c[e.get("status") or ("saiu" if e.get("exited") else "ok")] += 1
    return c


def _pp(x):
    return "" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{100 * x:.1f}"


def _tables(res: dict) -> None:
    TABLE_DIR.mkdir(parents=True, exist_ok=True)
    for mk in ("BR", "US"):
        r = res[mk]
        rows = []
        for s in SETS:
            for key, lab in (("o", "p12"), ("o6", "p6")):
                x = r[s][key]
                rows.append({"conjunto": s, "taxa": lab, "p": x["p"], "ic90_lo": x["ic90"][0], "ic90_hi": x["ic90"][1],
                             "meses": x["meses"], "entradas": x["entradas"], "haircut": x.get("haircut"),
                             "p_ajustada": x.get("p_ajustada"),
                             "por_ano": ";".join(f"{y}:{v}" for y, v in x["por_ano"].items())})
        with open(TABLE_DIR / f"fund_base_rates_{mk}.csv", "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows([{k: (round(v, 4) if isinstance(v, float) else v) for k, v in row.items()} for row in rows])
        lines = [f"# Base rates do Fundamental v2: {mk}", "",
                 "Gerado por `desk.fundamental.baserates.run_all` (decisões 14 a 20). Desfecho: retorno total ≥ índice "
                 "+5 p.p.; meses com o mesmo peso; IC de 90% por bootstrap circular em blocos de 12 meses.", "",
                 "| Conjunto | Taxa | p (%) | IC 90% (%) | Meses | Entradas |" + (" Haircut (p.p.) | p ajustada (%) |" if mk == "US" else ""),
                 "|---|---|---|---|---|---|" + ("---|---|" if mk == "US" else "")]
        for row in rows:
            lines.append(f"| {row['conjunto']} | {row['taxa']} | {_pp(row['p'])} | {_pp(row['ic90_lo'])}–{_pp(row['ic90_hi'])} "
                         f"| {row['meses']} | {row['entradas']} |"
                         + (f" {_pp(row['haircut'])} | {_pp(row['p_ajustada'])} |" if mk == "US" else ""))
        (TABLE_DIR / f"fund_base_rates_{mk}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
