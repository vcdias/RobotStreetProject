"""CVM Dados Abertos → FactSet (B3).

Fontes (https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/):
- DFP/DADOS/dfp_cia_aberta_AAAA.zip : demonstrações anuais (exercício AAAA);
- ITR/DADOS/itr_cia_aberta_AAAA.zip : trimestrais (1º a 3º trimestres de AAAA);
- FCA/DADOS/fca_cia_aberta_AAAA.zip : valores mobiliários (ticker ↔ CNPJ).

Cada ZIP traz um índice (`*_cia_aberta_AAAA.csv`) com DT_RECEB (data de entrega) por CNPJ, DT_REFER e VERSAO:
é a data point-in-time de todo fato daquele documento. Os arquivos da CVM guardam só a versão mais recente de cada
documento; uma reapresentação entra com a DT_RECEB dela, e antes disso o período simplesmente não existe
(conservador: nunca há lookahead, às vezes há lacuna).

Contas usadas (plano padronizado de empresas não financeiras; financeiras ficam fora no Mês 1):
DRE 3.01 receita · 3.02 custo · 3.03 resultado bruto · 3.05 EBIT · 3.07 LAIR · 3.08 IR/CS · 3.11 lucro consolidado
DFC 6.01 caixa operacional · 6.02.* aquisições de imobilizado/intangível (capex, por descrição)
DVA 7.04.01 depreciação, amortização e exaustão
BPA 1 ativo · 1.01.01 caixa · 1.01.02 aplicações · 1.01.03 contas a receber
BPP 2.01 passivo circulante · 2.01.04 e 2.02.01 empréstimos e financiamentos (sem arrendamentos) · 2.03 PL
Composição do capital: ações integralizadas − tesouraria.
Consolidado quando existe; senão, individual.
"""
from __future__ import annotations

import copy
import csv
import io
import json
import re
from bisect import bisect_right
import time
import unicodedata
import zipfile
from collections import defaultdict
from datetime import date

import requests

from ..config import LOCAL_DIR
from .facts import Fact, FactSet, load_splits

BASE = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC"
RAW_DIR = LOCAL_DIR / "fundamental" / "raw" / "cvm"
UA = {"User-Agent": "RobotStreetDesk research"}

STATEMENTS = ("DRE", "DFC_MI", "DFC_MD", "DVA", "BPA", "BPP")
FIXED = {
    "3.01": ("revenue", 0), "3.02": ("cogs", 0), "3.03": ("gross_profit", 0), "3.05": ("operating_income", 0),
    "3.07": ("pretax_income", 0), "3.08": ("income_tax", 0), "3.11": ("net_income", 0), "3.09": ("net_income", 1),
    "3.11.01": ("net_income_parent", 0),
    "6.01": ("cfo", 0), "7.04.01": ("da", 0),
    "1": ("total_assets", 0), "1.01.01": ("cash", 0), "1.01.02": ("st_investments", 0), "1.01.03": ("receivables", 0),
    "2.03": ("equity", 0), "2.01": ("current_liabilities", 0),
}
SHARE_COLS = ("QT_ACAO_ORDIN_CAP_INTEGR", "QT_ACAO_PREF_CAP_INTEGR", "QT_ACAO_TOTAL_CAP_INTEGR",
              "QT_ACAO_ORDIN_TESOURO", "QT_ACAO_PREF_TESOURO", "QT_ACAO_TOTAL_TESOURO")
SHARE_CONCEPTS = ("shares", "shares_on", "shares_pn")
DEBT_PARENTS = {"2.01.04": "debt_current", "2.02.01": "debt_noncurrent"}
INSTANT_PREFIX = ("1", "2")    # BPA/BPP


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()


_CAPEX_ASSET = re.compile(r"imobilizad|intangive|ativo fixo|bens do ativo")

_CAPEX_NOT = re.compile(r"venda|alienac|receb|baixa|ganho|perda|deprecia|amortiza|juros capitaliz")
_LEASE = re.compile(r"arrendament|lease|direito de uso")
# Proventos pagos no fluxo de financiamento (6.03): dividendos e JCP aos acionistas da companhia, não aos minoritários
# de controladas nem recebidos (base rates, decisão 20: proventos de quem saiu da bolsa e não tem no Yahoo).
_DIV_PAID = re.compile(r"dividend|juros sobre (o )?capital|jcp")
_DIV_NOT = re.compile(r"receb|nao controlador|minoritari|participacao de nao|controladas")


