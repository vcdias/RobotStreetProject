"""SEC EDGAR → FactSet (EUA).

Fonte: `data.sec.gov/api/xbrl/companyfacts/CIK##########.json` (todos os fatos XBRL não dimensionais já
publicados, com a data de entrega `filed` de cada um) e `www.sec.gov/files/company_tickers.json` (ticker → CIK).
Regras da SEC: no máximo 10 requisições/s e User-Agent que identifique quem acessa. O User-Agent padrão é
genérico; para pôr um contato, defina ROBOTSTREET_SEC_UA (ex.: "RobotStreetDesk nome@dominio").

O JSON bruto fica em %LOCALAPPDATA%/robotstreet/fundamental/raw/edgar (regenerável).

O `companyfacts` perde filings inteiros sem erro (relatórios combinados de várias registrantes, como DUK e SO;
10-K de CLX e CAH). `load` completa com os Financial Statement Data Sets da SEC (ver fsds.py), só nos filings
que faltam, e emenda o histórico de registrante antecessora (XOM).
"""
from __future__ import annotations

import gzip
import json
import os
import time
from datetime import date

import requests

from ..config import HTTP_TIMEOUT, LOCAL_DIR
from . import fsds
from .facts import Fact, FactSet, load_splits

RAW_DIR = LOCAL_DIR / "fundamental" / "raw" / "edgar"
SEC_UA = os.environ.get("ROBOTSTREET_SEC_UA", "RobotStreetDesk research")
FORMS = {"10-K", "10-Q", "10-K/A", "10-Q/A", "10-KT", "10-QT"}

# Conceito canônico → tags us-gaap em ordem de prioridade (rank = posição na lista).
TAGS: dict[str, list[str]] = {
    "revenue": [
        "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet", "SalesRevenueGoodsNet",
        "SalesRevenueServicesNet",
        "RegulatedAndUnregulatedOperatingRevenue",   # utilities (DUK, NEE): receita total fora das tags genéricas
        "HealthCareOrganizationRevenue",             # hospitais e clínicas antes do ASC 606 (DVA, ACHC até 2017)
    ],
    "cogs": [
        "CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold", "CostOfServices",
        "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization",
    ],
    "gross_profit": ["GrossProfit"],
    "operating_income": ["OperatingIncomeLoss"],
    "pretax_income": [
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
    ],
    "income_tax": ["IncomeTaxExpenseBenefit"],
    # BKNG e VTRS só publicam o trimestre em NetIncomeLossAvailableToCommonStockholdersBasic.
    "net_income": ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"],
    "net_income_parent": ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic"],
    "net_income_total": ["ProfitLoss"],   # consolidado, com minoritários (PAGP consolida a PAA)
    "cfo": ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capex": [
        "PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
        "PaymentsForCapitalImprovements",
    ],
    "da": [
        "DepreciationDepletionAndAmortization", "DepreciationAmortizationAndAccretionNet",
        "DepreciationAndAmortization", "DepreciationAmortizationAndOther",
    ],
    "cash": ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "Cash"],
    "st_investments": ["ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"],
    "receivables": ["AccountsReceivableNetCurrent", "ReceivablesNetCurrent"],
    "equity": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "total_assets": ["Assets"],
    "current_liabilities": ["LiabilitiesCurrent"],
    "interest_expense": ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt"],
}
# D&A em duas linhas (MSFT, GOOGL, INTC, GILD): depreciação + amortização, somadas por documento.
DA_PARTS = (("Depreciation", "DepreciationNonproduction", "OtherDepreciationAndAmortization"),
            ("AmortizationOfIntangibleAssets", "AdjustmentForAmortization"))
# Capex de petróleo e gás (EOG, COP, FANG): propriedades de O&G + outros imobilizados, somados por documento.
CAPEX_PARTS = (("PaymentsToAcquireOilAndGasPropertyAndEquipment", "PaymentsToAcquireOilAndGasProperty",
                "PaymentsToExploreAndDevelopOilAndGasProperties", "PaymentsForOilAndGasProperties"),
               ("PaymentsToAcquireOtherPropertyPlantAndEquipment",))
