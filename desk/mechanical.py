"""Baseline Mecânico (Rulebook v1.2, Seção 3.2): a versão sem IA de cada estratégia.

Toda semana, os books MEC-W-XX e MEC-C-XX recebem ordens para os sinais puros do setup (os mesmos candidatos do
pacote do domingo), com os níveis padrão do SETUPS.md e p = taxa histórica da célula. Sem filtro de EV, sem tese,
sem debate e só saídas mecânicas (stop, alvo, time stop). Mesmas regras de risco, custos, aportes e caixa de um
book de trader, e o mesmo limite de 3 ordens por book por semana. Sem kill switch (ver books.MECH_PARAMS).

Quando há mais sinais que ordens, decide um sorteio com semente fixa: sha256("ciclo|book|ativo"). Reproduzível,
auditável e sem viés de tamanho. O ranking anterior por EV da célula escolhia o tier com p histórico maior, uma
diferença dentro do ruído amostral que favorecia os papéis menos líquidos (red team da Carren, 02k).

Fica de fora: resultado dentro do blackout (EUA), FII (sem base rate), ativo já aberto no book, stop inválido, custo
de ida e volta acima do veto, célula de base rate inexistente e setor que já tem o máximo de posições (contando as
ordens da própria semana).

O plano é calculado na abertura do ciclo, que guarda só o hash dele (`mechanical_sha256` no cycle_open), e gravado no
final do domingo. Assim os traders não veem as escolhas do robô enquanto escrevem os rascunhos.

A pergunta que ele responde: se um trader bate o Random Book e o índice, mas perde para o próprio sinal mecânico,
o edge é do fator quantitativo e o julgamento está atrapalhando.
"""
from __future__ import annotations

import hashlib

from . import admission, engine
from .base_rates import DEFAULT_M, cost_per_side
from .books import MECH_SETUP, State

MAX_ORDERS_PER_BOOK = 3
K_DEFAULT = 2.0


def lottery(cycle: str, book: str, symbol: str) -> str:
    return hashlib.sha256(f"{cycle}|{book}|{symbol}".encode()).hexdigest()


def plan(st: State, packet: dict, cycle: str) -> tuple[list[dict], list[dict]]:
    """Ordens dos books mecânicos para o ciclo e o registro do que ficou de fora. Não grava nada."""
    orders, log = [], []
    for book, setup in MECH_SETUP.items():
        b = st.books.get(book)
        mkt = book.rsplit("-", 1)[1]
        if b is None or mkt not in packet["markets"]:
            continue
        M = packet["markets"][mkt]
        if b.killed:
            log.append({"book": book, "symbol": None, "status": "skipped", "reason": "kill switch ativo"})
            continue
        if mkt == "US" and M.get("earnings_synced") is False:
            log.append({"book": book, "symbol": None, "status": "warning",
                        "reason": "calendário de resultados não sincronizado: blackout não checado"})
        held = {p.symbol for p in b.positions.values()} | {o["symbol"] for o in b.pending.values()}
        sectors: dict[str, int] = {}
        for x in list(b.positions.values()):
            if x.sector:
                sectors[x.sector] = sectors.get(x.sector, 0) + 1
        for o in b.pending.values():
            if o.get("sector"):
                sectors[o["sector"]] = sectors.get(o["sector"], 0) + 1
        eligible = []
        for c in M["candidates"]:
            if c["setup"] != setup:
                continue
            sym = c["symbol"]

            def out(reason):
                log.append({"book": book, "symbol": sym, "status": "skipped", "reason": reason})
            if c["cls"] == "FII":
                out("FII sem base rate")
                continue
            if c.get("earnings_blackout"):
                out(f"resultado em {c.get('earnings')} dentro do blackout")
                continue
            if sym in held:
                out("já aberto no book")
                continue
            br = c.get("base_rate_default")
            if not br:
                out("sem célula de base rate")
                continue
            stop, ref = c["default_stop"], c["close"]
            if not (0 < stop < ref):
                out(f"stop padrão inválido ({stop})")
                continue
            cost_ratio = 2 * cost_per_side(mkt, c["adtv20"]) * ref / (ref - stop)
            if cost_ratio > engine.COST_VETO:
                out(f"custo de ida e volta = {cost_ratio:.0%} do risco")
                continue
            eligible.append((lottery(cycle, book, sym), sym, c, br))
        eligible.sort()
        placed = 0
        for _, sym, c, br in eligible:
            if placed >= MAX_ORDERS_PER_BOOK:
                log.append({"book": book, "symbol": sym, "status": "skipped",
                            "reason": f"fora do sorteio (máximo de {MAX_ORDERS_PER_BOOK} ordens por semana)"})
                continue
            sec = c.get("sector")
            if sec and sectors.get(sec, 0) >= b.params["max_sector"]:
                log.append({"book": book, "symbol": sym, "status": "skipped",
                            "reason": f"setor {sec} já tem {b.params['max_sector']} posições ou ordens"})
                continue
            ev = admission.evaluate(mkt, setup, br["p"], K_DEFAULT, DEFAULT_M[setup], M["regime"], c["tier"])["ev_empirical"]
            try:
                o = engine.order_event(st, {
                    "book": book, "symbol": sym, "cls": c["cls"], "sector": sec, "issuer": c.get("issuer"), "setup": setup,
                    "p": round(br["p"], 4), "m": DEFAULT_M[setup], "adtv": c["adtv20"], "entry_date": M["entry_date"],
                    "band": c["band"], "stop": c["default_stop"], "target": c["default_target"],
                    "ticket_id": f"{cycle}-{book}-{sym}", "etf_cap": False, "atr14": c["atr14"], "l_rule": "empirical"})
            except ValueError as e:
                log.append({"book": book, "symbol": sym, "status": "skipped", "reason": f"ordem recusada: {e}"})
                continue
            orders.append(o)
            placed += 1
            if sec:
                sectors[sec] = sectors.get(sec, 0) + 1
            log.append({"book": book, "symbol": sym, "status": "ordered", "p": round(br["p"], 4), "ev": ev})
    return orders, log
