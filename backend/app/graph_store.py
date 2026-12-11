"""Thin wrapper around an embedded Relate database.

Relate connections are bound to the thread that opened them
(relate.threadsafety == 1), so every statement is executed on a single
dedicated worker thread. FastAPI's request threads submit work to it.
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

import relate

log = logging.getLogger("formulagraph.relate")

SCHEMA = [
    "CREATE INDEX cell_id IF NOT EXISTS FOR (c:Cell) ON (c.id)",
    "CREATE INDEX cell_wb IF NOT EXISTS FOR (c:Cell) ON (c.wb)",
    "CREATE INDEX sheet_id IF NOT EXISTS FOR (s:Sheet) ON (s.id)",
    "CREATE INDEX workbook_id IF NOT EXISTS FOR (w:Workbook) ON (w.id)",
    "CREATE INDEX formula_id IF NOT EXISTS FOR (f:Formula) ON (f.id)",
    "CREATE INDEX range_id IF NOT EXISTS FOR (r:Range) ON (r.id)",
    "CREATE INDEX risk_wb IF NOT EXISTS FOR (r:Risk) ON (r.wb)",
]


class QueryLog(list):
    """Collects the Cypher statements behind an answer, shown in the UI."""

    def add(self, cypher: str, note: str | None = None) -> None:
        text = " ".join(line.strip() for line in cypher.strip().splitlines())
        entry = {"cypher": text, "note": note}
        if entry not in self:
            self.append(entry)


class GraphStore:
    def __init__(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._ex = ThreadPoolExecutor(max_workers=1, thread_name_prefix="relate")
        self._conn = None
        self._ex.submit(self._open, path).result()

    def _open(self, path: str) -> None:
        self._conn = relate.connect(path)
        for stmt in SCHEMA:
            self._conn.execute(stmt)

    # ------------------------------------------------------------------ API
    def run(self, cypher: str, params: dict | None = None, qlog: QueryLog | None = None,
            note: str | None = None) -> list[dict[str, Any]]:
        if qlog is not None:
            qlog.add(cypher, note)
        return self._ex.submit(self._run, cypher, params or {}).result()

    def transaction(self, fn: Callable[[Callable[[str, dict | None], list]], Any]) -> Any:
        """Run fn(execute) atomically on the worker thread."""
        return self._ex.submit(self._tx, fn).result()

    def close(self) -> None:
        def _close():
            if self._conn is not None:
                self._conn.close()
                self._conn = None

        self._ex.submit(_close).result()
        self._ex.shutdown(wait=True)

    # ------------------------------------------------------------ worker side
    def _run(self, cypher: str, params: dict) -> list[dict[str, Any]]:
        t = time.perf_counter()
        cur = self._conn.execute(cypher, params)
        rows = [r.data() for r in cur.fetchall()]
        ms = (time.perf_counter() - t) * 1000
        if ms > 500:
            log.info("slow query %.0f ms: %s", ms, cypher[:120])
        return rows

    def _tx(self, fn):
        conn = self._conn
        conn.autocommit = False
        try:
            def execute(cypher: str, params: dict | None = None):
                return [r.data() for r in conn.execute(cypher, params or {}).fetchall()]

            out = fn(execute)
            conn.commit()
            return out
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.autocommit = True
