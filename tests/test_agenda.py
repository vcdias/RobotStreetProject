"""Testes da agenda do ciclo mensal do v2 (sem rede). Rodar: python tests/test_agenda.py"""
import os
import sys
import tempfile
from contextlib import contextmanager
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TMP = Path(tempfile.mkdtemp(prefix="agenda_"))
from desk.fundamental import agenda, screens  # noqa: E402

D = date.fromisoformat


@contextmanager
def _pools(path):
    """ROBOTSTREET_POOLS só durante o teste. Definido na importação, valeria para os outros módulos de teste do
    mesmo processo (pytest) e esconderia o screen de test_monthly."""
    old = os.environ.get("ROBOTSTREET_POOLS")
    os.environ["ROBOTSTREET_POOLS"] = str(path)
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("ROBOTSTREET_POOLS", None)
        else:
            os.environ["ROBOTSTREET_POOLS"] = old


def test_domingos_de_ciclo():
    assert agenda.next_cycle(D("2026-12-05")) == D("2027-01-03")      # dezembro não tem ciclo (decisão 23)
    assert not agenda.is_cycle_day(D("2026-12-27"))
    assert agenda.is_cycle_day(D("2027-01-03")) and agenda.is_cycle_day(D("2027-01-31"))
    assert agenda.next_cycle(D("2027-01-04")) == D("2027-01-31")
    assert agenda.next_cycle(D("2027-12-27")) == D("2028-01-30")       # 26/12/2027 já passou
    assert all(agenda.last_sunday(2027, m).weekday() == 6 for m in range(1, 13))
    os.environ["ROBOTSTREET_FIRST_CYCLE_FUND"] = "2027-01-10"          # plano B
    try:
        assert agenda.next_cycle(D("2027-01-03")) == D("2027-01-10") and not agenda.is_cycle_day(D("2027-01-03"))
        assert agenda.next_cycle(D("2027-01-11")) == D("2027-01-31")
    finally:
        del os.environ["ROBOTSTREET_FIRST_CYCLE_FUND"]


def test_pregao_do_screen():
    c = D("2027-01-03")
    assert agenda.screen_date("BR", c) == D("2026-12-30")             # a B3 não abre em 31/12
    assert agenda.screen_date("US", c) == D("2026-12-31")
    assert agenda.screen_date("BR", D("2027-03-28")) == D("2027-03-25")   # sexta-feira santa; o mês fecha depois


def test_status():
    from desk.fundamental import mecfund
    from desk.ledger import Ledger
    lg = Ledger(TMP / "l.jsonl")
    mecfund.init(lg, D("2026-12-07"))
    ev = lg.read()
    st = agenda.status(ev, D("2027-01-03"))
    assert st["cycle_day"] and st["month1"] and not st["fund_books_open"] and not st["cycle_opened"]
    mecfund.init(lg, D("2027-01-04"), mecfund.FUND_BOOKS)
    ev = lg.read() + [{"type": "monthly_open", "cycle": "2027-01-03"}]
    st = agenda.status(ev, D("2027-01-03"))
    assert st["fund_books_open"] and st["month1"] and st["cycle_opened"] and not st["cycle_final"]
    st = agenda.status(ev, D("2027-01-31"))
    assert not st["month1"] and st["unfinished"] == ["2027-01-03"]
    ev.append({"type": "monthly_final", "cycle": "2027-01-03"})
    st = agenda.status(ev, D("2027-01-10"))
    assert not st["cycle_day"] and st["cycle"] == "2027-01-31" and st["unfinished"] == [] and not st["month1"]


@contextmanager
def _fake_screens(pools):
    """screens.run/write falsos (sem rede) e a pasta de pools do teste; devolve a lista de chamadas."""
    calls = []
    real = screens.run, screens.write

    def fake_run(m, d, progress=False):
        calls.append((m, d))
        return [{"symbol": "AAA", "status": "ok"}]

    def fake_write(m, d, rows):
        p = agenda.screen_path(m, d)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("symbol\nAAA\n", encoding="utf-8")
        return p
    screens.run, screens.write = fake_run, fake_write
    try:
        with _pools(pools):
            yield calls
    finally:
        screens.run, screens.write = real


def test_screen_devido_e_idempotente():
    with _fake_screens(TMP / "pools") as calls:
        r = agenda.run_screens(D("2026-12-20"))                         # ciclo a 14 dias
        assert r["BR"]["status"] == "o pregão do screen ainda não fechou" and not calls
        r = agenda.run_screens(D("2026-12-31"))                         # B3 fechou em 30/12; EUA ainda não
        assert r["BR"]["status"] == "gerado" and r["US"]["status"].startswith("o pregão") and calls == [("BR", D("2026-12-30"))]
        r = agenda.run_screens(D("2027-01-02"))
        assert r["BR"]["status"] == "já existe" and r["US"]["status"] == "gerado" and len(calls) == 2
        assert agenda.run_screens(D("2027-01-03"))["US"]["status"] == "já existe" and len(calls) == 2


def test_screen_de_sexta_a_noite_sai_depois_do_fechamento():
    """[C12] Ao vivo (sem --today), a rotina das 22h30 de sexta gera o screen da sexta; às 15h, ainda não. Com
    --today explícito, a regra continua pela data (determinística)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    brt = ZoneInfo("America/Sao_Paulo")
    fri = D("2027-01-29")                                               # ciclo de domingo, 2027-01-31
    with _fake_screens(tempfile.mkdtemp(prefix="agenda_sexta_")) as calls:     # pasta própria: nada já existe
        assert agenda.screen_date("BR", D("2027-01-31")) == fri == agenda.screen_date("US", D("2027-01-31"))
        r = agenda.run_screens(fri)                                     # --today 2027-01-29: pela data, espera
        assert r["BR"]["status"].startswith("o pregão") and r["US"]["status"].startswith("o pregão") and not calls
        r = agenda.run_screens(fri, live=True, now=datetime(2027, 1, 29, 15, 0, tzinfo=brt))      # pregões abertos
        assert r["BR"]["status"].startswith("o pregão") and r["US"]["status"].startswith("o pregão") and not calls
        r = agenda.run_screens(fri, live=True, now=datetime(2027, 1, 29, 22, 30, tzinfo=brt))     # rotina das 22h30
        assert r["BR"]["status"] == "gerado" and r["US"]["status"] == "gerado", r
        assert sorted(calls) == [("BR", fri), ("US", fri)]
        assert agenda.run_screens(fri, live=True, now=datetime(2027, 1, 29, 23, 0, tzinfo=brt))["BR"]["status"] == "já existe"


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"ok   {name}")
            except Exception as e:  # noqa: BLE001
                fails += 1
                import traceback
                print(f"FAIL {name}: {type(e).__name__}: {e}")
                traceback.print_exc()
    print(f"\n{fails} falha(s)")
    sys.exit(1 if fails else 0)