# Dívida: componentes somados por data de balanço (ver _debt).
DEBT_TAGS = (
    "LongTermDebt", "LongTermDebtNoncurrent", "LongTermDebtCurrent", "DebtCurrent", "ShortTermBorrowings",
    "CommercialPaper", "LongTermDebtAndCapitalLeaseObligations", "LongTermDebtAndCapitalLeaseObligationsCurrent",
    "DebtLongtermAndShorttermCombinedAmount", "DebtAndCapitalLeaseObligations",
    "NotesPayableCurrent", "LongTermNotesPayable", "LongTermNotesAndLoans",   # ORCL
)
# Indício de dívida em qualquer tag: sem nenhum, nos últimos 2 anos, a dívida é presumida zero (LULU, sem dívida).
_DEBT_HINT = ("Debt", "Borrowing", "NotesPayable", "CommercialPaper", "LineOfCredit", "ConvertibleNotes", "SeniorNotes")
_DEBT_NOT = ("Securities", "Receivable", "Investment", "Proceeds", "Repayment", "Maturities", "FaceAmount",
             "InterestRate", "Covenant", "Capacity", "Issuance", "Extinguishment", "FairValue", "Assets")
SHARE_TAGS = (("dei", "EntityCommonStockSharesOutstanding"), ("us-gaap", "CommonStockSharesOutstanding"))

_last_req = 0.0


def _get(url: str) -> requests.Response:
    global _last_req
    wait = 0.15 - (time.monotonic() - _last_req)   # ~6 req/s, abaixo do teto de 10
    if wait > 0:
        time.sleep(wait)
    _last_req = time.monotonic()
    r = requests.get(url, headers={"User-Agent": SEC_UA, "Accept-Encoding": "gzip, deflate"}, timeout=HTTP_TIMEOUT)
    r.raise_for_status()
    return r


