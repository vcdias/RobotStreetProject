"""Preços históricos do v2 para as base rates (decisão 14: histórico desde 2011), sem tocar no cache do v1.2.

Banco próprio em %LOCALAPPDATA%/robotstreet/fundamental/prices_hist.sqlite (regenerável), mesmo esquema do cache do
v1.2 (bars, b3_instruments, events):
- B3: COTAHIST anuais de 2010 a 2019 (arquivos públicos da B3, sem ajuste). De 2020 em diante vale o cache do v1.2,
  que tem os mesmos arquivos oficiais.
- Yahoo (EUA e eventos da B3): uma série inteira por ativo, de 2009 até hoje, baixada de uma vez. O Yahoo ajusta o
  histórico a cada desdobramento; baixar tudo no mesmo dia deixa preços e eventos coerentes entre si.

Modo histórico (`use_hist()`): `connect()` devolve uma conexão a este banco com o cache do v1.2 anexado só para
leitura e views temporárias com os nomes das tabelas do v1.2, então o código que consulta `bars`, `b3_instruments` e
`events` lê, sem mudar uma linha:
- bars da B3: este banco antes de 2020, o v1.2 depois;
- bars do Yahoo e events: só este banco (série coerente);
- b3_instruments: este banco antes de 2020, o v1.2 depois.
"""
from __future__ import annotations

import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from ..config import CACHE_DB, LOCAL_DIR