def download(kind: str, year: int, max_age_h: float | None = None) -> zipfile.ZipFile:
    """kind: DFP | ITR | FCA. Ano corrente: refaz o download depois de 24 h; anos passados, 30 dias."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{kind.lower()}_cia_aberta_{year}.zip"
    p = RAW_DIR / name
    if max_age_h is None:
        max_age_h = 24 if year >= date.today().year - (1 if kind == "DFP" else 0) else 24 * 30
    if not p.exists() or (time.time() - p.stat().st_mtime) > max_age_h * 3600:
        r = requests.get(f"{BASE}/{kind}/DADOS/{name}", headers=UA, timeout=600)
        if r.status_code == 404:
            raise FileNotFoundError(f"CVM: {name} não existe")
        r.raise_for_status()
        if not r.content.startswith(b"PK"):
            raise ValueError(f"CVM: {name} não é ZIP")
        tmp = p.with_suffix(".tmp")
        tmp.write_bytes(r.content)
        tmp.replace(p)
    return zipfile.ZipFile(p)


def _rows(z: zipfile.ZipFile, member: str, keep=None):
    """Linhas do CSV (latin-1, ';'). `keep`: conjunto de CNPJs; filtra antes de parsear (arquivos grandes)."""
    if member not in z.namelist():
        return
    with z.open(member) as fh:
        text = io.TextIOWrapper(fh, encoding="latin-1", newline="")
        header = next(csv.reader([text.readline()], delimiter=";"))
        for line in text:
            if keep is not None and line[:18] not in keep:
                continue
            yield dict(zip(header, next(csv.reader([line], delimiter=";"))))


def _fmt_cnpj(digits: str) -> str:
    d = digits.zfill(14)
    return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"


def b3_issuers(max_age_h: float = 24 * 7) -> dict[str, dict]:
    """raiz de 4 letras (PETR) → {cnpj, name}, pela API pública de empresas listadas da B3.

    Fonte primária do mapa ticker → CNPJ: no FCA da CVM o campo Codigo_Negociacao é preenchido pela própria
    companhia e vem sujo (ex.: CSN informa "4030", Marfrig informa "ADR"). Cache em JSON por 7 dias."""
    from ..sectors_br import _call   # leitura apenas: mesma chamada HTTP já usada pelo v1.2
    path = RAW_DIR.parent / "b3_issuers.json"
    if path.exists() and (time.time() - path.stat().st_mtime) < max_age_h * 3600:
        return json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, dict] = {}
    page = 1
    while True:
        res = _call("GetInitialCompanies", {"language": "pt-br", "pageNumber": page, "pageSize": 120})
        for c in res.get("results", []):
            root, cnpj = (c.get("issuingCompany") or "").strip().upper(), (c.get("cnpj") or "").strip()
            if not root or not cnpj or not cnpj.isdigit():
                continue
            if root in out and out[root]["status"] == "A" and c.get("status") != "A":
                continue
            out[root] = {"cnpj": _fmt_cnpj(cnpj), "name": c.get("companyName", ""), "status": c.get("status", "")}
        if page >= res.get("page", {}).get("totalPages", 0):
            break
        page += 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def ticker_map(year: int) -> dict[str, dict]:
    """ticker → {cnpj, name}. Primeiro o FCA (ticker exato), depois a raiz de 4 letras na B3 (prevalece)."""
    out: dict[str, dict] = {}
    for y in (year - 1, year):
        try:
            z = download("FCA", y)
        except FileNotFoundError:
            continue
        for r in _rows(z, f"fca_cia_aberta_valor_mobiliario_{y}.csv"):
            tk = (r.get("Codigo_Negociacao") or "").strip().upper()
            if not re.fullmatch(r"[A-Z0-9]{4}\d{1,2}", tk) or r.get("Data_Fim_Negociacao"):
                continue
            out[tk] = {"cnpj": r["CNPJ_Companhia"], "name": r["Nome_Empresarial"]}
    return out


def filer_cnpjs(year: int) -> dict[str, str]:
    """Raiz do CNPJ (8 dígitos) → CNPJ com que a companhia entrega ITR/DFP à CVM (a matriz, em geral)."""
    out: dict[str, str] = {}
    for kind, y in (("ITR", year), ("DFP", year - 1), ("ITR", year - 1)):
        try:
            z = download(kind, y)
        except FileNotFoundError:
            continue
        for r in _rows(z, f"{kind.lower()}_cia_aberta_{y}.csv"):
            out.setdefault(r["CNPJ_CIA"][:10], r["CNPJ_CIA"])
    return out


FCA_FIRST_YEAR = 2010
_FCA_YEARS: dict[int, dict] = {}


def _fca_lookup(symbol: str, year: int) -> dict | None:
    """Ticker → {cnpj, name} pelo FCA, do ano mais próximo de `year` para fora. O FCA é falho de ano a ano (ELET3
    some em 2021; MRFG3 só aparece em anos antigos), e ticker → companhia é identidade, não informação de mercado:
    olhar outros anos não é lookahead. Primeiro o ticker exato em qualquer ano; depois a mesma raiz de 4 letras."""
    years = sorted(range(FCA_FIRST_YEAR, date.today().year + 1), key=lambda y: (abs(y - year), -y))
    maps = []
    for y in years:
        if y not in _FCA_YEARS:
            try:
                _FCA_YEARS[y] = ticker_map(y)
            except Exception:
                _FCA_YEARS[y] = {}
        maps.append(_FCA_YEARS[y])
    for m in maps:
        if symbol in m:
            return m[symbol]
    for m in maps:
        hit = next((v for k, v in sorted(m.items()) if k[:4] == symbol[:4]), None)
        if hit:
            return hit
    return None


# Ticker antigo → {cnpj, name} achado pelo nome (history.name_match), para os anos em que o FCA não traz o código
# de negociação (2010 a 2017, campo vazio). Preenchido pelo modo histórico a partir de aliases_BR.csv.
EXTRA_TICKERS: dict[str, dict] = {}


def filer_names(year: int) -> dict[str, set[str]]:
    """CNPJ → nomes de quem entregou ITR ou DFP no ano. Os arquivos de ITR/DFP trazem o nome de hoje mesmo nos
    anos antigos (Tractebel aparece como ENGIE em 2012); o FCA do ano traz o nome da época."""
    out: dict[str, set[str]] = {}
    for kind in ("ITR", "DFP"):
        try:
            z = download(kind, year)
        except FileNotFoundError:
            continue
        for r in _rows(z, f"{kind.lower()}_cia_aberta_{year}.csv"):
            out.setdefault(r["CNPJ_CIA"], set()).add(r["DENOM_CIA"])
    try:
        z = download("FCA", year)
        for r in _rows(z, f"fca_cia_aberta_geral_{year}.csv"):
            if r["CNPJ_Companhia"] in out:
                out[r["CNPJ_Companhia"]].add(r["Nome_Empresarial"])
        # Só quem tinha ação na bolsa naquele ano (a holding Telemar Participações só tinha debêntures)
        listed = {r["CNPJ_Companhia"] for r in _rows(z, f"fca_cia_aberta_valor_mobiliario_{year}.csv")
                  if r["Mercado"] == "Bolsa" and r["Valor_Mobiliario"].startswith(("Aç", "Units"))}
        if listed:
            out = {c: v for c, v in out.items() if c in listed}
    except FileNotFoundError:
        pass
    return out


def resolve(symbols: list[str], year: int) -> dict[str, dict]:
    """ticker → {cnpj, name}. A API da B3 às vezes devolve o CNPJ de uma filial (Tupy: /0003-00), mas a CVM
    publica pela matriz (/0001-49): o CNPJ é trocado pelo da companhia que entrega ITR/DFP com a mesma raiz."""
    issuers = b3_issuers()
    filers = filer_cnpjs(year)
    res = {}
    for s in symbols:
        s = s.upper()
        hit = issuers.get(s[:4])
        if hit and hit["cnpj"][:10] not in filers:
            # Raiz reaproveitada (histórico): a B3 de hoje dá EMBR → Embrast e ENAT → Enauta Energia, que não
            # entregam ITR/DFP no período. O ticker no FCA (EMBR3 → Embraer) prevalece.
            alt = _fca_lookup(s, year)
            if alt and alt["cnpj"][:10] in filers:
                hit = None
        if hit:
            res[s] = dict(hit)
        else:
            alt = _fca_lookup(s, year) or EXTRA_TICKERS.get(s)
            if not alt:
                continue
            res[s] = dict(alt)
        res[s]["cnpj"] = filers.get(res[s]["cnpj"][:10], res[s]["cnpj"])
    return res


def _years(as_of: date) -> tuple[list[int], list[int]]:
    y = as_of.year
    # DFP do ano corrente: companhias com exercício fora de dezembro (SMTO3, março) entregam a DFP no ano `y`.
    return [y - 4, y - 3, y - 2, y - 1, y], [y - 3, y - 2, y - 1, y]   # DFP, ITR (cobre 8 trimestres + ano anterior)


def load_many(cnpjs: dict[str, str], as_of: date) -> dict[str, FactSet]:
    """cnpjs: CNPJ → nome. Devolve CNPJ → FactSet com DFP e ITR dos últimos ~4 anos."""
    keep = set(cnpjs)
    out = {c: FactSet("BR", c, n, "BRL") for c, n in cnpjs.items()}
    dfp_years, itr_years = _years(as_of)
    for kind, years in (("DFP", dfp_years), ("ITR", itr_years)):
        for y in years:
            try:
                z = download(kind, y)
            except FileNotFoundError:
                continue
            _load_zip(z, kind.lower(), y, keep, out)
    for y in dfp_years:
        if FRE_FIRST_YEAR <= y <= FRE_LAST_YEAR:
            _load_fre(y, keep, out)
    return out


# Antes de 2020 os ITR/DFP abertos não têm a composição do capital. A quantidade de ações sai do Formulário de
# Referência (FRE): a tabela de capital integralizado, uma linha por aprovação de mudança de capital, cada versão
# do FRE com a data em que a CVM a recebeu. Sem ações em tesouraria (o FRE as dá em outra tabela, anual).
FRE_FIRST_YEAR, FRE_LAST_YEAR = 2010, 2019


def _load_fre(year: int, keep: set[str], out: dict[str, FactSet]) -> None:
    try:
        z = download("FRE", year)
    except FileNotFoundError:
        return
    receb = {(r["CNPJ_CIA"], r["DT_REFER"], r["VERSAO"]): date.fromisoformat(r["DT_RECEB"])
             for r in _rows(z, f"fre_cia_aberta_{year}.csv", keep)}
    # Cada versão do FRE lista o histórico de aprovações; vale a mais recente, e a contagem é a vigente na data em
    # que a CVM recebeu a versão (é essa a data da observação: a última mudança de capital pode ter anos).
    cur: dict[tuple, dict] = {}
    for r in _rows(z, f"fre_cia_aberta_capital_social_{year}.csv", keep):
        if r["Tipo_Capital"] != "Capital Integralizado" or not r["Data_Autorizacao_Aprovacao"]:
            continue
        doc = (r["CNPJ_Companhia"], r["Data_Referencia"], r["Versao"])
        filed = receb.get(doc)
        if filed is None or r["Data_Autorizacao_Aprovacao"][:10] > filed.isoformat():
            continue
        if doc not in cur or r["Data_Autorizacao_Aprovacao"] > cur[doc]["Data_Autorizacao_Aprovacao"]:
            cur[doc] = r
    for doc, r in cur.items():
        filed = end = receb[doc]
        try:
            on, pn, tot = (float(r[k] or 0) for k in ("Quantidade_Acoes_Ordinarias", "Quantidade_Acoes_Preferenciais",
                                                      "Quantidade_Total_Acoes"))
        except ValueError:
            continue
        tot = tot or on + pn
        if tot <= 0:
            continue
        fs = out[r["CNPJ_Companhia"]]
        src = f"FRE {year} v{r['Versao']} capital"
        fs.add("shares", Fact(None, end, tot, filed, 1, src))
        fs.add("shares_on", Fact(None, end, on, filed, 1, src))
        fs.add("shares_pn", Fact(None, end, pn, filed, 1, src))


def _load_zip(z, kind: str, year: int, keep: set[str], out: dict[str, FactSet]) -> None:
    receb: dict[tuple, date] = {}
    for r in _rows(z, f"{kind}_cia_aberta_{year}.csv", keep):
        receb[(r["CNPJ_CIA"], r["DT_REFER"], r["VERSAO"])] = date.fromisoformat(r["DT_RECEB"])

    # Consolidado quando a companhia tem consolidado naquele documento; senão individual. Consolidado entregue
    # zerado (TIM, DFP 2025: DRE consolidada toda 0, números na individual) não conta como consolidado.
    has_con: set[tuple] = set()
    revenue: dict[tuple, bool] = {}
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for st in STATEMENTS:
        for scope in ("con", "ind"):
            for r in _rows(z, f"{kind}_cia_aberta_{st}_{scope}_{year}.csv", keep):
                doc = (r["CNPJ_CIA"], r["DT_REFER"], r["VERSAO"])
                if scope == "con":
                    has_con.add(doc)
                if st == "DRE" and r["CD_CONTA"] == "3.01":
                    revenue[(doc, scope)] = revenue.get((doc, scope), False) or float(r["VL_CONTA"] or 0) != 0
                groups[(doc, scope, st)].append(r)
    has_con -= {d for d in has_con if revenue.get((d, "con")) is False and revenue.get((d, "ind"))}

    for (doc, scope, st), rows in groups.items():
        filed = receb.get(doc)
        if filed is None:
            continue
        fs = out[doc[0]]
        src = f"{kind.upper()} {doc[1]} v{doc[2]} {scope}"
        if scope == "ind" and st.startswith("DFC"):
            _map_parent_dividends(fs, rows, filed, src)
        if scope == "ind" and doc in has_con:
            continue
        _map_statement(fs, st, rows, filed, src)

    for r in _rows(z, f"{kind}_cia_aberta_composicao_capital_{year}.csv", keep):
        doc = (r["CNPJ_CIA"], r["DT_REFER"], r["VERSAO"])
        if doc not in receb:
            continue
        try:
            q = {k: float(r[k] or 0) for k in SHARE_COLS}
        except ValueError:
            continue
        end = date.fromisoformat(r["DT_REFER"])
        # Em circulação = integralizadas − tesouraria, por classe (ON e PN têm preços diferentes no valor de mercado)
        for concept, integ, tes in (("shares", "QT_ACAO_TOTAL_CAP_INTEGR", "QT_ACAO_TOTAL_TESOURO"),
                                    ("shares_on", "QT_ACAO_ORDIN_CAP_INTEGR", "QT_ACAO_ORDIN_TESOURO"),
                                    ("shares_pn", "QT_ACAO_PREF_CAP_INTEGR", "QT_ACAO_PREF_TESOURO")):
            n = q[integ] - q[tes]
            if n > 0 or (concept == "shares_pn" and q["QT_ACAO_TOTAL_CAP_INTEGR"] > 0):
                out[doc[0]].add(concept, Fact(None, end, max(n, 0.0), receb[doc], 0, f"{kind.upper()} capital"))


def _scale(r: dict) -> float:
    return 1000.0 if r.get("ESCALA_MOEDA", "").upper() == "MIL" else 1.0


def _dividend_leaves(vals: dict, desc: dict) -> list[str]:
    hits = [c for c, d in desc.items() if c.startswith("6.03.") and _DIV_PAID.search(d) and not _DIV_NOT.search(d)]
    return [c for c in hits if not any(o != c and o.startswith(c + ".") for o in hits)]


def _map_parent_dividends(fs: FactSet, rows: list[dict], filed: date, src: str) -> None:
    """Proventos pagos pela controladora (DFC individual). O consolidado soma o que as controladas pagam aos
    minoritários delas, muitas vezes na mesma linha (Metalúrgica Gerdau, Copel): por ação, vale o da controladora."""
    by_period: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        if r.get("DT_INI_EXERC"):
            by_period[(r["DT_INI_EXERC"], r["DT_FIM_EXERC"])].append(r)
    for (ini, fim), rs in by_period.items():
        vals = {r["CD_CONTA"]: float(r["VL_CONTA"]) * _scale(r) for r in rs}
        desc = {r["CD_CONTA"]: _norm(r["DS_CONTA"]) for r in rs}
        leaves = _dividend_leaves(vals, desc)
        if leaves:
            fs.add("dividends_paid_parent", Fact(date.fromisoformat(ini), date.fromisoformat(fim),
                                                 -sum(vals[c] for c in leaves), filed, 0, f"6.03 desc {src}"))


def _map_statement(fs: FactSet, st: str, rows: list[dict], filed: date, src: str) -> None:
    by_period: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        by_period[(r.get("DT_INI_EXERC") or "", r["DT_FIM_EXERC"])].append(r)
    for (ini, fim), rs in by_period.items():
        end = date.fromisoformat(fim)
        start = date.fromisoformat(ini) if ini and st not in ("BPA", "BPP") else None
        vals = {r["CD_CONTA"]: float(r["VL_CONTA"]) * _scale(r) for r in rs}
        if st == "DRE" and vals.get("3.01") == 0:
            continue   # DRE comparativa zerada (ex.: Sabesp, ITR 2024 sobre 2023): o período todo é lacuna, não zero
        desc = {r["CD_CONTA"]: _norm(r["DS_CONTA"]) for r in rs}
        for code, v in vals.items():
            if code in FIXED:
                concept, rank = FIXED[code]
                if code == "3.11.01" and v == 0 and vals.get("3.11"):
                    continue   # controlador zerado com consolidado ≠ 0 (MOVI3, TAEE11, INTB3): lacuna, não zero
                if (concept in ("cfo", "da") and start is None) or (concept == "da" and st != "DVA"):
                    continue
                if concept == "cfo" and not st.startswith("DFC"):
                    continue
                fs.add(concept, Fact(start, end, v, filed, rank, f"{code} {src}"))
        if st.startswith("DFC") and start is not None:
            capex = _capex(vals, desc)
            if capex is not None:
                fs.add("capex", Fact(start, end, capex, filed, 0, f"6.02 desc {src}"))
            leaves = _dividend_leaves(vals, desc)
            if leaves:   # saída de caixa vem negativa: guarda o valor pago, positivo
                fs.add("dividends_paid", Fact(start, end, -sum(vals[c] for c in leaves), filed, 0, f"6.03 desc {src}"))
        if st == "BPP":
            for parent, concept in DEBT_PARENTS.items():
                if parent not in vals:
                    continue
                lease = sum(v for c, v in vals.items() if c.startswith(parent + ".") and c.count(".") == parent.count(".") + 1
                            and _LEASE.search(desc[c]))
                fs.add(concept, Fact(None, end, vals[parent] - lease, filed, 0, f"{parent}-arrend {src}"))


def _capex(vals: dict[str, float], desc: dict[str, str]) -> float | None:
    # Linha de imobilizado/intangível no fluxo de investimento que não seja venda/baixa/recebimento.
    # O verbo é opcional: várias companhias (ex.: WEG) chamam a linha só de "Imobilizado".
    hits = [c for c, d in desc.items() if c.startswith("6.02.") and _CAPEX_ASSET.search(d) and not _CAPEX_NOT.search(d)]
    if not hits:
        return None
    leaves = [c for c in hits if not any(o != c and o.startswith(c + ".") for o in hits)]
    return sum(vals[c] for c in leaves)


def load(symbols: list[str], as_of: date) -> dict[str, FactSet]:
    """ticker → FactSet (tickers da mesma empresa compartilham o FactSet)."""
    tm = resolve(symbols, as_of.year)
    missing = [s for s in symbols if s.upper() not in tm]
    if missing:
        raise KeyError(f"sem CNPJ (B3 nem FCA): {', '.join(missing)}")
    cnpjs = {tm[s.upper()]["cnpj"]: tm[s.upper()]["name"] for s in symbols}
    by_cnpj = load_many(cnpjs, as_of)
    roots = {tm[s.upper()]["cnpj"]: s.upper()[:4] for s in symbols}
    first = {}
    for s in symbols:
        first.setdefault(tm[s.upper()]["cnpj"], s.upper())
    # Escala absoluta (unidades × milhares) de cada documento pela série inteira, ancorada no documento mais recente:
    # a unidade em que a companhia publicou é formato, não informação de mercado, e a contagem usada em `as_of`
    # continua sendo a do documento publicado até lá. Ancorar um documento de 2021 na contagem de hoje da B3 falha
    # com qualquer emissão ou recompra no meio. Ticker antigo (ELET3) ancora pela raiz atual da mesma companhia
    # (AXIA); companhia fora da B3 hoje, pelo preço sobre patrimônio no último documento (anchor_by_book).
    today_root = {v["cnpj"][:10]: r for r, v in b3_issuers().items()}
    for c, fs in by_cnpj.items():
        _harmonize_shares(fs)
        tr = today_root.get(c[:10])
        if tr:
            anchor_shares(fs, tr, None, load_splits(tr + first[c][4:]) if tr != roots[c] else load_splits(first[c]),
                          symbol=first[c], live=(date.today() - as_of).days <= LIVE_DAYS)
        else:
            anchor_by_book(fs, first[c])
    out = {}
    for s in symbols:
        fs = by_cnpj[tm[s.upper()]["cnpj"]]
        if len(symbols) > 1 and sum(1 for o in symbols if tm[o.upper()]["cnpj"] == fs.entity) > 1:
            fs = copy.copy(fs)   # mesma empresa, tickers diferentes: splits por ticker
        fs.splits = load_splits(s)
        out[s] = fs
    return out


def _harmonize_shares(fs: FactSet, as_of: date | None = None) -> None:
    """A composição do capital vem ora em unidades, ora em milhares (SUZB 2025-06, AXIA e CYRE em milhares).
    Leva cada documento à escala do mais recente quando o total difere por um fator perto de 1000 (o mesmo fator vale
    para ON e PN do mesmo documento). A escala absoluta vem depois, da âncora na B3 (`anchor_shares`)."""
    # FRE (antes de 2020) vem sempre em unidades: fica fora da harmonização e das âncoras de escala
    obs = [f for f in fs.facts.get("shares", []) if (as_of is None or f.filed <= as_of) and not f.src.startswith("FRE")]
    if not obs:
        return
    ref = max(obs, key=lambda f: (f.end, f.filed)).value
    k_by_doc: dict[tuple, float] = {}
    for f in obs:
        r = f.value / ref if ref else 1.0
        k_by_doc[(f.end, f.filed)] = 1000.0 if r and 300 <= 1 / r <= 3000 else (0.001 if 300 <= r <= 3000 else 1.0)
    for c in SHARE_CONCEPTS:
        fs.facts[c] = [f if f.src.startswith("FRE") else Fact(f.start, f.end, f.value * k_by_doc.get((f.end, f.filed), 1.0), f.filed, f.rank,
                            f.src + (" (escala ajustada)" if k_by_doc.get((f.end, f.filed), 1.0) != 1.0 else ""))
                       for f in fs.facts.get(c, [])]


def b3_share_counts(root: str, max_age_h: float = 24 * 7) -> dict | None:
    """Ações ON e PN emitidas hoje, pela API de empresas listadas da B3 (não é point-in-time: só serve de âncora
    de escala para a série da CVM). Cache por raiz por 7 dias."""
    from ..sectors_br import _call
    path = RAW_DIR.parent / "b3_shares" / f"{root}.json"
    if path.exists() and (time.time() - path.stat().st_mtime) < max_age_h * 3600:
        return json.loads(path.read_text(encoding="utf-8")) or None
    try:
        res = _call("GetListedSupplementCompany", {"issuingCompany": root, "language": "pt-br"})
    except (requests.RequestException, ValueError):   # raiz fora da B3: a API responde vazio
        res = None
    row = res[0] if isinstance(res, list) and res else {}

    def num(k):
        try:
            return float(str(row.get(k, "")).replace(".", "").replace(",", "."))
        except ValueError:
            return None
    out = {"on": num("numberCommonShares"), "pn": num("numberPreferredShares"), "total": num("totalNumberShares")}
    out = out if out["total"] else {}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out), encoding="utf-8")
    return out or None


def anchor_shares(fs: FactSet, root: str, as_of: date | None = None, splits=(), symbol: str | None = None,
                  live: bool = True) -> None:
    """Fixa a escala absoluta da série da CVM pela contagem atual da B3: fator 1 ou 1000 (a B3 conta as ações
    emitidas, com tesouraria; a CVM aqui está sem tesouraria, então aceita a B3 até 20% acima e 15% abaixo).
    Point-in-time: compara com a última observação publicada até `as_of`, e a contagem de hoje da B3 é desfeita
    dos desdobramentos/grupamentos entre aquela observação e hoje (SBSP3 1:5 em 2026-04-29)."""
    obs = [f for f in fs.facts.get("shares", []) if as_of is None or f.filed <= as_of]
    if not obs:
        return
    last = max(obs, key=lambda f: (f.end, f.filed))
    if last.src.startswith("FRE"):
        # Contagem do FRE (antes de 2020) vem sempre em unidades: comparar com a B3 de hoje só arrisca um fator
        # 1000 por coincidência (Gafisa, grupada depois). Só confere o P/VPA, sem mudar a escala.
        if symbol:
            anchor_by_book(fs, symbol)
        return
    b3 = b3_share_counts(root)
    latest = last.value
    if not b3 or not latest:
        fs.notes.append("acoes_sem_ancora_b3")
        return
    split = 1.0
    for d, r in splits:
        if d > last.end and r > 0:
            split *= r
    ratio = b3["total"] / split / latest
    # Screen de hoje (`live`): B3 até 20% acima e 15% abaixo. Screen histórico: emissões, recompras e grupamentos
    # entre a data e hoje são normais, e a âncora só decide a unidade, com a janela de _harmonize_shares (≈3×).
    lo, hi = (0.85, 1.2) if live else (1 / 3.0, 3.0)
    k = next((c for c in (1.0, 1000.0, 0.001) if lo <= ratio / c <= hi), None)
    if k is None and symbol and lo < 0.85:
        # Documento antigo fora até da janela larga: grupamento ou reestruturação que a tabela de eventos não tem
        # (Marisa, Via, Gafisa, Ambipar). Tirar esses nomes do histórico seria viés de sobrevivência: a unidade sai
        # do P/VPA na data do documento, que não depende de desdobramento nenhum.
        fs.notes.append(f"b3_diverge ({ratio:.3g}×)")
        anchor_by_book(fs, symbol)
        return
    if k is None:
        fs.notes.append(f"acoes_divergem_b3 ({ratio:.3g}×)")
        return
    if k != 1.0:
        for c in SHARE_CONCEPTS:
            fs.facts[c] = [f if f.src.startswith("FRE") else Fact(f.start, f.end, f.value * k, f.filed, f.rank, f.src + f" (×{k:g} pela B3)")
                           for f in fs.facts.get(c, [])]


LIVE_DAYS = 45   # screen com data até 45 dias antes de hoje: âncora estrita na contagem atual da B3

# Preço/patrimônio plausível para a âncora de quem saiu da B3. A faixa cobre menos de 1000× (0,05 a 40 = 800×),
# então no máximo uma escala (1, 1000 ou 1/1000) cabe nela.
PB_RANGE = (0.05, 40.0)


def anchor_by_book(fs: FactSet, symbol: str) -> None:
    """Âncora de escala para companhia que não está mais na B3 (sem contagem de hoje) ou cuja contagem de hoje não
    serve para um documento antigo: preço do ticker na data do documento × ações ÷ patrimônio tem de dar um P/VPA
    plausível. Usa o documento mais recente com preço do ticker até 10 dias antes do fim do período (o ticker pode
    ter parado de negociar antes do último documento: ENBR3, VIIA3→BHIA3). A série já está numa escala só
    (_harmonize_shares), então o fator vale para todos os documentos."""
    from .valuation import price_at
    obs = sorted(fs.facts.get("shares", []), key=lambda f: (f.end, f.filed), reverse=True)
    eqs = {}
    for f in fs.facts.get("equity", []):
        if f.start is None and (f.end not in eqs or f.filed > eqs[f.end].filed):
            eqs[f.end] = f
    ends = sorted(eqs)

    def equity_at(d):   # balanço mais recente até a data da contagem, com até 120 dias (FRE: data de recebimento)
        k = bisect_right(ends, d) - 1
        return eqs[ends[k]] if k >= 0 and (d - ends[k]).days <= 120 else None

    last = p = eq = None
    for f in obs:
        q = price_at("BR", symbol, f.end)
        e = equity_at(f.end)
        if f.value and e and e.value > 0 and q and 0 <= (f.end - q[0]).days <= 10:
            last, p, eq = f, q, e
            break
    if last is None:
        fs.notes.append("acoes_sem_ancora")
        return
    equity = eq.value
    pb = p[1] * last.value / equity
    scales = (1.0,) if last.src.startswith("FRE") else (1.0, 1000.0, 0.001)   # FRE: sempre unidades
    k = next((c for c in scales if PB_RANGE[0] <= pb * c <= PB_RANGE[1]), None)
    if k is None:
        fs.notes.append(f"acoes_divergem_pl (P/VPA {pb:.3g})")
        return
    fs.notes.append("acoes_ancora_pl")
    if k != 1.0:
        for c in SHARE_CONCEPTS:
            fs.facts[c] = [f if f.src.startswith("FRE") else Fact(f.start, f.end, f.value * k, f.filed, f.rank, f.src + f" (×{k:g} pelo P/VPA)")
                           for f in fs.facts.get(c, [])]
