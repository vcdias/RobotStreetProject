"""Screens mensais por estilo (Seção 3 do plano aprovado): Pool W (Wharlie) e Pool C (Carren), por mercado.

Universo: o universo elegível do v1.2 mais recente até a data (liquidez, preço e histórico já filtrados), só ações
(e units na B3), sem financeiras (setor "Financeiro" da B3; "Finance" e "Real Estate" da Nasdaq, que inclui os
REITs). BDRs e ADRs ficam fora no Mês 1 (sem demonstrativo na CVM; ADR é 20-F). Uma linha por emissor: o ticker
mais líquido (PETR3/PETR4 → um; GOOG/GOOGL → um).

Elegível para pontuar: último trimestre com fim há no máximo 200 dias e valor de mercado calculado.

Pool W (Quality Growth): média dos percentis de ROIC (obrigatório e positivo), receita TTM a/a e estabilidade de
margem (−desvio-padrão da margem bruta TTM nos últimos 8 trimestres; sem margem bruta, a operacional).
ROIC = NOPAT / capital empregado (ativo − passivo circulante sem juros − caixa). Capital irrisório (< 5% do ativo)
com EBIT positivo (ABNB, BKNG, VEEV: capital de giro negativo) conta como o maior ROIC do mercado.
EUA: valor de mercado conferido contra o da Nasdaq no universo do mesmo dia (diverge > 1,5× → usa o da Nasdaq).
EUA: financeiras e REITs saem também pelo SIC da SEC (6000–6799, menos royalties e patentes) e pelas tags de REIT
(REIT de hotel tem SIC de hotel), porque o setor da Nasdaq erra.
Pool C (Deep Value): média de 3 componentes:
  valor = média dos percentis de FCF yield e earnings yield;
  rentabilidade = percentil do ROIC;
  alavancagem = percentil de −DL/EBITDA (caixa líquido conta como 0; EBITDA ≤ 0 com dívida, a pior).
  Filtros: lucro TTM > 0 ("rentabilidade comprovada") e anti value trap (receita TTM caindo nos 4 últimos
  trimestres seguidos → fora; sem os 5 TTMs para checar → fora; um trimestre com mais da metade da receita TTM,
  lucro de evento único → fora).
Métrica ausente ou com aviso que a invalida (FCF com `fcf_descolado_do_lucro`; dívida indisponível de CAT e F)
entra como a mediana (0,5), não some: antes, faltar um componente ruim subia o score (red team da Carren,
2026-12-04: 5 dos 6 primeiros do Pool C dos EUA tinham componente faltando). Cada score exige pelo menos 2 dos 3
componentes presentes (no C, o de valor é obrigatório).
Pool = quintil superior† do score (arredondado para cima), com teto de 35% por setor (decisão 12, 2026-12-04): o
ranking continua no mercado inteiro, mas o nome que estouraria o teto do seu setor é pulado e entra o próximo.
Recorte do pacote (decisão 13): os 50 maiores scores de cada pool, com o mesmo teto setorial. O pacote mensal mostra
esse recorte, e as base rates e o MEC-FUND usam o mesmo conjunto. Na B3 os pools têm menos de 50: vale o pool todo.
"""
from __future__ import annotations

import csv
import json
import math
import statistics
import sys
import time
from datetime import date, timedelta

from ..config import REPO_ROOT
from . import cvm, edgar, valuation

OUT_DIR = REPO_ROOT / "fundamental" / "pools"
UNIVERSE_DIR = REPO_ROOT / "universe"
HIST_UNIVERSE_DIR = REPO_ROOT / "fundamental" / "universe_hist"
POOL_FRACTION = 0.20          # † quintil superior
SECTOR_CAP = 0.35             # fração máxima de um setor em cada pool (decisão 12)
PACKET_SIZE = 50              # recorte do pacote, das base rates e do MEC-FUND (decisão 13)
MAX_STALE_DAYS = 200
EXCLUDED_SECTORS = {"BR": {"Financeiro"}, "US": {"Finance", "Real Estate"}}
# EUA: bancos, seguradoras (inclusive planos de saúde), REITs, holdings. Royalties e patentes (6792 TPL, 6794 DLB e
# IDCC, 6795 RGLD) são empresas operacionais com demonstrativo normal e ficam.
EXCLUDED_SIC = set(range(6000, 6800)) - {6792, 6794, 6795}
NEUTRAL = 0.5                      # percentil atribuído a componente ausente
CLASSES = {"BR": {"ACAO", "UNIT"}, "US": {"ACAO"}}


