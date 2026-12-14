"""Proventos pela CVM para quem saiu da bolsa e não tem proventos no Yahoo (base rates, decisão 20).

Fonte: linhas de dividendos e JCP pagos do fluxo de caixa (6.03) do DFP/ITR, por trimestre (o ITR é acumulado no
ano: o trimestre sai da diferença, como nos outros conceitos), divididas pelas ações em circulação no fim do
trimestre. O provento entra no último pregão do trimestre: a CVM dá a data de pagamento, não a data-ex, e só por
trimestre. Por isso só vale depois de passar na validação contra o Yahoo nas sobreviventes (`validate`).
Este é dado de desfecho (o que aconteceu depois da entrada), então usa todos os documentos publicados.

Validação de 2026-12-04 (32 sobreviventes não financeiras com proventos no Yahoo, fins de mês de 2021-06 a 2026-06,
2.009 checagens): com a DFC da controladora, a composição das units e a data recuada em 45 dias, o erro médio
absoluto do dividend yield de 12 meses ficou em 1,33 p.p. (mediana 0,44 p.p.). Não passa no limite de 0,5 p.p. da
decisão 20, então o motor roda **sem** estes proventos por padrão (nome marcado `sem_proventos_yahoo`). Para
comparação: sem proventos nenhuns, o erro médio é de 7,06 p.p. Os totais anuais batem com o Yahoo (PETR4, GOAU4,
TAEE11); o erro restante é de data (pagamento por trimestre contra data-ex).
"""
from __future__ import annotations

import statistics
from bisect import bisect_right
from datetime import date, timedelta

from . import cvm

ACCEPT_MAE = 0.005    # erro médio absoluto do dividend yield de 12 meses aceito (decisão 20)
LAG_DAYS = 45         # recuo da data de pagamento (fim do trimestre) para perto da data-ex; o melhor de 0 a 120 dias


def load(cnpjs: dict[str, str], first_year: int, last_year: int) -> dict[str, "cvm.FactSet"]:
    """FactSets da CVM com todos os DFP/ITR de `first_year` a `last_year` (CNPJ → FactSet)."""
    out = {c: cvm.FactSet("BR", c, n, "BRL") for c, n in cnpjs.items()}
    keep = set(cnpjs)
    for kind in ("DFP", "ITR"):
        for y in range(first_year, last_year + 1):
            try:
                z = cvm.download(kind, y)
            except FileNotFoundError:
                continue
            cvm._load_zip(z, kind.lower(), y, keep, out)
    for y in range(first_year, min(last_year, cvm.FRE_LAST_YEAR) + 1):   # ações antes de 2020: FRE
        if y >= cvm.FRE_FIRST_YEAR:
            cvm._load_fre(y, keep, out)
    for fs in out.values():
        cvm._harmonize_shares(fs)
    return out


def unit_factor(con, symbol: str) -> float:
    """Ações por unit (TAEE11 = 1 ON + 2 PN → 3), pela mediana da razão entre o fechamento da unit e o da classe
    subjacente (PN, senão ON) nos pregões em que as duas negociaram, arredondada. Não é unit: 1."""
    if not symbol.endswith("11"):
        return 1.0
    root = symbol[:4]
    for cls in (root + "4", root + "3"):
        rows = con.execute("SELECT u.close / c.close FROM bars u JOIN bars c ON c.source = u.source AND c.date = u.date "
                           "AND c.symbol = ? WHERE u.source = 'b3' AND u.symbol = ? AND u.close > 0 AND c.close > 0",
                           (cls, symbol)).fetchall()
        if len(rows) >= 20:
            return float(max(1, round(statistics.median(r[0] for r in rows))))
    return 1.0


def per_share(fs, symbol: str, sessions: list[str], factor: float = 1.0, lag_days: int = LAG_DAYS) -> dict[str, float]:
    """Pregão (último do trimestre) → provento pago por ação no trimestre (× `factor` ações por unit), na base de
    ações da época. Usa a DFC da controladora (o consolidado inclui o que as controladas pagam aos minoritários)."""
    cvm.anchor_by_book(fs, symbol)
    if any(n.startswith("acoes_divergem") or n == "acoes_sem_ancora" for n in fs.notes):
        return {}
    q = fs.quarters("dividends_paid_parent", date.max) or fs.quarters("dividends_paid", date.max)
    sh = fs.instants("shares", date.max)
    out: dict[str, float] = {}
    for end, (_, v, _) in sorted(q.items()):
        n = sh.get(end)
        if not n or not n.value or v <= 0:
            continue
        k = bisect_right(sessions, (end - timedelta(days=lag_days)).isoformat()) - 1
        if k >= 0:
            out[sessions[k]] = out.get(sessions[k], 0.0) + factor * v / n.value
    return out


def yield_12m(divs: dict[str, float], closes: dict[str, float], at: str) -> float | None:
    """Soma dos proventos nos 12 meses até `at` ÷ fechamento em `at`."""
    y0 = f"{int(at[:4]) - 1}{at[4:]}"
    p = closes.get(at)
    if not p:
        return None
    return sum(v for d, v in divs.items() if y0 < d <= at) / p


def validate(pairs: list[tuple[dict, dict, dict, list[str]]]) -> dict:
    """pairs: (proventos CVM, proventos Yahoo na base da época, fechamentos, datas de checagem), uma por companhia
    sobrevivente. Compara o dividend yield de 12 meses nas datas de checagem."""
    errs = []
    for cv, ya, closes, ats in pairs:
        for at in ats:
            if not ya:
                break   # sem proventos no Yahoo (ticker renomeado, ex.: CPLE6, TRPL4): não há referência
            a, b = yield_12m(cv, closes, at), yield_12m(ya, closes, at)
            if a is not None and b is not None:
                errs.append(abs(a - b))
    mae = statistics.mean(errs) if errs else None
    return {"n": len(errs), "mae": mae, "mediana": statistics.median(errs) if errs else None,
            "aceito": mae is not None and mae < ACCEPT_MAE}
