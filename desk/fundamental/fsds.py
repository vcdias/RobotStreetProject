"""SEC Financial Statement Data Sets (DERA) → linhas no formato do `companyfacts`, para completar o EDGAR.

Por que: o `companyfacts` da SEC perde filings inteiros sem erro nenhum. Os relatórios combinados de várias
registrantes (DUK, SO, NEE: holding e subsidiárias no mesmo 10-Q) e alguns 10-K (CLX, CAH) não aparecem, e a
empresa fica sem TTM (red team da Carren, 2026-12-04). Os Data Sets trimestrais da DERA têm esses filings, com a
data de entrega `filed`, e cobrem empresas deslistadas (base rates históricas).

Fonte: https://www.sec.gov/files/dera/data/financial-statement-data-sets/AAAAqN.zip (um ZIP por trimestre de
entrega, com sub.txt = filings e num.txt = valores). Só entram 10-K/10-Q (e emendas e transições), valores sem
dimensão (`segments` vazio) e da própria registrante (`coreg` vazio), nas tags que o `edgar.py` usa.

Diferença do `companyfacts`: o num.txt não traz a data de início de um período, só o fim (`ddate`) e o número de
trimestres (`qtrs`). O início é estimado pelo mês (fim do mês do `ddate` menos 3×qtrs meses) e encaixado no início
conhecido mais próximo da mesma empresa (até 10 dias), para os acumulados do mesmo exercício ficarem no mesmo grupo.

Uso: completa o `companyfacts` só com os filings (accession) que ele não tem. Banco em
%LOCALAPPDATA%/robotstreet/fundamental/fsds.sqlite (regenerável); ZIPs em raw/fsds.
"""
from __future__ import annotations

import calendar
import io
import re
import sqlite3
import sys
import time
import zipfile
from datetime import date, timedelta
from pathlib import Path

from ..config import LOCAL_DIR

RAW_DIR = LOCAL_DIR / "fundamental" / "raw" / "fsds"
DB_PATH = LOCAL_DIR / "fundamental" / "fsds.sqlite"
BASE_URL = "https://www.sec.gov/files/dera/data/financial-statement-data-sets/"
LIST_URL = "https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets"
FORMS = {"10-K", "10-Q", "10-K/A", "10-Q/A", "10-KT", "10-QT"}
UNITS = {"USD", "shares"}
SNAP_DAYS = 10

# Registrante nova que herdou o histórico de outra (reorganização em holding): CIK novo → CIK antecessor.
# XOM: a ExxonMobil Holdings (2115436) passou a registrante em 2026; o 10-Q do 2T26 ainda saiu pelo CIK antigo
# (34088) com a nova como co-registrante, e todo o histórico está no antigo. NWN (holding em 2018) e SWX (holding em
# 2017), idem. `find_predecessors` acha candidatos, mas a lista é revisada à mão: a PPL aparece com a Kentucky
# Utilities, que é subsidiária, não antecessora. Do antecessor só entram filings anteriores ao primeiro da nova
# registrante: a antiga costuma seguir entregando como subsidiária, com números que não são da holding.
PREDECESSORS: dict[int, tuple[int, ...]] = {2115436: (34088,), 1733998: (73020,), 1692115: (92416,)}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sub (adsh TEXT PRIMARY KEY, cik INTEGER, name TEXT, sic INTEGER, form TEXT, period TEXT,
    fy TEXT, fp TEXT, filed TEXT, fye TEXT, prevrpt INTEGER, nciks INTEGER, aciks TEXT, countryba TEXT,
    former TEXT, quarter TEXT);
