"""Robustez operacional (2026-12-08): falhas do agy viram AgyFailure com diagnóstico; o MEC-FUND baixa B3 e CDI."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from desk import carren  # noqa: E402
from desk.fundamental import mecfund  # noqa: E402

PY = sys.executable


def _fails(cmd, timeout):
    try:
        carren.run_agy(cmd, timeout)
    except carren.AgyFailure as e:
        return e
    raise AssertionError("esperava AgyFailure")


def test_saida_vazia_e_codigo_de_erro():
    e = _fails([PY, "-c", "import sys; sys.stderr.write('cota esgotada'); sys.exit(3)"], 30)
    assert e.kind == "saída vazia (código 3)" and "cota esgotada" in e.diag["stderr_tail"]


def test_codigo_de_erro_com_stdout_vira_agy_failure():
    e = _fails([PY, "-c", "import sys; print('Error: rate limit'); sys.stderr.write('detalhe'); sys.exit(2)"], 30)
    assert e.kind == "erro do agy (código 2)" and e.diag["returncode"] == 2
    assert "rate limit" in e.diag["stdout_tail"] and "detalhe" in e.diag["stderr_tail"]
    # código ≠ 0 mas stdout traz JSON válido: não descarta a resposta
    out = carren.run_agy([PY, "-c", "import sys; print('{\"ok\": 1}'); sys.exit(1)"], 30)
    assert out.strip() == '{"ok": 1}'


def test_timeout_nao_derruba_o_ciclo():
    e = _fails([PY, "-c", "import time; print('parcial', flush=True); time.sleep(30)"], -58)   # limite de 2 s
    assert e.kind == "timeout"


def test_nao_iniciou():
    assert _fails([str(Path(PY).parent / "nao_existe.exe")], 30).kind == "não iniciou"


def test_resposta_normal_passa():
    assert carren.run_agy([PY, "-c", "print('{\"ok\": 1}')"], 30).strip() == '{"ok": 1}'


def test_modelo_fixado_pela_variavel():
    old = os.environ.pop("ROBOTSTREET_CM_MODEL", None)
    try:
        assert carren.agy_model_args() == [] and "não fixado" in carren.agy_model_label()
        os.environ["ROBOTSTREET_CM_MODEL"] = "gemini-x"
        assert carren.agy_model_args() == ["--model", "gemini-x"] and carren.agy_model_label() == "agy --model gemini-x"
    finally:
        os.environ.pop("ROBOTSTREET_CM_MODEL", None)
        if old is not None:
            os.environ["ROBOTSTREET_CM_MODEL"] = old


def test_mecfund_baixa_b3_e_cdi_desde_o_ultimo_pregao():
    import desk.feed as feed
    calls, orig = [], feed.sync_for
    feed.sync_for = lambda m, s, u, syms: calls.append((m, s.isoformat(), u.isoformat(), syms)) or \
        {"b3_days": [u.isoformat()], "cdi": u.isoformat(), "errors": [], "yahoo": []}
    try:
        from datetime import date
        st = SimpleNamespace(books={
            "A": SimpleNamespace(market="BR", start="2026-12-07", last_date="2026-12-07"),
            "B": SimpleNamespace(market="BR", start="2027-01-04", last_date=None),
            "C": SimpleNamespace(market="US", start="2026-12-07", last_date="2026-12-07")})
        r = mecfund.sync_b3_cdi(st, upto=date(2026, 12, 9))
        assert calls == [("BR", "2026-12-08", "2026-12-09", set())] and r["b3_days"] == ["2026-12-09"]
        calls.clear()
        assert mecfund.sync_b3_cdi(st, upto=date(2026, 12, 7)) == {"b3_days": [], "cdi": None, "errors": []}
        assert calls == []
    finally:
        feed.sync_for = orig


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
