"""Valor de mercado e múltiplos (Pool C: FCF yield, earnings yield; exibição: EV/EBITDA, P/L).

Preço: último fechamento até `as_of` no cache de preços do v1.2, aberto SOMENTE LEITURA.
- B3: COTAHIST (preço bruto, sem ajuste), fonte de verdade da B3.
- EUA: Yahoo. O `close` do Yahoo vem ajustado por desdobramentos posteriores; o preço bruto do dia é
  close × (produto dos desdobramentos depois daquela data), para casar com a contagem de ações da época.

Ações: a observação mais recente publicada até `as_of`, levada à data do preço pelos desdobramentos entre as duas.
B3: soma por classe (ON × preço da ON + PN × preço da PN). Classe sem preço usa o da outra, com aviso.
EUA: total de ações × preço do ticker (classes não listadas ou de preço parecido; financeiras ficam fora).
"""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from ..config import CACHE_DB
from .facts import FactSet

STALE_DAYS = 10
MCAP_TOL = 1.5          # red team 2026-12-04: com 3×, multiclasse com 0,34–0,99× da Nasdaq passava calado
MAX_SHARES_AGE_FRE = 400
ON_PN_MAX = 5           # ON sem preço até 5× a PN pode usar o preço da PN
MAX_SHARES_AGE = 200    # contagem de ações mais velha que isso (dias até `as_of`) não serve
PN_SUFFIXES = ("4", "5", "6")


def _con():
    return sqlite3.connect(f"file:{CACHE_DB.as_posix()}?mode=ro", uri=True)


def price_at(market: str, symbol: str, as_of: date) -> tuple[date, float] | None:
    """(data, fechamento) do último pregão até `as_of`, sem ajuste (B3) ou com o ajuste de split do Yahoo."""
    from . import prices
    hist = prices.MODE == "hist"   # base rates: preços do banco histórico do v2 (prices.py)
    if not hist and not CACHE_DB.exists():
        return None
    src = "b3" if market == "BR" else "yahoo"
    con = prices.shared() if hist else _con()
    try:
        row = con.execute("SELECT date, close FROM bars WHERE source = ? AND symbol = ? AND date <= ? AND close > 0 "
                          "ORDER BY date DESC LIMIT 1", (src, symbol.upper(), as_of.isoformat())).fetchone()
    finally:
        if not hist:
            con.close()
    return (date.fromisoformat(row[0]), float(row[1])) if row else None


def _raw_price(fs: FactSet, market: str, symbol: str, as_of: date) -> tuple[date, float] | None:
    p = price_at(market, symbol, as_of)
    if p and market == "US":
        p = (p[0], p[1] * fs.split_factor(p[0], date.max))
    return p


def _shares_at(fs: FactSet, concept: str, as_of: date, price_day: date) -> float | None:
    """Ações da observação mais recente publicada até `as_of`, levadas à data do preço pelos desdobramentos entre
    as duas (nos dois sentidos: a capa do 10-Q pode ser posterior ao último preço)."""
    inst = fs.instants(concept, as_of)
    if not inst:
        return None
    d = max(inst)
    # O FRE (contagem de antes de 2020 na B3) é anual, com reapresentações: vale por até 400 dias.
    if (as_of - d).days > (MAX_SHARES_AGE_FRE if inst[d].src.startswith("FRE") else MAX_SHARES_AGE):
        return None
    if d <= price_day:
        return inst[d].value * fs.split_factor(d, price_day)
    return inst[d].value / fs.split_factor(price_day, d)