DB_PATH = LOCAL_DIR / "fundamental" / "prices_hist.sqlite"
B3_CUTOFF = "2020-01-01"
YAHOO_START = date(2009, 1, 1)
MODE = "live"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS bars (source TEXT, symbol TEXT, date TEXT, open REAL, high REAL, low REAL, close REAL,
    adjclose REAL, volume REAL, value_traded REAL, trades INTEGER, PRIMARY KEY (source, symbol, date)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS b3_instruments (date TEXT, symbol TEXT, codbdi TEXT, tpmerc TEXT, especi TEXT, name TEXT,
    isin TEXT, PRIMARY KEY (date, symbol, tpmerc)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS inst_sym ON b3_instruments (symbol, date);
CREATE TABLE IF NOT EXISTS events (source TEXT, symbol TEXT, date TEXT, kind TEXT, value REAL,
    PRIMARY KEY (source, symbol, date, kind)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS fetch_log (source TEXT, key TEXT, at TEXT, status TEXT, PRIMARY KEY (source, key));
"""


def use_hist(on: bool = True) -> None:
    """Liga o modo histórico: screens, universo e valor de mercado passam a ler as views deste módulo."""
    global MODE
    MODE = "hist" if on else "live"


def store() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=60)
    con.executescript(_SCHEMA)
    return con


def connect() -> sqlite3.Connection:
    """Conexão de leitura: no modo live, o cache do v1.2; no histórico, as views combinadas (ver docstring)."""
    if MODE != "hist":
        return sqlite3.connect(f"file:{CACHE_DB.as_posix()}?mode=ro", uri=True)
    con = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    con.execute(f"ATTACH DATABASE 'file:{CACHE_DB.as_posix()}?mode=ro' AS v12")
    con.executescript(f"""
        CREATE TEMP VIEW bars AS
            SELECT * FROM main.bars WHERE source = 'b3' AND date < '{B3_CUTOFF}'
            UNION ALL
            SELECT source, symbol, date, open, high, low, close, adjclose, volume, value_traded, trades
                FROM v12.bars WHERE source = 'b3' AND date >= '{B3_CUTOFF}'
            UNION ALL
            SELECT * FROM main.bars WHERE source = 'yahoo';
        CREATE TEMP VIEW b3_instruments AS
            SELECT date, symbol, codbdi, tpmerc, especi, name, isin FROM main.b3_instruments WHERE date < '{B3_CUTOFF}'
            UNION ALL
            SELECT date, symbol, codbdi, tpmerc, especi, name, isin FROM v12.b3_instruments WHERE date >= '{B3_CUTOFF}';
        CREATE TEMP VIEW events AS SELECT * FROM main.events;
    """)
    return con


_SHARED: sqlite3.Connection | None = None


def shared() -> sqlite3.Connection:
    """Conexão histórica reaproveitada (criar as views a cada consulta de preço custaria caro). Só no modo hist."""
    global _SHARED
    if _SHARED is None:
        _SHARED = connect()
    return _SHARED


# ------------------------------------------------------------------------------------------------ carga
def sync_b3_years(years: list[int], progress: bool = True) -> list[dict]:
    """COTAHIST anuais (lote padrão e fracionário) para o banco do v2. Usa o parser do v1.2 (função pura)."""
    from ..b3_official import download, parse, url_for
    con = store()
    done = {r[0] for r in con.execute("SELECT key FROM fetch_log WHERE source = 'b3' AND status = 'ok'")}
    out = []
    for y in years:
        key = f"COTAHIST_A{y}"
        if key in done:
            continue
        t = time.monotonic()
        rows = parse(download(url_for("A", y)))
        con.executemany("INSERT OR REPLACE INTO bars VALUES ('b3', :symbol, :date, :open, :high, :low, :close, NULL, "
                        ":volume, :value_traded, :trades)", rows)
        con.executemany("INSERT OR REPLACE INTO b3_instruments VALUES (:date, :symbol, :codbdi, :tpmerc, :especi, "
                        ":name, :isin)", rows)
        con.execute("INSERT OR REPLACE INTO fetch_log VALUES ('b3', ?, datetime('now'), 'ok')", (key,))
        con.commit()
        out.append({"year": y, "rows": len(rows), "s": round(time.monotonic() - t)})
        if progress:
            print(f"  COTAHIST {y}: {len(rows)} linhas ({out[-1]['s']} s)", file=sys.stderr, flush=True)
    con.close()
    return out


def sync_yahoo(symbols: list[str], market: str, start: date = YAHOO_START, workers: int = 4,
               progress: bool = True) -> dict:
    """Série inteira do Yahoo (barras + dividendos + desdobramentos) de cada símbolo, uma vez. Na B3 o que importa
    são os eventos (o preço oficial é o COTAHIST), mas as barras ficam também, para conferência."""
    from ..yahoo import fetch
    src = "yahoo"
    con = store()
    done = {r[0] for r in con.execute("SELECT key FROM fetch_log WHERE source = ?", (f"{src}-{market}",))}
    todo = [s for s in symbols if s not in done]
    errors: dict[str, str] = {}

    def job(sym):
        for attempt in range(3):
            try:
                return sym, fetch(sym, market, start), None
            except Exception as e:   # 404 = ativo que o Yahoo não tem
                err = f"{type(e).__name__}: {str(e)[:80]}"
                if "404" in err:
                    break
                time.sleep(2 * (attempt + 1))
        return sym, None, err

    t0 = time.monotonic()
    with ThreadPoolExecutor(workers) as ex:
        for i, (sym, data, err) in enumerate(ex.map(job, todo), 1):
            if data:
                key = sym if market == "US" else sym   # B3: símbolo sem o sufixo .SA
                con.executemany("INSERT OR REPLACE INTO bars VALUES ('yahoo', :symbol, :date, :open, :high, :low, "
                                ":close, :adjclose, :volume, NULL, NULL)",
                                [dict(b, symbol=key) for b in data["bars"]] if market == "US" else [])
                con.executemany("INSERT OR REPLACE INTO events VALUES ('yahoo', :symbol, :date, :kind, :value)",
                                data["events"])
            else:
                errors[sym] = err
            con.execute("INSERT OR REPLACE INTO fetch_log VALUES (?, ?, datetime('now'), ?)",
                        (f"{src}-{market}", sym, "ok" if data else (err or "")[:60]))
            if i % 200 == 0:
                con.commit()
                if progress:
                    print(f"  yahoo {market} {i}/{len(todo)} ({time.monotonic() - t0:.0f} s)", file=sys.stderr, flush=True)
    con.commit()
    con.close()
    return {"pedidos": len(todo), "erros": len(errors), "exemplos_erro": dict(list(errors.items())[:10])}
