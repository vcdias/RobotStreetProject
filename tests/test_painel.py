"""Testes do painel de uma página (desk/painel.py): semáforo, logs, pendências e transliteração ASCII."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from desk import engine, painel, scoring  # noqa: E402
from desk.fundamental import mecfund  # noqa: E402
from desk.ledger import Ledger  # noqa: E402


def _write_log(logs_dir: Path, name: str, body: str, mtime: datetime) -> Path:
    p = logs_dir / name
    p.write_text(body, encoding="utf-8")
    ts = mtime.timestamp()
    os.utime(p, (ts, ts))
    return p


def test_routine_status_detecta_em_andamento_e_log_incompleto():
    with tempfile.TemporaryDirectory() as tmp:
        orig_logs = painel.LOGS
        painel.LOGS = Path(tmp)
        try:
            # Log recente (< 2h) sem RC: rotina ainda em andamento (amarelo no build, não vermelho)
            _write_log(Path(tmp), "diaria_2026-12-08_2200.log",
                       "=== desk.py daily --market all\n[]\n", datetime(2026, 12, 8, 22, 2))
            s_run = painel.routine_status("diaria", datetime(2026, 12, 8, 22, 40))
            assert not s_run["ok"] and any("em andamento" in i for i in s_run["issues"]), s_run

            # Mesmo log > 2h depois ainda sem RC: log incompleto (vermelho)
            s_old = painel.routine_status("diaria", datetime(2026, 12, 9, 0, 30))
            assert not s_old["ok"] and any("log incompleto" in i for i in s_old["issues"]), s_old

            _write_log(Path(tmp), "diaria_2026-12-08_2205.log",
                       "=== desk.py daily --market all\n[]\n=== RC=0\n", datetime(2026, 12, 8, 22, 6))
            s_ok = painel.routine_status("diaria", datetime(2026, 12, 8, 22, 40))
            assert s_ok["ok"], s_ok
        finally:
            painel.LOGS = orig_logs


def test_ascii_transliteracao_sem_interrogacoes():
    s = painel._ascii("Painel 🟡 VERMELHO: rotina diaria: não rodou no horário — código 1 (pendência ≥ 2)")
    assert "?" not in s and "nao rodou no horario - codigo 1 (pendencia  2)" in s, s


def test_build_sinaliza_ciclos_abertos_revisoes_e_previsoes_vencidas():
    now = datetime(2026, 12, 15, 23, 0)
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        logs = t / "logs"
        logs.mkdir()
        (t / "ledger").mkdir()
        (t / "cycles").mkdir()
        (t / "cycles_fund").mkdir()
        (t / "reports").mkdir()

        # Logs verdes no horário
        _write_log(logs, "diaria_2026-12-15_2200.log",
                   "=== desk.py daily --market all\n[]\n=== RC=0\n", datetime(2026, 12, 15, 22, 5))
        _write_log(logs, "mecfund_2026-12-15_2230.log",
                   "=== mecfund daily BR\n{}\n=== RC=0\n", datetime(2026, 12, 15, 22, 35))

        # Ledger v1.2 com ciclo aberto sem fechamento + previsão vencida sem resolução
        l1 = Ledger(t / "ledger" / "ledger.jsonl")
        engine.init_books(l1, date(2026, 12, 7))
        l1.append_batch([
            {"type": "cycle_final", "cycle": "2026-12-06", "date": "2026-12-06", "tickets": [],
             "predictions": [{"id": "WB-P1", "trader": "WB", "p": 0.6, "resolve_by": "2026-12-10"}]},
            {"type": "cycle_open", "cycle": "2026-12-13", "date": "2026-12-13"},
        ])

        # Ledger v2 com ciclo aberto sem fechamento + posição aberta + revisão extraordinária aberta
        l2 = Ledger(t / "ledger" / "fundamental.jsonl")
        mecfund.init(l2, date(2026, 12, 7), ("MEC-FUND-BR", "FUND-BR"))
        l2.append_batch([
            {"type": "order", "date": "2026-12-07", "book": "FUND-BR", "order_id": "O-1",
             "symbol": "WEGE3", "entry_date": "2026-12-08", "pool": "W", "sector": "Bens Industriais",
             "target_value": 1000.0, "meta": {"authors": ["WB"], "tickets": ["T-1"]}},
            {"type": "entry", "date": "2026-12-08", "book": "FUND-BR", "order_id": "O-1", "pos_id": "P-1",
             "symbol": "WEGE3", "qty": 20.0, "price": 50.0, "cost": 0.5, "cost_rate": 0.0005,
             "exit_date": "2027-12-08"},
            {"type": "monthly_open", "cycle": "2027-01-03", "date": "2027-01-03"},
            {"type": "watch_review", "date": "2026-12-14", "book": "FUND-BR", "pos_id": "P-1",
             "symbol": "WEGE3", "key": "P-1|queda_20|2026-12-14", "kind": "queda_20", "note": "queda"},
        ])

        (t / "cycles" / "resolucoes_previsoes.json").write_text(json.dumps({}), encoding="utf-8")

        orig_logs, orig_root, orig_res = painel.LOGS, painel.REPO_ROOT, scoring.RESOLUTIONS
        painel.LOGS, painel.REPO_ROOT, scoring.RESOLUTIONS = logs, t, t / "cycles" / "resolucoes_previsoes.json"
        try:
            p = painel.build(now=now)
            assert p["level"] == "AMARELO", p
            assert not p["red"], p["red"]
            assert any("2026-12-13" in y for y in p["yellow"]), p["yellow"]
            assert any("2027-01-03" in y for y in p["yellow"]), p["yellow"]
            assert any("WB-P1" in x for x in p["pend"]), p["pend"]
            assert any("FUND-BR WEGE3 (P-1)" in x for x in p["pend"]), p["pend"]
            md = painel.markdown(p)
            assert "Painel do desk: 🟡 AMARELO" in md and "Pontuação do v2" in md

            # resolucoes_previsoes.json corrompido -> VERMELHO (não quebra o painel)
            (t / "cycles" / "resolucoes_previsoes.json").write_text("{invalido", encoding="utf-8")
            p_bad = painel.build(now=now)
            assert p_bad["level"] == "VERMELHO" and any("resolucoes_previsoes.json" in r for r in p_bad["red"]), p_bad
        finally:
            painel.LOGS, painel.REPO_ROOT, scoring.RESOLUTIONS = orig_logs, orig_root, orig_res


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