def market_cap(fs: FactSet, symbol: str, as_of: date) -> dict:
    """{'market_cap', 'price', 'price_date', 'flags'} com o que era público em `as_of`."""
    flags: list[str] = []
    sym = symbol.upper()
    if fs.market == "US":
        p = _raw_price(fs, "US", sym, as_of)
        if not p:
            return {"market_cap": None, "flags": ["sem_preco"]}
        if (as_of - p[0]).days > STALE_DAYS:   # mesma regra da B3: preço parado não vira valor de mercado
            return {"market_cap": None, "price": p[1], "price_date": p[0].isoformat(), "flags": ["preco_desatualizado"]}
        sh = _shares_at(fs, "shares", as_of, p[0])
        mcap = sh * p[1] if sh else None
        if not sh:
            flags.append("sem_acoes")
        return _out(mcap, p, as_of, flags)

    root = sym[:4]
    bad = [n.split(" ")[0] for n in fs.notes if n.startswith("acoes_divergem") or n == "acoes_sem_ancora"]
    if bad:   # escala das ações incerta (B3 ou P/VPA não batem; deslistada sem preço ou patrimônio): sem valor de mercado
        return {"market_cap": None, "flags": bad[:1]}

    def fresh(x):   # preço de classe que parou de negociar (ex.: PN convertida em ON) não entra no valor
        return x if x and (as_of - x[0]).days <= STALE_DAYS else None
    p_on = fresh(price_at("BR", root + "3", as_of))
    p_pn = next((x for x in (fresh(price_at("BR", root + s, as_of)) for s in PN_SUFFIXES) if x), None)
    p_sym = price_at("BR", sym, as_of)
    if not (p_on or p_pn):
        return {"market_cap": None, "flags": ["sem_preco"]}
    on = _shares_at(fs, "shares_on", as_of, (p_on or p_pn)[0]) or 0.0
    pn = _shares_at(fs, "shares_pn", as_of, (p_pn or p_on)[0]) or 0.0
    if not on and not pn:
        tot = _shares_at(fs, "shares", as_of, (p_sym or p_on or p_pn)[0])
        if not tot:
            return {"market_cap": None, "flags": ["sem_acoes"]}
        on, flags = tot, flags + ["acoes_sem_classe"]
    if pn and not p_pn and pn < 0.01 * (on + pn):
        pn = 0.0   # classe residual sem negociação (ex.: golden share da Sabesp, 1 PN)
    if on and not p_on and pn and on > ON_PN_MAX * pn:
        # ON sem negociação muitas vezes maior que a PN (Gol, Azul: a ON vale uma fração da PN): o preço da PN não
        # serve para ela, e o valor de mercado sairia inflado dezenas de vezes.
        return {"market_cap": None, "flags": ["on_sem_preco_desproporcional"]}
    if on and not p_on:
        flags.append("preco_on_substituido_pela_pn")
    if pn and not p_pn:
        flags.append("preco_pn_substituido_pela_on")
    mcap = on * (p_on or p_pn)[1] + pn * (p_pn or p_on)[1]
    ref = p_sym or p_on or p_pn
    return _out(mcap, ref, as_of, flags)


def _out(mcap, p, as_of, flags):
    if p and (as_of - p[0]).days > STALE_DAYS:
        flags.append("preco_desatualizado")
    return {"market_cap": mcap, "price": p[1] if p else None, "price_date": p[0].isoformat() if p else None,
            "flags": flags}


def multiples(m: dict, mcap: float | None) -> dict:
    """Múltiplos a partir das métricas e de um valor de mercado."""
    def yld(x):
        return x / mcap if x is not None and mcap and mcap > 0 else None

    ev = mcap + m["net_debt"] if mcap and m.get("net_debt") is not None else None
    ebitda = m.get("ebitda_ttm")
    # Lucro do controlador e FCF na proporção dele: o valor de mercado só remunera o acionista da listada
    # (GOAU4 consolida a Gerdau inteira; PAGP consolida a PAA).
    ni = m.get("net_income_parent_ttm", m.get("net_income_ttm"))
    share = m.get("parent_share")
    fcf = m.get("fcf_ttm")
    if fcf is not None and share is not None:
        fcf = fcf * share
    return {
        "market_cap": mcap,
        "earnings_yield": yld(ni),
        "fcf_yield": yld(fcf),
        "pe": mcap / ni if mcap and ni and ni > 0 else None,
        "ev": ev,
        "ev_ebitda": ev / ebitda if ev is not None and ebitda and ebitda > 0 else None,
    }


def valuation(fs: FactSet, symbol: str, as_of: date, m: dict | None = None, ref_mcap: float | None = None) -> dict:
    """Métricas do último trimestre conhecido + múltiplos no preço de `as_of`.

    `ref_mcap`: valor de mercado de referência (o do screener da Nasdaq no universo dos EUA, do mesmo dia). Se o
    calculado divergir mais de 3×, a contagem de ações está errada (uma classe só, escala): usa a referência, com
    aviso. Vale só para o screen ao vivo; a referência não é point-in-time."""
    m = dict(m or fs.latest(as_of) or {})
    mc = market_cap(fs, symbol, as_of)
    mcap, flags = mc["market_cap"], list(mc["flags"])
    if ref_mcap and ref_mcap > 0 and (not mcap or not (1 / MCAP_TOL <= mcap / ref_mcap <= MCAP_TOL)):
        flags.append(f"mcap_da_referencia ({(mcap or 0) / ref_mcap:.3g}×)")
        mcap = ref_mcap
    m.update(multiples(m, mcap))
    m.update({"price": mc.get("price"), "price_date": mc.get("price_date"),
              "flags": list(m.get("flags") or []) + flags + list(fs.notes)})
    return m
