"""Pontuação do v1.2 (desk/scoring.py): simulação do desfecho, desfecho do ledger e placar."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from desk import scoring  # noqa: E402

D = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10"]


def test_alvo_primeiro():
    rows = [(D[0], 100, 101, 99, 100), (D[1], 100, 106, 99, 105)]
    r = scoring.simulate(rows, D[0], [99, 101], 95, 105)
    assert r == {"status": "resolvido", "o": 1, "kind": "target", "exit_date": D[1]}


def test_stop_antes_do_alvo_no_mesmo_pregao():
    rows = [(D[0], 100, 106, 94, 100)]
    r = scoring.simulate(rows, D[0], [99, 101], 95, 105)
    assert r["o"] == 0 and r["kind"] == "stop"


def test_gap_na_abertura_vira_contrafactual():
    rows = [(D[0], 102, 103, 101, 102), (D[1], 102, 106, 101, 105)]
    r = scoring.simulate(rows, D[0], [99, 101], 95, 105)
    assert r["status"] == "gap" and r["counterfactual"]["o"] == 1


def test_time_stop_e_aberto():
    rows = [(D[i], 100, 101, 99, 100) for i in range(3)]
    assert scoring.simulate(rows, D[0], [99, 101], 95, 105, time_stop=3)["kind"] == "time"
    assert scoring.simulate(rows, D[0], [99, 101], 95, 105, time_stop=5)["status"] == "aberto"
    assert scoring.simulate(rows, "2026-12-01", [99, 101], 95, 105)["status"] == "sem dado"


def test_abertura_seguinte_alem_do_stop_sai_na_abertura():
    rows = [(D[0], 100, 101, 99, 100), (D[1], 94, 107, 93, 106)]
    r = scoring.simulate(rows, D[0], [99, 101], 95, 105)
    assert r["kind"] == "stop" and r["exit_date"] == D[1]


def _events(status="passed", exit_kind=None):
    t = {"ticket_id": "C1-WB-US-X", "trader": "WB", "book": "WB-US", "market": "US", "symbol": "X", "setup": "W",
         "p_pre": 0.5, "p_critico": 0.3, "p_post": 0.4, "p_critico_final": 0.3, "band": [99, 101], "stop": 95,
         "target": 105, "m": 2.0, "rr": 1.0, "regime": "all", "tier": "all", "entry_date": D[0], "status": status}
    ev = [{"type": "cycle_final", "cycle": "2026-12-06", "tickets": [t], "predictions": [
        {"id": "P1", "trader": "CM", "p": 0.8, "resolve_by": "2026-12-09", "text": "x"},
        {"id": "P2", "trader": "CM", "p": 0.3, "resolve_by": "2026-12-31", "text": "y"}]}]
    if exit_kind:
        ev += [{"type": "order", "order_id": "O1", "ticket_id": t["ticket_id"]},
               {"type": "entry", "order_id": "O1", "pos_id": "O1", "price": 100, "date": D[0]},
               {"type": "exit", "pos_id": "O1", "kind": exit_kind, "date": D[2], "price": 105}]
    return ev


class FakeCon:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, sql, args):
        return self.rows


def test_placar_usa_ledger_e_contrafactual():
    orig_ref = scoring.reference
    scoring.reference = lambda t: 0.4   # taxa histórica fixa para o teste
    try:
        rows = [(D[0], 100, 101, 99, 100), (D[1], 100, 106, 99, 105)]
        sc = scoring.score(_events("passed"), FakeCon(rows), {"P1": {"o": 1, "fonte": "BCB"}}, date(2026, 12, 15))
        r = sc["tickets"][0]
        assert r["status"] == "resolvido" and r["o"] == 1 and r["fonte"] == "simulado: passed"
        s = sc["placar"]["autor|WB|US|p_post"]
        assert s["n"] == 1 and abs(s["brier"] - 0.36) < 1e-9 and abs(s["brier_ref"] - 0.36) < 1e-9
        assert sc["placar"]["critico|CM|US|p_critico_final"]["n"] == 1
        assert [p["estado"] for p in sc["previsoes"]] == ["resolvida", "em aberto"]
        # posição encerrada por stop no ledger: vale o ledger, não a simulação (que daria alvo)
        sc2 = scoring.score(_events("ordered", "stop"), FakeCon(rows), {}, date(2026, 12, 15))
        assert sc2["tickets"][0]["o"] == 0 and sc2["tickets"][0]["fonte"] == "ledger"
        assert sc2["previsoes"][0]["estado"] == "vencida, sem resolução"
        # venda antecipada: contrafactual
        sc3 = scoring.score(_events("ordered", "sell"), FakeCon(rows), {}, date(2026, 12, 15))
        assert sc3["tickets"][0]["o"] == 1 and "venda antecipada" in sc3["tickets"][0]["fonte"]
        # retirado não entra no placar oficial nem no contrafactual de gap
        gap_rows = [(D[0], 102, 103, 101, 102), (D[1], 102, 106, 101, 105)]
        sc4 = scoring.score(_events("withdrawn"), FakeCon(gap_rows), {}, date(2026, 12, 15))
        assert sc4["placar"] == {} and sc4["contrafactual_gap"] == {}
        assert "Pontuação do v1.2" in scoring.markdown(sc)
    finally:
        scoring.reference = orig_ref


def test_consenso_nao_sobrescreve_desfecho_do_trader():
    orig_ref = scoring.reference
    scoring.reference = lambda t: 0.4
    try:
        rows = [(D[0], 100, 101, 99, 100), (D[1], 100, 106, 99, 105)]
        ev = _events("ordered")
        tid = ev[0]["tickets"][0]["ticket_id"]
        # Trader WB-US executa e faz VENDER antecipado (deve ir para contrafactual = alvo);
        # CONS-US compartilha o mesmo ticket_id e fecha no stop no ledger (não pode sobrescrever WB-US).
        ev += [
            {"type": "order", "book": "WB-US", "order_id": "O-WB", "ticket_id": tid},
            {"type": "order", "book": "CONS-US", "order_id": "O-CONS", "ticket_id": tid},
            {"type": "entry", "book": "WB-US", "order_id": "O-WB", "pos_id": "P-WB", "price": 100, "date": D[0]},
            {"type": "entry", "book": "CONS-US", "order_id": "O-CONS", "pos_id": "P-CONS", "price": 100, "date": D[0]},
            {"type": "exit", "book": "WB-US", "pos_id": "P-WB", "kind": "sell", "date": D[1], "price": 101},
            {"type": "exit", "book": "CONS-US", "pos_id": "P-CONS", "kind": "stop", "date": D[2], "price": 95},
        ]
        sc = scoring.score(ev, FakeCon(rows), {}, date(2026, 12, 15))
        r = sc["tickets"][0]
        assert r["o"] == 1 and "venda antecipada" in r["fonte"], r

        # Caso inverso: WB-US fecha no alvo no ledger, CONS-US pula a ordem por limite de posições.
        ev2 = _events("ordered")
        ev2 += [
            {"type": "order", "book": "WB-US", "order_id": "O-WB2", "ticket_id": tid},
            {"type": "order", "book": "CONS-US", "order_id": "O-CONS2", "ticket_id": tid},
            {"type": "entry", "book": "WB-US", "order_id": "O-WB2", "pos_id": "P-WB2", "price": 100, "date": D[0]},
            {"type": "skip", "book": "CONS-US", "order_id": "O-CONS2", "kind": "max_positions", "reason": "cheio"},
            {"type": "exit", "book": "WB-US", "pos_id": "P-WB2", "kind": "target", "date": D[2], "price": 105},
        ]
        sc2 = scoring.score(ev2, FakeCon([]), {}, date(2026, 12, 15))
        r2 = sc2["tickets"][0]
        assert r2["o"] == 1 and r2["fonte"] == "ledger", r2
    finally:
        scoring.reference = orig_ref


def test_shadow_forecasts_e_auto_resolucao_de_previsoes():
    orig_ref = scoring.reference
    scoring.reference = lambda t: 0.25
    try:
        rows = [(D[0], 100, 101, 99, 100), (D[1], 100, 106, 99, 105)]

        class MixedCon:
            def execute(self, sql, args):
                if "FROM cdi" in sql:
                    return self._one(("2026-12-10", 0.050788))   # pregão exato 10/12 (~13.65% a.a.)
                if "SELECT date, close FROM bars" in sql:
                    sym = args[1]
                    if sym == "^VIX":
                        return self._one(("2026-12-18", 22.5))   # último pregão US <= 2026-12-20 (domingo) é sexta 18/12
                    if sym == "SPY":
                        return self._one(("2026-12-04", 600.0))  # barra velha (stale) para resolve_by 2026-12-10
                return rows

            @staticmethod
            def _one(val):
                class Cur:
                    def fetchone(self):
                        return val
                return Cur()

        ev = [{"type": "cycle_final", "cycle": "2026-12-06", "tickets": [],
               "shadow_forecasts": [
                   {"shadow_id": "2026-12-06-SH-US-W-AAPL", "trader": "WB", "market": "US", "symbol": "AAPL",
                    "setup": "W", "p": 0.60, "band": [99, 101], "stop": 95, "target": 105, "entry_date": D[0],
                    "base_rate_default": {"p": 0.25, "n": 200}},
                   {"shadow_id": "2026-12-06-SH-BR-C-WEGE3", "trader": "WB", "market": "BR", "symbol": "WEGE3",
                    "setup": "C", "p": 0.55, "band": [99, 101], "stop": 95, "target": 105, "entry_date": D[0],
                    "base_rate_default": {"p": 0.30, "n": 200}},
               ],
               "predictions": [
                   {"id": "P-CDI", "trader": "WB", "p": 0.8, "resolve_by": "2026-12-10",
                    "series": "CDI", "op": ">", "level": 13.0, "text": "CDI > 13%"},
                   {"id": "P-VIX", "trader": "CM", "p": 0.7, "resolve_by": "2026-12-20",
                    "series": "^VIX", "op": ">", "level": 20.0, "text": "^VIX > 20"},
                   {"id": "P-STALE", "trader": "WB", "p": 0.5, "resolve_by": "2026-12-10",
                    "series": "SPY", "op": ">", "level": 590.0, "text": "SPY > 590"},
                   {"id": "P-TODAY", "trader": "CM", "p": 0.5, "resolve_by": "2026-12-21",
                    "series": "^VIX", "op": ">", "level": 20.0, "text": "^VIX > 20 hoje"},
               ]}]
        sc = scoring.score(ev, MixedCon(), {}, date(2026, 12, 21))
        assert sc["placar_shadow"]["WB|BR+US"]["n"] == 2
        assert sc["placar_shadow"]["WB|US"]["n"] == 1 and sc["placar_shadow"]["WB|BR"]["n"] == 1
        by_id = {p["id"]: p for p in sc["previsoes"]}
        assert by_id["P-CDI"]["estado"] == "resolvida" and by_id["P-CDI"]["o"] == 1
        assert by_id["P-VIX"]["estado"] == "resolvida" and by_id["P-VIX"]["o"] == 1
        assert by_id["P-STALE"]["estado"] == "vencida, sem resolução"     # barra 12-04 não resolve 12-10
        assert by_id["P-TODAY"]["estado"] == "em aberto"                  # resolve_by == today não resolve antes do fim do dia
        md = scoring.markdown(sc)
        assert "Shadow forecasts" in md and "120 resolvidas" in md and "Portão Wharlie: 2/120" in md
    finally:
        scoring.reference = orig_ref


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
