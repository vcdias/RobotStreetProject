"""Isolamento dos testes sob pytest (não muda nada em `python tests/test_*.py`, que não carrega este arquivo).

`desk.config` lê `ROBOTSTREET_HOME` uma vez, na importação, e dali saem o cache (`cache.sqlite`), os locks, os
cofres (`vault*`), os dossiês e o banco do MEC-FUND. Este conftest é carregado pelo pytest antes de coletar
qualquer teste, então aponta `ROBOTSTREET_HOME` para uma pasta temporária da sessão antes de alguém importar o
desk: nenhum teste toca `%LOCALAPPDATA%\\robotstreet`. A pasta é apagada no fim da sessão.

(Testes que dependem do cache real, como `test_feed_real_so_leitura`, saem cedo quando ele não existe.)
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

if "desk.config" in sys.modules:      # algum plugin importou o desk antes: o isolamento não valeria
    raise RuntimeError("desk.config importado antes do conftest: ROBOTSTREET_HOME não seria isolado")

_HOME = tempfile.mkdtemp(prefix="robotstreet_pytest_")
os.environ["ROBOTSTREET_HOME"] = _HOME


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_HOME, ignore_errors=True)
