"""Universo histórico mês a mês, para rodar os screens point-in-time no passado (base rates de 12 meses).

Mesmas regras do universo do v1.2 (Rulebook v1.2, Seção 4), aplicadas no último pregão de cada mês com o que era
conhecido naquele dia:
- B3: COTAHIST oficial do cache do v1.2 (somente leitura). Tem todos os ativos, inclusive os deslistados e os
  tickers antigos (ELET3 antes de virar AXIA3). Cobertura diária contínua desde 2020, então o primeiro mês com
  1 ano de histórico é 2021-01. Preço ≥ R$2, ADTV20 ≥ R$15 mi (lote + fracionário), negociado nos 20 pregões,
  1 ano de histórico, sem os códigos vetados (recuperação judicial etc.).
- EUA: só existem preços dos ativos listados hoje (barras do Yahoo do cache do v1.2, desde 2018). Deslistadas
  ficam de fora: é o viés de sobrevivência que o plano aprovado já trata com o haircut medido na B3 (Seção 5,
  "igual ao v1.2"). Preço ≥ US$5 (o fechamento do Yahoo vem ajustado por desdobramento: volta ao preço da época),
  ADTV20 ≥ US$15 mi, 20 pregões, 1 ano de histórico, e valor de mercado ≥ US$300 mi calculado com as ações
  publicadas na SEC até a data (não com a Nasdaq de hoje).

Saída: fundamental/universe_hist/{BR|US}_AAAA-MM-DD.csv, no formato do universo do v1.2 (só os elegíveis), mais
`aliases_BR.csv` (ticker histórico → CNPJ → ticker atual) e `summary_{mercado}.json` (contagens e motivos).
"""
from __future__ import annotations

import csv
import json
import re
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from datetime import date, timedelta

from ..config import CACHE_DB, LOCAL_DIR, REPO_ROOT
from ..universe import B3_VETO_CODBDI, RULES, _CRYPTO, _NON_COMMON, b3_class
from .facts import load_splits

OUT_DIR = REPO_ROOT / "fundamental" / "universe_hist"
FIELDS = ("symbol", "class", "name", "sector", "price", "adtv20", "market_cap", "first_seen")
KEEP_CLASSES = {"ACAO", "UNIT"}     # os screens só usam ações (e units na B3)