# ------------------------------------------------------------------------------------------------ universo
def universe_file(market: str, as_of: date, hist: bool = False):
    """Universo do v1.2 mais recente até a data; com `hist`, o universo histórico mensal (history.py)."""
    base = HIST_UNIVERSE_DIR if hist else UNIVERSE_DIR
    files = sorted(p for p in base.glob(f"{market}_*.csv") if p.stem.split("_")[1] <= as_of.isoformat())
    if not files:
        raise FileNotFoundError(f"sem universo {market} até {as_of}")
    return files[-1]


def eligible(market: str, as_of: date, hist: bool = False) -> list[dict]:
    """Uma linha por emissor (o ticker mais líquido), já sem financeiras e classes fora do escopo."""
    with open(universe_file(market, as_of, hist), encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["class"] in CLASSES[market]
                and r["sector"] not in EXCLUDED_SECTORS[market]]
    if market == "US":
        tm = edgar.ticker_map()
        key = {r["symbol"]: tm.get(r["symbol"].upper(), {}).get("cik", r["symbol"]) for r in rows}
        rows = [r for r in rows if not (isinstance(key[r["symbol"]], int) and _sic(key[r["symbol"]]) in EXCLUDED_SIC)]
    else:
        key = {r["symbol"]: r["symbol"][:4] for r in rows}
    best: dict = {}
    for r in rows:
        k = key[r["symbol"]]
        if k not in best or float(r["adtv20"] or 0) > float(best[k]["adtv20"] or 0):
            best[k] = r
    return sorted(best.values(), key=lambda r: r["symbol"])


def _sic(cik: int) -> int | None:
    try:
        return edgar.sic(cik)
    except Exception:   # sem SIC: fica no universo (a Nasdaq já filtrou o setor)
        return None


# ------------------------------------------------------------------------------------------------ features
def features(fs, symbol: str, as_of: date, ref_mcap: float | None = None) -> dict:
    if "reit" in fs.notes:                               # REIT fora pelo SIC não pego (hotel: SIC 7011)
        return {"symbol": symbol, "status": "fora_reit"}
    hist = fs.history(as_of, 8)
    if not hist:
        return {"symbol": symbol, "status": "sem_dados"}
    m = valuation.valuation(fs, symbol, as_of, hist[-1], ref_mcap=ref_mcap)
    flags = m.get("flags") or []
    out = {"symbol": symbol, "name": fs.name, "period_end": m["period_end"], "known_since": m["known_since"],
           "flags": flags}
    if (as_of - date.fromisoformat(m["period_end"])).days > MAX_STALE_DAYS:
        out["status"] = "dados_velhos"
        return out
    if not m.get("market_cap"):
        out["status"] = "sem_valor_de_mercado"
        return out

    gm = [h["gross_margin"] for h in hist if h.get("gross_margin") is not None]
    om = [h["operating_margin"] for h in hist if h.get("operating_margin") is not None]
    series = gm if len(gm) >= 4 else om
    stab = -statistics.pstdev(series) if len(series) >= 4 else None

    rev = [h["revenue_ttm"] for h in hist if h.get("revenue_ttm") is not None]
    rq, rt = m.get("revenue_q"), m.get("revenue_ttm")
    if rq is not None and rt and rt > 0 and rq > 0.5 * rt:
        # Um trimestre com mais da metade da receita do ano (NRIX: US$ 673 mi num trimestre, US$ 6–44 mi nos outros):
        # lucro de evento único, não de operação recorrente. Fora do Pool C.
        flags = flags + ["receita_concentrada"]
        out["flags"] = flags
    trap = None
    if len(rev) >= 5:
        last5 = rev[-5:]
        trap = all(b < a for a, b in zip(last5, last5[1:]))

    nde = m.get("net_debt_ebitda")
    if m.get("net_debt") is not None and m["net_debt"] <= 0:
        nde = 0.0                    # caixa líquido: sem alavancagem (antes −257× com EBITDA quase zero ganhava o topo)
    elif nde is None and m.get("net_debt") is not None and "ebitda_nao_positivo" in flags:
        nde = math.inf               # dívida com EBITDA ≤ 0: pior alavancagem possível
    roic = m.get("roic")
    if roic is None and "capital_empregado_irrisorio" in flags and (m.get("operating_margin") or 0) > 0:
        roic = math.inf              # lucra sem capital empregado (capital de giro negativo): o maior ROIC
    out.update({
        "status": "ok",
        "market_cap": m["market_cap"],
        "roic": roic,
        "revenue_ttm_yoy": m.get("revenue_ttm_yoy"),
        "margin_stability": stab,
        "margin_basis": "bruta" if series is gm else "operacional",
        "fcf_yield": None if "fcf_descolado_do_lucro" in flags else m.get("fcf_yield"),
        "earnings_yield": m.get("earnings_yield"),
        "net_debt_ebitda": nde,
        "net_income_ttm": m.get("net_income_ttm"),
        "parent_share": m.get("parent_share"),
        "value_trap": trap,
    })
    return out