CREATE INDEX IF NOT EXISTS sub_cik ON sub (cik);
CREATE TABLE IF NOT EXISTS num (cik INTEGER, adsh TEXT, tax TEXT, tag TEXT, ddate TEXT, qtrs INTEGER, uom TEXT,
    value REAL, PRIMARY KEY (adsh, tag, ddate, qtrs, uom)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS num_cik ON num (cik);
CREATE TABLE IF NOT EXISTS loaded (quarter TEXT PRIMARY KEY, at TEXT, subs INTEGER, nums INTEGER);
"""


# ------------------------------------------------------------------------------------------------ tags
def wanted_tag(tag: str) -> bool:
    """As tags que o edgar.py lê, mais as que ele só procura por padrão (indício de dívida, REIT)."""
    from . import edgar
    if tag in _named_tags():
        return True
    if tag.startswith("RealEstateInvestmentTrust"):
        return True
    return any(h in tag for h in edgar._DEBT_HINT) and not any(n in tag for n in edgar._DEBT_NOT)


_NAMED: set[str] | None = None


def _named_tags() -> set[str]:
    global _NAMED
    if _NAMED is None:
        from . import edgar
        s = {t for tags in edgar.TAGS.values() for t in tags} | set(edgar.DEBT_TAGS)
        s |= {t for grp in edgar.DA_PARTS + edgar.CAPEX_PARTS for t in grp}
        s |= {t for _, t in edgar.SHARE_TAGS}
        s |= {"WeightedAverageNumberOfDilutedSharesOutstanding", "RealEstateInvestmentPropertyNet"}
        _NAMED = s
    return _NAMED


# ------------------------------------------------------------------------------------------------ download
def available() -> list[str]:
    """Trimestres publicados pela DERA (ex.: '2026q3'), do mais antigo ao mais recente."""
    from .edgar import _get
    html = _get(LIST_URL).text
    return sorted(set(re.findall(r"financial-statement-data-sets/(\d{4}q[1-4])\.zip", html)))


def download(quarter: str) -> Path:
    from .edgar import _get
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    p = RAW_DIR / f"{quarter}.zip"
    if not p.exists():
        body = _get(BASE_URL + f"{quarter}.zip").content
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_bytes(body)
        tmp.replace(p)
    return p


def connect(readonly: bool = False) -> sqlite3.Connection:
    if readonly:
        return sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.executescript(_SCHEMA)
    return con


def _iso(yyyymmdd: str) -> str:
    return f"{yyyymmdd[:4]}-{yyyymmdd[4:6]}-{yyyymmdd[6:8]}"


def _lines(z: zipfile.ZipFile, member: str):
    with z.open(member) as fh:
        it = io.TextIOWrapper(fh, encoding="utf-8", errors="replace", newline="\n")
        header = next(it).rstrip("\r\n").split("\t")
        for line in it:
            yield header, line.rstrip("\r\n").split("\t")


def ingest(quarter: str, con: sqlite3.Connection | None = None) -> dict:
    """Lê um trimestre para o banco. Idempotente (INSERT OR IGNORE; o trimestre fica marcado em `loaded`)."""
    own = con is None
    con = con or connect()
    z = zipfile.ZipFile(download(quarter))
    subs: dict[str, int] = {}
    rows = []
    for h, v in _lines(z, "sub.txt"):
        r = dict(zip(h, v))
        if r.get("form") not in FORMS:
            continue
        cik = int(r["cik"])
        subs[r["adsh"]] = cik
        rows.append((r["adsh"], cik, r.get("name", ""), int(r["sic"]) if r.get("sic", "").isdigit() else None,
                     r["form"], r.get("period", ""), r.get("fy", ""), r.get("fp", ""), _iso(r["filed"]),
                     r.get("fye", ""), int(r.get("prevrpt") or 0), int(r.get("nciks") or 1), r.get("aciks", ""),
                     r.get("countryba", ""), r.get("former", ""), quarter))
    con.executemany("INSERT OR IGNORE INTO sub VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    keep: dict[str, bool] = {}
    batch, n = [], 0
    idx = None
    for h, v in _lines(z, "num.txt"):
        if idx is None:
            idx = {k: i for i, k in enumerate(h)}
            i_adsh, i_tag, i_ver, i_dd, i_q, i_uom, i_val = (idx[k] for k in ("adsh", "tag", "version", "ddate",
                                                                               "qtrs", "uom", "value"))
            i_seg, i_coreg = idx.get("segments"), idx.get("coreg")
        if len(v) <= i_val:
            continue
        cik = subs.get(v[i_adsh])
        if cik is None or v[i_uom] not in UNITS or not v[i_val]:
            continue
        if (i_seg is not None and v[i_seg]) or (i_coreg is not None and v[i_coreg]):
            continue
        tag = v[i_tag]
        ok = keep.get(tag)
        if ok is None:
            ok = keep[tag] = wanted_tag(tag)
        if not ok:
            continue
        tax = v[i_ver].split("/", 1)[0]
        if tax not in ("us-gaap", "dei"):
            continue   # tag própria da empresa (version = accession)
        batch.append((cik, v[i_adsh], tax, tag, _iso(v[i_dd]), int(v[i_q]), v[i_uom], float(v[i_val])))
        if len(batch) >= 200_000:
            con.executemany("INSERT OR IGNORE INTO num VALUES (?,?,?,?,?,?,?,?)", batch)
            n += len(batch)
            batch = []
    con.executemany("INSERT OR IGNORE INTO num VALUES (?,?,?,?,?,?,?,?)", batch)
    n += len(batch)
    con.execute("INSERT OR REPLACE INTO loaded VALUES (?, datetime('now'), ?, ?)", (quarter, len(rows), n))
    con.commit()
    if own:
        con.close()
    return {"quarter": quarter, "filings": len(rows), "values": n}


def sync(first: str = "2016q1", progress: bool = True, force: bool = False) -> list[dict]:
    """Baixa e lê todos os trimestres desde `first` que ainda não estão no banco. `force` relê os já lidos (depois
    de acrescentar uma tag ao edgar.py; o que já está no banco fica)."""
    con = connect()
    done = set() if force else {r[0] for r in con.execute("SELECT quarter FROM loaded")}
    out = []
    for q in available():
        if q < first or q in done:
            continue
        t = time.monotonic()
        res = ingest(q, con)
        res["s"] = round(time.monotonic() - t)
        out.append(res)
        if progress:
            print(f"  fsds {q}: {res['filings']} filings, {res['values']} valores ({res['s']} s)",
                  file=sys.stderr, flush=True)
    con.close()
    return out


# ------------------------------------------------------------------------------------------------ leitura
def _month_start(end: date, qtrs: int) -> date:
    """Início estimado de um período de `qtrs` trimestres que termina em `end`. Fim nos primeiros 14 dias do mês
    (ano de 52/53 semanas que avançou: 2026-01-03) conta como fim do mês anterior."""
    y, m = end.year, end.month
    if end.day < 15:
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    m -= 3 * qtrs - 1
    while m <= 0:
        y, m = y - 1, m + 12
    return date(y, m, 1)


def rows_for(cik: int, skip_accn: set[str] = frozenset(), known_starts: set[date] = frozenset()) -> dict:
    """Fatos de um CIK no formato do companyfacts ({"facts": {tax: {tag: {"units": {uom: [linhas]}}}}}), só dos
    filings fora de `skip_accn`. Os inícios estimados encaixam em `known_starts` (até 10 dias)."""
    out: dict = {"facts": {}}
    if not DB_PATH.exists():
        return out
    con = connect(readonly=True)
    try:
        subs = {r[0]: r for r in con.execute(
            "SELECT adsh, form, fy, fp, filed, name FROM sub WHERE cik = ?", (cik,)) if r[0] not in skip_accn}
        if not subs:
            return out
        nums = con.execute("SELECT adsh, tax, tag, ddate, qtrs, uom, value FROM num WHERE cik = ?", (cik,)).fetchall()
    finally:
        con.close()
    starts = sorted(known_starts)
    snapped: dict[date, date] = {}

    def start_of(end: date, q: int) -> date:
        est = _month_start(end, q)
        if est not in snapped:
            near = min(starts, key=lambda s: abs((s - est).days), default=None)
            snapped[est] = near if near is not None and abs((near - est).days) <= SNAP_DAYS else est
            if snapped[est] == est:
                starts.append(est)
                starts.sort()
        return snapped[est]

    last_name = max(subs.values(), key=lambda r: r[4])[5]
    out["entityName"] = last_name
    for adsh, tax, tag, ddate, q, uom, val in nums:
        s = subs.get(adsh)
        if s is None:
            continue
        end = date.fromisoformat(ddate)
        row = {"end": ddate, "val": val, "accn": adsh, "fy": s[2], "fp": s[3], "form": s[1], "filed": s[4],
               "src": "fsds"}
        if q > 0:
            row["start"] = start_of(end, q).isoformat()
        out["facts"].setdefault(tax, {}).setdefault(tag, {"units": {}})["units"].setdefault(uom, []).append(row)
    return out


def _starts(raw: dict) -> set[date]:
    out = set()
    for node in raw.get("facts", {}).get("us-gaap", {}).values():
        for rows in node.get("units", {}).values():
            for r in rows:
                if "start" in r:
                    out.add(date.fromisoformat(r["start"]))
    return out


def _accns(raw: dict) -> set[str]:
    return {r.get("accn") for tax in raw.get("facts", {}).values() for node in tax.values()
            for rows in node.get("units", {}).values() for r in rows}


def merge(base: dict, extra: dict) -> dict:
    """Acrescenta a `base` (companyfacts) as linhas de `extra`. Não substitui nada que já exista."""
    for tax, tags in extra.get("facts", {}).items():
        dst = base.setdefault("facts", {}).setdefault(tax, {})
        for tag, node in tags.items():
            units = dst.setdefault(tag, {"units": {}})["units"]
            for uom, rows in node["units"].items():
                units.setdefault(uom, []).extend(rows)
    if not base.get("entityName") and extra.get("entityName"):
        base["entityName"] = extra["entityName"]
    return base


def supplement(raw: dict, cik: int) -> dict:
    """companyfacts de `cik` + os filings que só os Data Sets têm. Com antecessor (PREDECESSORS), o histórico do
    CIK antigo entra também (companyfacts já baixado, se houver, e Data Sets), sem repetir accession."""
    have = _accns(raw)
    extra = rows_for(cik, have, _starts(raw))
    merge(raw, extra)
    if cik not in PREDECESSORS:
        return raw
    filed = [r["filed"] for tax in raw.get("facts", {}).values() for node in tax.values()
             for rows in node.get("units", {}).values() for r in rows if r.get("filed")]
    cutoff = min(filed) if filed else "9999-12-31"   # primeiro filing que já é da nova registrante

    def before(r):
        return r.get("filed", "9999") < cutoff
    for old in PREDECESSORS[cik]:
        try:
            from .edgar import company_facts
            old_raw = company_facts(old, 24 * 7)
        except Exception:
            old_raw = {"facts": {}}
        have = _accns(raw)
        old_cf = {"facts": {tax: {tag: {"units": {u: [r for r in rows if r.get("accn") not in have and before(r)]
                                                  for u, rows in node.get("units", {}).items()}}
                                  for tag, node in tags.items()}
                            for tax, tags in old_raw.get("facts", {}).items()}}
        merge(raw, old_cf)
        old_fs = rows_for(old, _accns(raw), _starts(raw))
        for tags in old_fs.get("facts", {}).values():
            for node in tags.values():
                for u in node["units"]:
                    node["units"][u] = [r for r in node["units"][u] if before(r)]
        merge(raw, old_fs)
    return raw


def coverage(cik: int) -> list[tuple]:
    """(form, period, filed, adsh) dos filings do CIK no banco, para auditoria."""
    con = connect(readonly=True)
    try:
        return con.execute("SELECT form, period, filed, adsh FROM sub WHERE cik = ? ORDER BY filed", (cik,)).fetchall()
    finally:
        con.close()


def find_predecessors(ciks: set[int]) -> list[tuple]:
    """Candidatos a antecessor: filing de outro CIK que lista um destes como co-registrante (aciks), quando o
    CIK em questão não tem nenhum 10-K próprio antes desse filing. Para revisão, não entra sozinho."""
    con = connect(readonly=True)
    out = []
    try:
        for adsh, filer, aciks, filed, name in con.execute(
                "SELECT adsh, cik, aciks, filed, name FROM sub WHERE aciks != '' AND form IN ('10-K', '10-Q')"):
            for a in aciks.split():
                if a.isdigit() and int(a) in ciks and int(a) != filer:
                    own = con.execute("SELECT 1 FROM sub WHERE cik = ? AND form = '10-K' AND filed < ? LIMIT 1",
                                      (int(a), filed)).fetchone()
                    if not own:
                        out.append((int(a), filer, name, filed, adsh))
    finally:
        con.close()
    return sorted(set(out))
