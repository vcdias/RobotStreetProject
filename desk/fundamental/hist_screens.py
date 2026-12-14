"""Screens de todos os meses do histórico, para as base rates (decisões 14 e 19). Mesmas regras do screen do mês
(`screens.features` + `screens.score`), no modo histórico de preços, com o universo histórico mensal.

- B3: um mês por processo (`cvm.load` depende da data: ticker → CNPJ da época e âncora das ações).
- EUA: por ativo (os fatos da SEC são lidos uma vez e servem a todos os meses), em lotes por processo.
- Haircut dos EUA (decisão 19): na B3, os mesmos features pontuados de novo só entre as sobreviventes (CNPJ
  listado hoje, renomeado inclusive), refazendo percentis e pools. As features de cada nome não dependem dos
  outros, então não é preciso recalcular nada além do score.

Saída: fundamental/pools_hist/{BR,US}_{data}.csv e BR-sobrev_{data}.csv, no formato de `screens.write`.
"""
from __future__ import annotations

import copy
import csv
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import date

from ..config import REPO_ROOT
from . import history, prices, screens

OUT_DIR = REPO_ROOT / "fundamental" / "pools_hist"
SURVIVOR_STATUS = {"ativo", "renomeado"}


def _init() -> None:
    prices.use_hist()
    history.load_extra_tickers()


def _br_month(d: str) -> tuple[str, list[dict]]:
    return d, screens.run("BR", date.fromisoformat(d), hist=True)


def _us_chunk(items: list[tuple[str, list[str]]]) -> list[tuple[str, dict]]:
    from . import edgar
    out = []
    for sym, ds in items:
        try:
            fs = edgar.load(sym, max_age_h=24 * 365)
        except Exception as e:
            out += [(d, {"symbol": sym, "status": f"sem_edgar: {type(e).__name__}"}) for d in ds]
            continue
        for d in ds:
            out.append((d, screens._safe(screens.features, fs, sym, date.fromisoformat(d))))
    return out


def survivors() -> set[str]:
    with open(history.OUT_DIR / "aliases_BR.csv", encoding="utf-8") as fh:
        return {r["symbol"] for r in csv.DictReader(fh) if r["status"] in SURVIVOR_STATUS}


def months(market: str, first: str, last: str) -> list[str]:
    return sorted(p.stem.split("_")[1] for p in history.OUT_DIR.glob(f"{market}_*.csv")
                  if first <= p.stem.split("_")[1] <= last)


def run(market: str, first: str = "2012-01-01", last: str = "9999", workers: int = 8, chunk: int = 40,
        skip_done: bool = True, progress: bool = True) -> dict:
    _init()
    ds = months(market, first, last)
    if skip_done:
        ds = [d for d in ds if not (OUT_DIR / f"{market}_{d}.csv").exists()]
    t0 = time.monotonic()
    log = {}

    def done(d, rows):
        scored = screens.score(rows)
        screens.write(market, date.fromisoformat(d), scored, OUT_DIR)
        log[d] = {"emissores": len(rows), "pool_w": sum(1 for r in scored if r.get("pool_w")),
                  "pool_c": sum(1 for r in scored if r.get("pool_c"))}
        if market == "BR":
            surv = survivors()
            sub = screens.score([copy.deepcopy(r) for r in rows if r["symbol"] in surv])
            screens.write("BR-sobrev", date.fromisoformat(d), sub, OUT_DIR)
        if progress:
            print(f"  {market} {d}: {log[d]} ({time.monotonic() - t0:.0f} s)", file=sys.stderr, flush=True)

    if market == "BR":
        if ds:   # baixa/atualiza os arquivos da CVM uma vez, antes dos processos (sem downloads concorrentes)
            _br_month(ds[-1])
        with ProcessPoolExecutor(workers, initializer=_init) as ex:
            for d, rows in ex.map(_br_month, ds):
                done(d, rows)   # score() reescreve score, pools e pacotes
    else:
        uni = {d: screens.eligible("US", date.fromisoformat(d), hist=True) for d in ds}
        if progress:
            print(f"  universos lidos ({time.monotonic() - t0:.0f} s)", file=sys.stderr, flush=True)
        by_sym: dict[str, list[str]] = {}
        for d, us in uni.items():
            for u in us:
                by_sym.setdefault(u["symbol"], []).append(d)
        items = sorted(by_sym.items())
        chunks = [items[i:i + chunk] for i in range(0, len(items), chunk)]
        rows: dict[str, list[dict]] = {d: [] for d in ds}
        with ProcessPoolExecutor(workers, initializer=_init) as ex:
            for k, res in enumerate(ex.map(_us_chunk, chunks), 1):
                for d, r in res:
                    rows[d].append(r)
                if progress and k % 10 == 0:
                    print(f"  lotes {k}/{len(chunks)} ({time.monotonic() - t0:.0f} s)", file=sys.stderr, flush=True)
        for d in ds:
            sector = {u["symbol"]: u["sector"] for u in uni[d]}
            for r in rows[d]:
                r["sector"] = sector.get(r["symbol"], "")
            done(d, rows[d])
    return log