# ------------------------------------------------------------------------------------------------ score
def pct_ranks(rows: list[dict], key: str, higher_better: bool = True) -> dict[str, float]:
    """Percentil (0–1, empates na média) entre as linhas com valor; ausentes ficam de fora."""
    vals = [(r["symbol"], r[key]) for r in rows if r.get(key) is not None]
    if not vals:
        return {}
    vals.sort(key=lambda x: x[1] if higher_better else -x[1])
    n, out, i = len(vals), {}, 0
    while i < n:
        j = i
        while j + 1 < n and vals[j + 1][1] == vals[i][1]:
            j += 1
        p = ((i + j) / 2 + 0.5) / n
        for k in range(i, j + 1):
            out[vals[k][0]] = p
        i = j + 1
    return out


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _neutral_mean(xs: list) -> float | None:
    """Média com ausentes valendo a mediana; exige pelo menos 2 dos componentes presentes."""
    if sum(x is not None for x in xs) < 2:
        return None
    return sum(NEUTRAL if x is None else x for x in xs) / len(xs)


def score(rows: list[dict]) -> list[dict]:
    ok = [r for r in rows if r.get("status") == "ok"]
    P = {k: pct_ranks(ok, k) for k in ("roic", "revenue_ttm_yoy", "margin_stability", "fcf_yield", "earnings_yield")}
    P["lev"] = pct_ranks(ok, "net_debt_ebitda", higher_better=False)
    # O filtro anti value trap precisa ser verificável: sem 5 TTMs (IPO recente), não passa (red team, 2026-12-04).
    c_ok = [r for r in ok if (r.get("net_income_ttm") or 0) > 0 and r.get("value_trap") is False
            and "receita_concentrada" not in (r.get("flags") or [])]
    for r in ok:
        s = r["symbol"]
        w = [P["roic"].get(s), P["revenue_ttm_yoy"].get(s), P["margin_stability"].get(s)]
        quality = r.get("roic") is not None and r["roic"] > 0      # Quality: ROIC presente e positivo
        r["score_w"] = _neutral_mean(w) if quality else None
        r["w_excluded"] = "" if quality else ("sem_roic" if r.get("roic") is None else "roic_negativo")
        r["score_c"] = None
        ni = r.get("net_income_ttm")
        r["c_excluded"] = ("sem_lucro_ttm" if ni is None else "prejuizo" if ni <= 0 else
                           "value_trap" if r.get("value_trap") is True else
                           "sem_historico" if r.get("value_trap") is None else
                           "receita_concentrada" if "receita_concentrada" in (r.get("flags") or []) else "")
    for r in c_ok:
        s = r["symbol"]
        fy, ey = P["fcf_yield"].get(s), P["earnings_yield"].get(s)
        val = None if fy is None and ey is None else _neutral_mean([fy, ey]) if fy is not None and ey is not None \
            else (NEUTRAL + (fy if fy is not None else ey)) / 2
        comp = [val, P["roic"].get(s), P["lev"].get(s)]
        r["score_c"] = _neutral_mean(comp) if val is not None else None
    for key, pool, packet in (("score_w", "pool_w", "pacote_w"), ("score_c", "pool_c", "pacote_c")):
        scored = sorted((r for r in ok if r.get(key) is not None), key=lambda r: (-r[key], r["symbol"]))
        members = capped(scored, math.ceil(len(scored) * POOL_FRACTION))
        top = {r["symbol"] for r in members}
        cut = {r["symbol"] for r in capped(members, min(PACKET_SIZE, len(members)))}   # subconjunto do pool
        for r in rows:
            r[pool] = r["symbol"] in top
            r[packet] = r["symbol"] in cut
    return rows


def capped(scored: list[dict], n: int, cap: float = SECTOR_CAP) -> list[dict]:
    """Os `n` primeiros do ranking, sem deixar um setor passar de `cap` do pool (no mínimo 1 nome por setor).
    Setor desconhecido não tem teto (a classificação falhou, não é um setor). Se o teto esgotar o ranking, o pool
    fica menor que `n` em vez de furar o teto."""
    lim = max(1, math.floor(cap * n))
    out, count = [], {}
    for r in scored:
        if len(out) == n:
            break
        sec = r.get("sector") or ""
        if sec and count.get(sec, 0) >= lim:
            continue
        out.append(r)
        count[sec] = count.get(sec, 0) + 1
    return out