def _ro() -> sqlite3.Connection:
    from . import prices
    con = prices.connect() if prices.MODE == "hist" else sqlite3.connect(f"file:{CACHE_DB.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def sessions(con, market: str) -> list[str]:
    if market == "BR":
        rows = con.execute("SELECT DISTINCT date FROM bars WHERE source='b3' AND date >= '2009-12-01' ORDER BY date")
    else:
        rows = con.execute("SELECT date FROM bars WHERE source='yahoo' AND symbol='SPY' ORDER BY date")
    return [r[0] for r in rows]


def month_ends(sess: list[str], first: date, last: date) -> list[date]:
    """Último pregão de cada mês entre `first` e `last` (inclusive)."""
    by: dict[str, str] = {}
    for d in sess:
        if first.isoformat() <= d <= last.isoformat():
            by[d[:7]] = d
    return [date.fromisoformat(d) for d in sorted(by.values())]


def _window(sess: list[str], as_of: date, n: int) -> list[str]:
    i = max(k for k, d in enumerate(sess) if d <= as_of.isoformat())
    return sess[i - n + 1:i + 1]


# ------------------------------------------------------------------------------------------------ B3
def _br_sectors() -> dict[str, str]:
    p = REPO_ROOT / "universe" / "b3_setores.json"
    roots = json.loads(p.read_text(encoding="utf-8")).get("roots", {})
    return {k: (v.get("sector") or "") for k, v in roots.items()}


def build_br(as_of: date, con, sess: list[str], first_seen: dict[str, str], sectors: dict[str, str]) -> tuple[list[dict], Counter]:
    r = RULES["BR"]
    win = _window(sess, as_of, r["lookback"])
    day = win[-1]
    hist_cut = (as_of - timedelta(days=r["min_history_days"])).isoformat()
    inst = {row["symbol"]: row for row in con.execute(
        "SELECT symbol, codbdi, especi, name FROM b3_instruments WHERE date=? AND tpmerc='010'", (day,))}
    val: dict[str, dict[str, tuple]] = defaultdict(dict)
    for row in con.execute("SELECT symbol, date, close, value_traded FROM bars WHERE source='b3' AND date BETWEEN ? AND ?",
                           (win[0], win[-1])):
        val[row["symbol"]][row["date"]] = (row["close"], row["value_traded"] or 0.0)
    out, why = [], Counter()
    for sym, info in inst.items():
        cls = b3_class(info["codbdi"], info["especi"]) or "OUTRO"
        if cls not in KEEP_CLASSES:
            continue
        reasons = []
        if info["codbdi"] in B3_VETO_CODBDI:
            reasons.append("vetado")
        lot, frac = val.get(sym, {}), val.get(sym + "F", {})
        traded = sum(1 for d in win if d in lot)
        adtv = sum(lot.get(d, (0, 0))[1] + frac.get(d, (0, 0))[1] for d in win) / len(win)
        price = lot.get(day, (None, 0))[0]
        if price is None or price < r["min_price"]:
            reasons.append("preco")
        if adtv < r["min_adtv"]:
            reasons.append("adtv")
        if traded < len(win):
            reasons.append("pregoes")
        fs = first_seen.get(sym)
        if not fs or fs > hist_cut:
            reasons.append("historico")
        if reasons:
            why.update(reasons)
            continue
        out.append({"symbol": sym, "class": cls, "name": (info["name"] or "").strip(),
                    "sector": sectors.get(sym[:4], ""), "price": round(price, 4), "adtv20": round(adtv),
                    "market_cap": "", "first_seen": fs})
    return out, why


# ------------------------------------------------------------------------------------------------ EUA
def _us_snapshot() -> dict[str, dict]:
    snaps = sorted((LOCAL_DIR / "universe").glob("US_*_full.json"))
    return {a["symbol"]: a for a in json.loads(snaps[-1].read_text(encoding="utf-8"))} if snaps else {}


def us_candidates(snap: dict[str, dict]) -> list[str]:
    """Ações ordinárias com barras no cache do v1.2 (os listados hoje)."""
    syms = json.loads((LOCAL_DIR / "us_history_symbols.json").read_text())
    out = []
    for s in syms:
        a = snap.get(s)
        if not a or a.get("asset_class") != "ACAO":
            continue
        name = a.get("name", "")
        if _NON_COMMON.search(name) or (_CRYPTO.search(name) and re.search(r"\btrust\b|\betf\b|\bfund\b", name, re.I)):
            continue
        out.append(s)
    return out


def build_us_all(dates: list[date], con, sess: list[str], progress: bool = True) -> tuple[dict[date, list[dict]], dict[date, Counter]]:
    """Todos os meses de uma vez: cada ativo é lido uma vez (barras, desdobramentos, fatos da SEC)."""
    from . import edgar, valuation
    r = RULES["US"]
    snap = _us_snapshot()
    cands = us_candidates(snap)
    wins = {d: _window(sess, d, r["lookback"]) for d in dates}
    out: dict[date, list[dict]] = {d: [] for d in dates}
    why: dict[date, Counter] = {d: Counter() for d in dates}
    t0 = time.monotonic()
    for i, sym in enumerate(cands, 1):
        bars = {row["date"]: (row["close"], row["volume"] or 0) for row in con.execute(
            "SELECT date, close, volume FROM bars WHERE source='yahoo' AND symbol=? ORDER BY date", (sym,))}
        if not bars:
            continue
        first = min(bars)
        splits = load_splits(sym)
        fs = None
        for d in dates:
            win = wins[d]
            if first > win[0]:
                continue                    # ainda não listado (ou sem barras) na janela
            traded = sum(1 for x in win if x in bars and bars[x][1] > 0)
            adtv = sum(bars[x][0] * bars[x][1] for x in win if x in bars) / len(win)
            last = bars.get(win[-1])
            raw = None
            if last:
                f = 1.0
                for sd, ratio in splits:
                    if date.fromisoformat(win[-1]) < sd and ratio > 0:
                        f *= ratio
                raw = last[0] * f
            reasons = []
            if raw is None or raw < r["min_price"]:
                reasons.append("preco")
            if adtv < r["min_adtv"]:
                reasons.append("adtv")
            if traded < len(win):
                reasons.append("pregoes")
            if first > (d - timedelta(days=r["min_history_days"])).isoformat():
                reasons.append("historico")
            if reasons:
                why[d].update(reasons)
                continue
            if fs is None:
                try:
                    fs = edgar.load(sym, max_age_h=24 * 30)
                except Exception:
                    fs = False
            mc = valuation.market_cap(fs, sym, d).get("market_cap") if fs else None
            if mc is None:
                why[d]["sem_valor_de_mercado"] += 1
                continue
            if mc < r["min_mcap"]:
                why[d]["valor_de_mercado"] += 1
                continue
            a = snap[sym]
            out[d].append({"symbol": sym, "class": "ACAO", "name": a.get("name", ""), "sector": a.get("sector", ""),
                           "price": round(raw, 4), "adtv20": round(adtv), "market_cap": round(mc), "first_seen": first})
        if progress and i % 250 == 0:
            print(f"  US {i}/{len(cands)} ({time.monotonic() - t0:.0f} s)", file=sys.stderr, flush=True)
    return out, why


# ------------------------------------------------------------------------------------------------ aliases B3
_NAME_DROP = {"S", "SA", "S/A", "CIA", "CO", "DE", "DA", "DO", "E"}


def _tokens(name: str) -> list[str]:
    from .cvm import _norm
    return [t for t in re.split(r"[^a-z0-9]+", _norm(name).replace("s/a", " ").replace("s.a.", " ")) if t]


def name_matches(short: str, full: str) -> bool:
    """Nome abreviado do COTAHIST (12 caracteres, palavras cortadas) contra a denominação da CVM: cada palavra do
    abreviado começa uma palavra da denominação, na mesma ordem ("ALL AMER LAT" → "ALL AMERICA LATINA LOGISTICA")."""
    a = [t for t in _tokens(short) if t.upper() not in _NAME_DROP]
    b = _tokens(full)
    if not a:
        return False
    j = 0
    for t in a:
        while j < len(b) and not b[j].startswith(t):
            j += 1
        if j == len(b):
            return False
        j += 1
    return True


def name_match(symbols: list[str], con) -> dict[str, dict]:
    """Ticker → {cnpj, name} pelo nome do pregão, quando nem a B3 nem o FCA dão o CNPJ (o FCA de 2010 a 2017 não
    tem o código de negociação). Só vale casamento único entre quem entregou ITR/DFP nos anos em que o ticker
    negociou: nome que casa com duas companhias fica sem CNPJ."""
    from . import cvm
    names: dict[int, dict[str, set[str]]] = {}
    traded: dict[int, dict[str, set[str]]] = {}   # ano → raiz → nomes do pregão (ações e units)

    def others(y):
        if y not in traded:
            traded[y] = defaultdict(set)
            for sym, nm in con.execute("SELECT DISTINCT symbol, name FROM b3_instruments WHERE date >= ? AND date < ? "
                                       "AND tpmerc = '010' AND codbdi = '02'", (f"{y}-01-01", f"{y + 1}-01-01")):
                traded[y][sym[:4]].add(nm)
        return traded[y]

    def score(short, fulls):
        return max((len(_tokens(short)) for f in fulls if name_matches(short, f)), default=0)

    out = {}
    for s in symbols:
        rows = con.execute("SELECT name, MIN(date), MAX(date) FROM b3_instruments WHERE symbol = ? GROUP BY name",
                           (s,)).fetchall()
        years: dict[str, set[int]] = defaultdict(set)     # raiz do CNPJ → anos em que o nome casou
        cnpj: dict[str, str] = {}
        for short, d0, d1 in rows:
            for y in range(int(d0[:4]), int(d1[:4]) + 1):
                if y not in names:
                    names[y] = cvm.filer_names(y)
                for c, fulls in names[y].items():
                    k = score(short, fulls)
                    if not k:
                        continue
                    # Companhia que outro ticker do pregão descreve melhor (mais palavras) é dele: "TELEMAR" (TNLP)
                    # casa com Telemar Norte Leste, mas "TELEMAR N L" (TMAR) casa com mais palavras.
                    if any(score(n, fulls) > k for r, ns in others(y).items() if r != s[:4] for n in ns):
                        continue
                    years[c[:10]].add(y)
                    cnpj.setdefault(c[:10], c)
        # Duas companhias com o mesmo nome (Ambev antiga e Ambev S.A., AES Tietê e AES Tietê Energia): vale a que casa
        # em mais anos de negociação do ticker; empate (controladora e subsidiárias com o mesmo nome) fica sem CNPJ.
        rank = sorted(((len(v), k) for k, v in years.items()), reverse=True)
        if rank and (len(rank) == 1 or rank[0][0] > rank[1][0]):
            c = cnpj[rank[0][1]]
            fulls = sorted(f for n in names.values() for f in n.get(c, ()) if any(name_matches(x[0], f) for x in rows))
            out[s] = {"cnpj": c, "name": fulls[0] if fulls else ""}
    return out


def load_extra_tickers() -> int:
    """Põe em `cvm.EXTRA_TICKERS` os tickers antigos de aliases_BR.csv com CNPJ (inclusive os achados pelo nome),
    para o `cvm.resolve` dos screens históricos. Devolve quantos."""
    from . import cvm
    p = OUT_DIR / "aliases_BR.csv"
    if not p.exists():
        return 0
    with open(p, encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["cnpj"]]
    cvm.EXTRA_TICKERS.update({r["symbol"]: {"cnpj": r["cnpj"], "name": r["name"]} for r in rows})
    return len(rows)


def aliases_br(symbols: set[str], con=None) -> list[dict]:
    """Ticker histórico → CNPJ (API da B3 pela raiz; senão, o FCA do ano em que o ticker aparece) → ticker atual
    da mesma companhia. Status: ativo (raiz listada hoje), renomeado (CNPJ listado hoje com outra raiz) ou
    deslistado (CNPJ fora da B3 hoje)."""
    from . import cvm
    issuers = cvm.b3_issuers()
    by_cnpj_root = {v["cnpj"][:10]: root for root, v in issuers.items()}
    fca: dict[str, dict] = {}
    filers: set[str] = set()
    for y in range(2019, date.today().year + 1):
        try:
            fca.update({k: v for k, v in cvm.ticker_map(y).items() if k not in fca})
            filers |= set(cvm.filer_cnpjs(y))
        except Exception:
            pass
    pending = [s for s in sorted(symbols) if not (s[:4] in issuers or s in fca
                                                   or any(k[:4] == s[:4] for k in fca))]
    by_name = name_match(pending, con) if con is not None and pending else {}
    out = []
    for s in sorted(symbols):
        root = s[:4]
        # raiz reaproveitada por outra companhia (EMBR → Embrast; Embraer virou EMBJ): vale o FCA (ver cvm.resolve)
        reused = root in issuers and issuers[root]["cnpj"][:10] not in filers and s in fca
        if root in issuers and not reused:
            out.append({"symbol": s, "cnpj": issuers[root]["cnpj"], "name": issuers[root]["name"],
                        "current_root": root, "status": "ativo"})
            continue
        hit = fca.get(s) or next((v for k, v in fca.items() if k[:4] == root), None) or by_name.get(s)
        if not hit:
            out.append({"symbol": s, "cnpj": "", "name": "", "current_root": "", "status": "sem_cnpj"})
            continue
        cur = by_cnpj_root.get(hit["cnpj"][:10], "")
        out.append({"symbol": s, "cnpj": hit["cnpj"], "name": hit["name"], "current_root": cur,
                    "status": "renomeado" if cur else "deslistado"})
    return out


# Setor da CVM (cadastro) → setor da B3, só para companhias que a B3 não classifica mais (registro cancelado).
CVM_TO_B3 = {
    "Bancos": "Financeiro", "Intermediação Financeira": "Financeiro", "Arrendamento Mercantil": "Financeiro",
    "Seguradoras e Corretoras": "Financeiro", "Securitização de Recebíveis": "Financeiro",
    "Crédito Imobiliário": "Financeiro", "Bolsas de Valores/Mercadorias e Futuros": "Financeiro", "Factoring": "Financeiro",
    "Máquinas, Equipamentos, Veículos e Peças": "Bens Industriais", "Máqs., Equip., Veíc. e Peças": "Bens Industriais",
    "Serviços Transporte e Logística": "Bens Industriais", "Serviços Diversos": "Bens Industriais",
    "Outras Atividades Industriais": "Bens Industriais", "Comércio Exterior": "Bens Industriais",
    "Construção Civil, Mat. Constr. e Decoração": "Consumo Cíclico", "Const. Civil, Mat. Const. e Decoração": "Consumo Cíclico",
    "Têxtil e Vestuário": "Consumo Cíclico", "Comércio (Atacado e Varejo)": "Consumo Cíclico",
    "Hospedagem e Turismo": "Consumo Cíclico", "Gráficas e Editoras": "Consumo Cíclico",
    "Brinquedos e Lazer": "Consumo Cíclico", "Educação": "Consumo Cíclico",
    "Alimentos": "Consumo não Cíclico", "Agricultura (Açúcar, Álcool e Cana)": "Consumo não Cíclico",
    "Bebidas e Fumo": "Consumo não Cíclico", "Pesca": "Consumo não Cíclico",
    "Metalurgia e Siderurgia": "Materiais Básicos", "Petroquímicos e Borracha": "Materiais Básicos",
    "Extração Mineral": "Materiais Básicos", "Papel e Celulose": "Materiais Básicos", "Embalagens": "Materiais Básicos",
    "Reflorestamento": "Materiais Básicos",
    "Energia Elétrica": "Utilidade Pública", "Saneamento, Serv. Água e Gás": "Utilidade Pública",
    "Telecomunicações": "Comunicações", "Comunicação e Informática": "Tecnologia da Informação",
    "Petróleo e Gás": "Petróleo. Gás e Biocombustíveis",
    "Serviços Médicos": "Saúde", "Serviços médicos": "Saúde", "Farmacêutico e Higiene": "Saúde",
}
CAD_URL = "https://dados.cvm.gov.br/dados/CIA_ABERTA/CAD/DADOS/cad_cia_aberta.csv"
SECTORS_HIST = OUT_DIR / "b3_setores_hist.json"


def _cvm_cadastro() -> dict[str, dict]:
    """CNPJ → linha do cadastro de companhias abertas da CVM (inclui as canceladas). Cache de 30 dias."""
    import requests
    from ..config import HTTP_HEADERS
    from .cvm import RAW_DIR
    p = RAW_DIR / "cad_cia_aberta.csv"
    if not p.exists() or time.time() - p.stat().st_mtime > 30 * 86400:
        r = requests.get(CAD_URL, headers=HTTP_HEADERS, timeout=120)
        r.raise_for_status()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(r.content)
    rows = csv.DictReader(p.read_bytes().decode("latin-1").splitlines(), delimiter=";")
    out: dict[str, dict] = {}
    for r in rows:   # um CNPJ pode ter mais de um registro: o ativo prevalece
        if r["CNPJ_CIA"] not in out or r["SIT"] == "ATIVO":
            out[r["CNPJ_CIA"]] = r
    return out


def fill_sectors_br(aliases: list[dict], sectors: dict[str, str]) -> dict[str, dict]:
    """Setor de cada ticker histórico sem setor no mapa do v1.2: a classificação da B3 pelo código CVM (também
    responde para companhias deslistadas com registro ativo, ex. BR Malls) e, se a B3 não responde, o setor do
    cadastro da CVM traduzido (CVM_TO_B3). Cache em fundamental/universe_hist/b3_setores_hist.json."""
    from ..sectors_br import _call   # leitura apenas: mesma chamada HTTP do v1.2
    cache = json.loads(SECTORS_HIST.read_text(encoding="utf-8")) if SECTORS_HIST.exists() else {}
    cad = None
    out = {}
    for a in aliases:
        s = a["symbol"]
        if sectors.get(s[:4]) or sectors.get(a["current_root"]) or not a["cnpj"]:
            continue
        cn = a["cnpj"]
        if cn not in cache:
            cad = cad or _cvm_cadastro()
            c = cad.get(cn) or {}
            sector, src, full = "", "", ""
            if c.get("CD_CVM"):
                try:
                    d = _call("GetDetail", {"codeCVM": str(int(c["CD_CVM"])), "language": "pt-br"}) or {}
                    full = d.get("industryClassification") or ""
                except Exception:
                    full = ""
                time.sleep(0.2)
                if full:
                    sector, src = full.split("/")[0].strip(), "b3"
            if not sector:
                cv = re.sub(r"^Emp\. Adm\. Part\.\s*-\s*", "", (c.get("SETOR_ATIV") or "").strip())
                sector, src, full = CVM_TO_B3.get(cv, ""), "cvm", c.get("SETOR_ATIV") or ""
            cache[cn] = {"sector": sector, "source": src, "classification": full, "name": c.get("DENOM_SOCIAL", "")}
        out[s] = cache[cn]
    SECTORS_HIST.parent.mkdir(parents=True, exist_ok=True)
    SECTORS_HIST.write_text(json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    return out


# ------------------------------------------------------------------------------------------------ execução
def _write(market: str, d: date, rows: list[dict]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / f"{market}_{d.isoformat()}.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for r in sorted(rows, key=lambda r: -float(r["adtv20"] or 0)):
            w.writerow(r)


def run(market: str, first: date, last: date, progress: bool = True) -> dict:
    con = _ro()
    try:
        sess = sessions(con, market)
        dates = month_ends(sess, first, last)
        counts, reasons = {}, {}
        if market == "BR":
            fsn = {row["symbol"]: row["d"] for row in con.execute(
                "SELECT symbol, MIN(date) d FROM bars WHERE source='b3' GROUP BY symbol")}
            sectors = _br_sectors()
            by = {}
            for d in dates:
                by[d], why = build_br(d, con, sess, fsn, sectors)
                counts[d.isoformat()], reasons[d.isoformat()] = len(by[d]), dict(why)
            al = aliases_br({r["symbol"] for rows in by.values() for r in rows}, con)
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            with open(OUT_DIR / "aliases_BR.csv", "w", encoding="utf-8", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=("symbol", "cnpj", "name", "current_root", "status"))
                w.writeheader()
                w.writerows(al)
            cur = {a["symbol"]: a["current_root"] for a in al}
            hist = fill_sectors_br(al, sectors)
            for d in dates:
                for r in by[d]:   # ticker antigo (ELET3) herda o setor da raiz atual da mesma companhia (AXIA)
                    r["sector"] = (r["sector"] or sectors.get(cur.get(r["symbol"], ""), "")
                                   or hist.get(r["symbol"], {}).get("sector", ""))
                _write("BR", d, by[d])
            extra = {"aliases": dict(Counter(a["status"] for a in al)),
                     "setor_fonte": dict(Counter(v["source"] or "nenhuma" for v in hist.values())),
                     "sem_setor": sorted({r["symbol"] for rows in by.values() for r in rows if not r["sector"]})}
        else:
            by, why = build_us_all(dates, con, sess, progress)
            for d in dates:
                _write("US", d, by[d])
                counts[d.isoformat()], reasons[d.isoformat()] = len(by[d]), dict(why[d])
            extra = {"candidatos": len(us_candidates(_us_snapshot()))}
    finally:
        con.close()
    summary = {"market": market, "first": dates[0].isoformat(), "last": dates[-1].isoformat(), "months": len(dates),
               "elegiveis_por_mes": counts, "motivos_por_mes": reasons, **extra}
    (OUT_DIR / f"summary_{market}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return summary
