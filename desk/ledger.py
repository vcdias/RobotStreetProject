"""Ledger append-only (Rulebook v1.2, Seção 8): a única fonte de verdade do desk.

Um arquivo JSONL, uma linha por evento, escrito só pelo desk.py. Cada evento carrega `seq` e o hash do
anterior (`prev`), e o próprio `hash` é o SHA-256 do evento sem o campo `hash`. Qualquer edição à mão,
linha apagada ou reordenada quebra a cadeia, e `verify()` aponta onde.

Os eventos de um pregão de um book são gravados num único `append_batch`: ou entram todos, ou nenhum.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .config import LEDGER_DIR, LOCAL_DIR

GENESIS = "0" * 64


def default_path() -> Path:
    return Path(os.environ.get("ROBOTSTREET_LEDGER", LEDGER_DIR / "ledger.jsonl"))


def _digest(ev: dict) -> str:
    body = {k: v for k, v in ev.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


class LedgerError(RuntimeError):
    pass


class Ledger:
    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else default_path()

    # ------------------------------------------------------------------ leitura
    def read(self, verify: bool = True) -> list[dict]:
        if not self.path.exists():
            return []
        out, prev = [], GENESIS
        with open(self.path, encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                if not line.strip():
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError as e:
                    raise LedgerError(f"linha {n} ilegível: {e}") from e
                if verify:
                    if ev.get("seq") != len(out) + 1:
                        raise LedgerError(f"linha {n}: seq {ev.get('seq')} fora de ordem (esperado {len(out) + 1})")
                    if ev.get("prev") != prev:
                        raise LedgerError(f"linha {n} (seq {ev['seq']}): cadeia quebrada, prev não confere")
                    if ev.get("hash") != _digest(ev):
                        raise LedgerError(f"linha {n} (seq {ev['seq']}): hash não confere, evento alterado")
                prev = ev["hash"]
                out.append(ev)
        return out

    def verify(self) -> dict:
        try:
            evs = self.read(verify=True)
        except LedgerError as e:
            return {"ok": False, "error": str(e), "path": str(self.path)}
        return {"ok": True, "events": len(evs), "last_seq": evs[-1]["seq"] if evs else 0,
                "last_hash": evs[-1]["hash"] if evs else GENESIS, "path": str(self.path)}

    # ------------------------------------------------------------------ escrita
    @contextmanager
    def _lock(self, timeout: float = 120):
        LOCAL_DIR.mkdir(parents=True, exist_ok=True)
        lock = LOCAL_DIR / (self.path.name + ".lock")
        t0 = time.time()
        while True:
            try:
                fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                break
            except FileExistsError:
                if time.time() - lock.stat().st_mtime > 600:   # trava órfã de um processo que morreu
                    lock.unlink(missing_ok=True)
                    continue
                if time.time() - t0 > timeout:
                    raise LedgerError(f"ledger travado por outro processo ({lock})")
                time.sleep(0.5)
        try:
            yield
        finally:
            lock.unlink(missing_ok=True)

    def append_batch(self, events: list[dict], expect_last_seq: int | None = None) -> list[dict]:
        """Grava eventos em sequência. `expect_last_seq` protege contra outro processo ter escrito no meio."""
        if not events:
            return []
        with self._lock():
            existing = self.read(verify=True)
            last_seq = existing[-1]["seq"] if existing else 0
            if expect_last_seq is not None and last_seq != expect_last_seq:
                raise LedgerError(f"o ledger mudou durante o cálculo (seq {last_seq} ≠ {expect_last_seq}); rode de novo")
            prev = existing[-1]["hash"] if existing else GENESIS
            ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
            out, lines = [], []
            for e in events:
                ev = {"seq": last_seq + 1, "ts": ts, **{k: v for k, v in e.items() if k not in ("seq", "ts", "prev", "hash")},
                      "prev": prev}
                ev["hash"] = _digest(ev)
                prev, last_seq = ev["hash"], last_seq + 1
                out.append(ev)
                lines.append(json.dumps(ev, ensure_ascii=False, separators=(",", ":")))
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8", newline="\n") as f:
                f.write("\n".join(lines) + "\n")
                f.flush()
                os.fsync(f.fileno())
            return out
