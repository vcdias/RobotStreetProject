"""Cache local em SQLite (fora do Google Drive). Tudo aqui é regenerável a partir das fontes."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager

from .config import CACHE_DB, LOCAL_DIR

SCHEMA = """
CREATE TABLE IF NOT EXISTS bars (
    source TEXT NOT NULL,          -- 'yahoo' | 'b3'
    symbol TEXT NOT NULL,          -- ticker sem sufixo (PETR4, AAPL, PETR4F)
    date   TEXT NOT NULL,          -- AAAA-MM-DD no fuso do mercado
    open REAL, high REAL, low REAL, close REAL,
    adjclose REAL,                 -- ajustado por proventos (yahoo); NULL na B3
    volume REAL,                   -- quantidade (yahoo) ou NULL
    value_traded REAL,             -- volume financeiro em moeda local (b3); NULL no yahoo
    trades INTEGER,
    PRIMARY KEY (source, symbol, date)
);
CREATE TABLE IF NOT EXISTS events (
    source TEXT NOT NULL,
    symbol TEXT NOT NULL,
    date   TEXT NOT NULL,
    kind   TEXT NOT NULL,          -- 'dividend' | 'split'
    value  REAL NOT NULL,          -- valor por ação (dividend) ou razão novo/antigo (split)
    PRIMARY KEY (source, symbol, date, kind)
);
CREATE TABLE IF NOT EXISTS b3_instruments (
    date   TEXT NOT NULL,
    symbol TEXT NOT NULL,
    codbdi TEXT, tpmerc TEXT, especi TEXT, name TEXT, isin TEXT,
    PRIMARY KEY (date, symbol)
);
CREATE TABLE IF NOT EXISTS cdi (
    date TEXT PRIMARY KEY,
    rate_pct_day REAL NOT NULL     -- % ao dia (SGS 12)
);
CREATE INDEX IF NOT EXISTS bars_by_date ON bars (source, date);
CREATE TABLE IF NOT EXISTS fetch_log (
    source TEXT NOT NULL,
    key    TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (source, key)
);
"""


@contextmanager
def connect():
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(CACHE_DB, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")  # rotina diária e sessão de domingo podem coincidir
    try:
        con.executescript(SCHEMA)
        yield con
        con.commit()
    finally:
        con.close()
