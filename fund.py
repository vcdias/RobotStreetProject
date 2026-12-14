"""CLI do Fundamental Front v2 (separada do desk.py, que pertence ao v1.2 congelado).

Uso (Python do venv):
  fund.py spike --market US|BR|all [--as-of AAAA-MM-DD] [--out arquivo.md]
  fund.py metrics --market US|BR --symbol AAPL [--as-of AAAA-MM-DD] [--history 8]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="fund.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("spike")
    sp.add_argument("--market", choices=["US", "BR", "all"], default="all")
    sp.add_argument("--as-of", default=date.today().isoformat())
    sp.add_argument("--out")
    mt = sub.add_parser("metrics")
    mt.add_argument("--market", choices=["US", "BR"], required=True)
    mt.add_argument("--symbol", required=True)
    mt.add_argument("--as-of", default=date.today().isoformat())
    mt.add_argument("--history", type=int, default=0)
    a = ap.parse_args(argv)
    as_of = date.fromisoformat(a.as_of)

    if a.cmd == "spike":
        from desk.fundamental import spike
        parts = []
        for m in (["US", "BR"] if a.market == "all" else [a.market]):
            rows, secs = spike.run(m, as_of)
            parts.append(spike.report(m, rows, secs, as_of))
        text = "\n\n".join(parts)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as fh:
                fh.write(text + "\n")
        sys.stdout.reconfigure(encoding="utf-8")
        print(text)
        return 0

    from desk.fundamental import cvm, edgar, valuation
    fs = edgar.load(a.symbol) if a.market == "US" else cvm.load([a.symbol], as_of)[a.symbol]
    out = fs.history(as_of, a.history) if a.history else valuation.valuation(fs, a.symbol, as_of)
    print(json.dumps({"symbol": a.symbol, "name": fs.name, "data": out}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