def _cached_json(name: str, url: str, max_age_h: float) -> dict:
    """JSON da SEC com cache em disco. Nomes terminados em .gz ficam comprimidos (companyfacts do universo
    inteiro passa de 4 GB em texto puro; comprimido, ~10× menos)."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    p = RAW_DIR / name
    gz = name.endswith(".gz")
    if p.exists() and (time.time() - p.stat().st_mtime) < max_age_h * 3600:
        raw = gzip.decompress(p.read_bytes()) if gz else p.read_bytes()
        return json.loads(raw)
    body = _get(url).content
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_bytes(gzip.compress(body, 6) if gz else body)
    tmp.replace(p)
    return json.loads(body)


def ticker_map(max_age_h: float = 24) -> dict[str, dict]:
    raw = _cached_json("company_tickers.json", "https://www.sec.gov/files/company_tickers.json", max_age_h)
    out = {}
    for row in raw.values():
        out[row["ticker"].upper().replace("-", ".")] = {"cik": int(row["cik_str"]), "name": row["title"]}
    return out


def company_facts(cik: int, max_age_h: float = 20) -> dict:
    return _cached_json(f"CIK{cik:010d}.json.gz", f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json", max_age_h)


def sic(cik: int, max_age_h: float = 24 * 30) -> int | None:
    """Código SIC do emissor (submissions da SEC). Serve para tirar financeiras e REITs (6000–6799) que a
    classificação setorial da Nasdaq deixa passar (BRK.B sem setor; PK, SHO e XHR em Consumer Discretionary)."""
    raw = _cached_json(f"sub_CIK{cik:010d}.json.gz", f"https://data.sec.gov/submissions/CIK{cik:010d}.json", max_age_h)
    try:
        return int(raw.get("sic") or 0) or None
    except ValueError:
        return None


def _is_reit(raw: dict) -> bool:
    """REIT de hotel tem SIC 7011 (PK, SHO, XHR), então o SIC não o pega. Marca: tags de distribuição de REIT, ou
    propriedade para investimento acima de metade do ativo no último balanço."""
    g = raw.get("facts", {}).get("us-gaap", {})
    if any(t.startswith("RealEstateInvestmentTrust") for t in g):
        return True

    def last(tag):
        rows = [r for r in _iter(raw, "us-gaap", tag, "USD") if "start" not in r]
        return max(rows, key=lambda r: (r["end"], r["filed"])) if rows else None
    prop, ta = last("RealEstateInvestmentPropertyNet"), last("Assets")
    return bool(prop and ta and ta["val"] and prop["end"] >= ta["end"] and prop["val"] > 0.5 * ta["val"])


def _d(s: str) -> date:
    return date.fromisoformat(s)


def _iter(raw: dict, taxonomy: str, tag: str, unit: str):
    node = raw.get("facts", {}).get(taxonomy, {}).get(tag)
    if not node:
        return
    for row in node.get("units", {}).get(unit, ()):
        if row.get("form") not in FORMS or "filed" not in row:
            continue
        yield row


def _debt(raw: dict, fs: FactSet) -> None:
    """debt_total por data de balanço e data de entrega. Componentes ausentes contam como 0, mas só quando
    pelo menos um componente existe naquele balanço. Prioridade por balanço:
    1) LongTermDebt (inclui parcela corrente) + ShortTermBorrowings + CommercialPaper;
    2) LongTermDebtNoncurrent + (DebtCurrent ou LongTermDebtCurrent + ShortTermBorrowings + CommercialPaper);
    3) LongTermDebtAndCapitalLeaseObligations (+ parcela corrente);
    4) DebtLongtermAndShorttermCombinedAmount."""
    by: dict[tuple[date, date], dict[str, float]] = {}
    for tag in DEBT_TAGS:
        for row in _iter(raw, "us-gaap", tag, "USD"):
            if "start" in row:
                continue
            by.setdefault((_d(row["end"]), _d(row["filed"])), {})[tag] = float(row["val"])
    for (end, filed), t in by.items():
        g = t.get
        stb = (g("ShortTermBorrowings") or 0.0) + (g("CommercialPaper") or 0.0)
        cand = []
        if "LongTermDebt" in t:
            cand.append((t["LongTermDebt"] + stb, "LTD+STB+CP"))
        if "LongTermDebtNoncurrent" in t:
            cur = g("DebtCurrent") if "DebtCurrent" in t else (g("LongTermDebtCurrent") or 0.0) + stb
            cand.append((t["LongTermDebtNoncurrent"] + cur, "LTDnc+current"))
        if "LongTermDebtAndCapitalLeaseObligations" in t:
            cand.append((t["LongTermDebtAndCapitalLeaseObligations"]
                         + (g("LongTermDebtAndCapitalLeaseObligationsCurrent") or 0.0) + stb, "LTD&CL"))
        if "DebtAndCapitalLeaseObligations" in t:
            cand.append((t["DebtAndCapitalLeaseObligations"] + stb, "Debt&CL"))
        if "DebtLongtermAndShorttermCombinedAmount" in t:
            cand.append((t["DebtLongtermAndShorttermCombinedAmount"], "Combined"))
        notes_lt = g("LongTermNotesAndLoans") if "LongTermNotesAndLoans" in t else g("LongTermNotesPayable")
        if notes_lt is not None:
            cand.append((notes_lt + (g("NotesPayableCurrent") or 0.0) + stb, "Notes"))
        if not cand and ("DebtCurrent" in t or "NotesPayableCurrent" in t or stb):
            cand.append(((g("DebtCurrent") or g("NotesPayableCurrent") or 0.0) + stb, "so_curto_prazo"))
        if cand:
            # A maior das composições: uma tag parcial (MAR publica LongTermDebt de US$ 23 mi, a dívida é ~US$ 16 bi)
            # não pode vencer a composição completa do mesmo balanço.
            v, how = max(cand)
            fs.add("debt_total", Fact(None, end, v, filed, 0, how))
        cur = (g("DebtCurrent") if "DebtCurrent" in t else
               (g("LongTermDebtCurrent") or g("LongTermDebtAndCapitalLeaseObligationsCurrent") or 0.0)
               + (g("NotesPayableCurrent") or 0.0) + stb)
        if cur:
            fs.add("debt_current", Fact(None, end, cur, filed, 0, "divida_curto_prazo"))
    _presume_zero_debt(raw, fs, by)


def _presume_zero_debt(raw: dict, fs: FactSet, by: dict) -> None:
    """Empresa sem dívida não publica tag de dívida. Se nenhum balanço dos últimos 2 anos tem qualquer tag com
    cara de dívida, cada balanço desse período recebe dívida 0 (`zero_presumida`); o desk confere os juros."""
    assets = [(_d(r["end"]), _d(r["filed"])) for r in _iter(raw, "us-gaap", "Assets", "USD") if "start" not in r]
    if not assets:
        return
    last = max(e for e, _ in assets)
    horizon = date.fromordinal(last.toordinal() - 730)
    hint = False
    for tag, node in raw.get("facts", {}).get("us-gaap", {}).items():
        if any(h in tag for h in _DEBT_HINT) and not any(n in tag for n in _DEBT_NOT):
            for rows in node.get("units", {}).values():
                if any(_d(r["end"]) >= horizon and r.get("val") for r in rows):
                    hint = True
                    break
        if hint:
            return
    for e, f in assets:
        if e >= horizon:
            fs.add("debt_total", Fact(None, e, 0.0, f, 9, "zero_presumida"))


def _composite(raw: dict, fs: FactSet, concept: str, groups: tuple, label: str) -> None:
    """Soma, por documento e período, a primeira tag presente de cada grupo. O primeiro grupo é obrigatório
    (sem depreciação não há D&A; sem capex de O&G não há capex composto). Prioridade abaixo das tags diretas."""
    parts: dict[tuple, dict[int, float]] = {}
    for i, tags in enumerate(groups):
        for tag in tags:
            for row in _iter(raw, "us-gaap", tag, "USD"):
                if "start" not in row:
                    continue
                k = (row["start"], row["end"], row["filed"], row.get("accn"))
                parts.setdefault(k, {}).setdefault(i, float(row["val"]))
    for (s, e, f, accn), p in parts.items():
        if 0 in p:
            fs.add(concept, Fact(_d(s), _d(e), sum(p.values()), _d(f), 10, f"{label} {accn}"))


def _da_composite(raw: dict, fs: FactSet) -> None:
    _composite(raw, fs, "da", DA_PARTS, "Depreciation+Amortization")


def load(symbol: str, max_age_h: float = 20) -> FactSet:
    tm = ticker_map()
    info = tm.get(symbol.upper())
    if not info:
        raise KeyError(f"{symbol}: sem CIK no company_tickers.json da SEC")
    raw = company_facts(info["cik"], max_age_h)
    # Filings que o companyfacts perdeu (relatórios combinados de utilities, 10-K de CLX e CAH) e o histórico de
    # registrante antecessora (XOM) vêm dos Financial Statement Data Sets, se o banco local existir.
    raw = fsds.supplement(raw, info["cik"])
    fs = FactSet("US", str(info["cik"]), raw.get("entityName", info["name"]), "USD")
    for concept, tags in TAGS.items():
        for rank, tag in enumerate(tags):
            for row in _iter(raw, "us-gaap", tag, "USD"):
                start = _d(row["start"]) if "start" in row else None
                if start and row["form"].startswith("10-Q") and (_d(row["end"]) - start).days >= 349:
                    continue   # 10-Q não traz o ano: é erro de marcação (FIX: o 1T25 com datas de 2025 inteiro)
                fs.add(concept, Fact(start, _d(row["end"]), float(row["val"]), _d(row["filed"]), rank,
                                     f"{tag} {row.get('form')} {row.get('accn')}"))
    _debt(raw, fs)
    _da_composite(raw, fs)
    _composite(raw, fs, "capex", CAPEX_PARTS, "O&G+outros")
    for rank, (tax, tag) in enumerate(SHARE_TAGS):
        for row in _iter(raw, tax, tag, "shares"):
            if "start" not in row:
                fs.add("shares", Fact(None, _d(row["end"]), float(row["val"]), _d(row["filed"]), rank, tag))
    # Sem contagem de capa (várias classes, ex.: NKE, F): média ponderada diluída do trimestre, no fim do trimestre.
    for row in _iter(raw, "us-gaap", "WeightedAverageNumberOfDilutedSharesOutstanding", "shares"):
        if "start" in row and 75 <= (_d(row["end"]) - _d(row["start"])).days + 1 <= 120:
            fs.add("shares", Fact(None, _d(row["end"]), float(row["val"]), _d(row["filed"]), 5, "DilutedWASO"))
    if _is_reit(raw):
        fs.notes.append("reit")
    fs.splits = load_splits(symbol)
    if not fs.facts.get("revenue"):
        fs.notes.append("sem receita em USD nas tags conhecidas")
    return fs


def annual_reported(fs: FactSet, concept: str, as_of: date) -> dict[date, float]:
    """Valores anuais publicados (10-K), para conferir a soma dos trimestres."""
    out = {}
    for (s, e), f in fs._pit(concept, as_of).items():
        if s is not None and 350 <= (e - s).days + 1 <= 380:
            out[e] = f.value
    return out