# ------------------------------------------------------------------------------------------------ execução
def run(market: str, as_of: date, symbols: list[str] | None = None, progress: bool = False,
        hist: bool = False) -> list[dict]:
    """Screen na data. `hist`: universo histórico mensal (history.py), para as base rates; aí o valor de mercado de
    referência da Nasdaq não existe (o do universo histórico já é o calculado com a SEC)."""
    uni = eligible(market, as_of, hist)
    if symbols:
        uni = [u for u in uni if u["symbol"] in symbols]
    sector = {u["symbol"]: u["sector"] for u in uni}
    rows: list[dict] = []
    t0 = time.monotonic()
    if market == "BR":
        syms = [u["symbol"] for u in uni]
        try:
            loaded = cvm.load(syms, as_of)
        except KeyError as e:          # tickers sem CNPJ: carrega os outros e registra
            bad = set(str(e).split(": ", 1)[1].strip("'").split(", "))
            loaded = cvm.load([s for s in syms if s not in bad], as_of)
            rows += [{"symbol": s, "status": "sem_cnpj"} for s in sorted(bad)]
        for s, fs in loaded.items():
            rows.append(_safe(features, fs, s, as_of))
    else:
        for i, u in enumerate(uni, 1):
            s = u["symbol"]
            try:
                fs = edgar.load(s, max_age_h=24 * 7)
            except Exception as e:
                rows.append({"symbol": s, "status": f"sem_edgar: {type(e).__name__}"})
                continue
            ref = float(u["market_cap"]) if u.get("market_cap") and not hist else None
            rows.append(_safe(features, fs, s, as_of, ref))
            if progress and i % 100 == 0:
                print(f"  {i}/{len(uni)} ({time.monotonic() - t0:.0f} s)", file=sys.stderr, flush=True)
    for r in rows:
        r["sector"] = sector.get(r["symbol"], "")
    return score(rows)


def _safe(fn, fs, s, as_of, *extra):
    try:
        return fn(fs, s, as_of, *extra)
    except Exception as e:  # uma empresa com dado quebrado não derruba o screen
        return {"symbol": s, "status": f"erro: {type(e).__name__}: {e}"}


COLUMNS = ("symbol", "name", "sector", "status", "pool_w", "pool_c", "pacote_w", "pacote_c", "score_w", "score_c", "w_excluded", "c_excluded",
           "period_end", "known_since", "market_cap", "roic", "revenue_ttm_yoy", "margin_stability", "margin_basis",
           "fcf_yield", "earnings_yield", "net_debt_ebitda", "net_income_ttm", "parent_share", "value_trap", "flags")


def write(market: str, as_of: date, rows: list[dict], out_dir=None):
    out_dir = out_dir or OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{market}_{as_of.isoformat()}.csv"
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(COLUMNS)
        for r in sorted(rows, key=lambda r: (-(r.get("score_w") or -1), r["symbol"])):
            vals = []
            for c in COLUMNS:
                v = r.get(c)
                if c == "flags":
                    v = ";".join(v or [])
                elif isinstance(v, float):
                    v = "inf" if math.isinf(v) else f"{v:.6g}"
                vals.append("" if v is None else v)
            w.writerow(vals)
    return path


def summary(market: str, rows: list[dict]) -> dict:
    from collections import Counter
    st = Counter(r.get("status", "?").split(":")[0] for r in rows)
    return {"market": market, "emissores": len(rows), "status": dict(st),
            "com_score_w": sum(1 for r in rows if r.get("score_w") is not None),
            "com_score_c": sum(1 for r in rows if r.get("score_c") is not None),
            "fora_w": dict(Counter(r.get("w_excluded") for r in rows if r.get("w_excluded"))),
            "fora_c": dict(Counter(r.get("c_excluded") for r in rows if r.get("c_excluded"))),
            "pool_w": sorted(r["symbol"] for r in rows if r.get("pool_w")),
            "pool_c": sorted(r["symbol"] for r in rows if r.get("pool_c")),
            "nos_dois": sorted(r["symbol"] for r in rows if r.get("pool_w") and r.get("pool_c")),
            "pacote_w": sum(1 for r in rows if r.get("pacote_w")),
            "pacote_c": sum(1 for r in rows if r.get("pacote_c"))}


if __name__ == "__main__":   # uso: python -m desk.fundamental.screens BR 2026-12-04
    mk, d = sys.argv[1], date.fromisoformat(sys.argv[2])
    rs = run(mk, d, progress=True)
    print(write(mk, d, rs))
    print(json.dumps(summary(mk, rs), ensure_ascii=False, indent=1))
