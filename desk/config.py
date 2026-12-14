"""Caminhos e constantes do desk.

O cache de preços fica FORA do Google Drive (sincronizar um SQLite em uso corrompe o arquivo).
O ledger fica no repositório, em arquivos de texto append-only escritos só pelo desk.py.
"""
from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
LEDGER_DIR = REPO_ROOT / "ledger"

LOCAL_DIR = Path(os.environ.get("ROBOTSTREET_HOME", Path(os.environ.get("LOCALAPPDATA", Path.home())) / "robotstreet"))
CACHE_DB = LOCAL_DIR / "cache.sqlite"

MARKETS = ("BR", "US")
MARKET_TZ = {"BR": "America/Sao_Paulo", "US": "America/New_York"}

# User-Agent genérico: a API da Nasdaq trava (timeout) com qualquer sufixo personalizado.
HTTP_HEADERS = {"User-Agent": "Mozilla/5.0"}
HTTP_TIMEOUT = 30

# Série SGS do Banco Central: CDI diário, em % ao dia.
BCB_CDI_SERIES = 12
