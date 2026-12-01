"""Span storage on SQLite.

SQLite is a deliberate choice for a single-node recorder: zero setup, one file to back up,
and WAL mode handles one writer with many readers well. Ingest is idempotent (span id is the
primary key), so SDK retries after a timeout can't create duplicates.
"""

from __future__ import annotations

import json
from typing import Any

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS spans (
    id         TEXT PRIMARY KEY,
    run_id     TEXT NOT NULL,
    parent_id  TEXT,
    name       TEXT NOT NULL,
    kind       TEXT NOT NULL,
    start      REAL NOT NULL,
    end        REAL,
    status     TEXT NOT NULL,
    attributes TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS spans_run ON spans (run_id);
CREATE INDEX IF NOT EXISTS spans_roots ON spans (start) WHERE parent_id IS NULL;
"""


def _row(row: aiosqlite.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "run_id": row["run_id"],
        "parent_id": row["parent_id"],
        "name": row["name"],
        "kind": row["kind"],
        "start": row["start"],
        "end": row["end"],
        "status": row["status"],
        "attributes": json.loads(row["attributes"]),
    }


class Store:
    def __init__(self, path: str):
        self.path = path
        self.db: aiosqlite.Connection | None = None

    async def open(self) -> None:
        self.db = await aiosqlite.connect(self.path)
        self.db.row_factory = aiosqlite.Row
        await self.db.execute("PRAGMA journal_mode=WAL")
        await self.db.executescript(SCHEMA)
        await self.db.commit()

    async def close(self) -> None:
        if self.db:
            await self.db.close()

    async def insert(self, spans: list[dict[str, Any]]) -> int:
        """Insert spans; returns how many were new. Duplicates (retries) are ignored."""
        assert self.db is not None
        before = self.db.total_changes
        await self.db.executemany(
            "INSERT INTO spans (id, run_id, parent_id, name, kind, start, end, status, attributes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING",
            [
                (
                    s["id"],
                    s["run_id"],
                    s["parent_id"],
                    s["name"],
                    s["kind"],
                    s["start"],
                    s["end"],
                    s["status"],
                    json.dumps(s["attributes"]),
                )
                for s in spans
            ],
        )
        await self.db.commit()
        return self.db.total_changes - before

    async def run_spans(self, run_id: str) -> list[dict[str, Any]]:
        assert self.db is not None
        async with self.db.execute("SELECT * FROM spans WHERE run_id = ? ORDER BY start", (run_id,)) as cur:
            return [_row(r) async for r in cur]

    async def recent_run_ids(self, limit: int, name: str | None = None) -> list[str]:
        assert self.db is not None
        query = "SELECT run_id FROM spans WHERE parent_id IS NULL"
        params: list[Any] = []
        if name:
            query += " AND name = ?"
            params.append(name)
        query += " ORDER BY start DESC LIMIT ?"
        params.append(limit)
        async with self.db.execute(query, params) as cur:
            return [r["run_id"] async for r in cur]

    async def spans_for_runs(self, run_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
        assert self.db is not None
        out: dict[str, list[dict[str, Any]]] = {rid: [] for rid in run_ids}
        if not run_ids:
            return out
        marks = ",".join("?" * len(run_ids))
        async with self.db.execute(f"SELECT * FROM spans WHERE run_id IN ({marks}) ORDER BY start", run_ids) as cur:
            async for r in cur:
                out[r["run_id"]].append(_row(r))
        return out

    async def run_names(self) -> list[str]:
        assert self.db is not None
        async with self.db.execute("SELECT DISTINCT name FROM spans WHERE parent_id IS NULL ORDER BY name") as cur:
            return [r["name"] async for r in cur]
