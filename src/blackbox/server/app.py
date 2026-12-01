"""Collector API and the web UI."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator, model_validator

from blackbox.analysis import analyse_run, flag_cost_outliers, root_span, summarize
from blackbox.server.store import Store

MAX_BATCH = 1_000
MAX_ATTRIBUTES_BYTES = 256 * 1024
Id = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_\-]+$")]


class SpanIn(BaseModel):
    id: Id
    run_id: Id
    parent_id: Id | None = None
    name: str = Field(min_length=1, max_length=200)
    kind: Literal["run", "step", "llm", "tool"]
    start: float = Field(gt=0)
    end: float | None = None
    status: Literal["ok", "error"] = "ok"
    attributes: dict[str, Any] = {}

    @field_validator("attributes")
    @classmethod
    def _bounded(cls, value: dict[str, Any]) -> dict[str, Any]:
        if len(json.dumps(value, default=str)) > MAX_ATTRIBUTES_BYTES:
            raise ValueError(f"attributes larger than {MAX_ATTRIBUTES_BYTES // 1024} KB")
        return value

    @model_validator(mode="after")
    def _ends_after_start(self) -> SpanIn:
        if self.end is not None and self.end < self.start:
            raise ValueError("end is before start")
        return self


class Batch(BaseModel):
    spans: list[SpanIn] = Field(min_length=1, max_length=MAX_BATCH)


def create_app(db_path: str = "blackbox.db", static_dir: str | Path | None = None) -> FastAPI:
    store = Store(db_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await store.open()
        app.state.store = store
        yield
        await store.close()

    app = FastAPI(title="blackbox", version="0.1.0", lifespan=lifespan)

    @app.post("/v1/spans", status_code=202)
    async def ingest(batch: Batch) -> dict[str, int]:
        spans = [s.model_dump() for s in batch.spans]
        new = await store.insert(spans)
        return {"accepted": new, "duplicates": len(spans) - new}

    @app.get("/v1/runs")
    async def runs(limit: int = Query(100, ge=1, le=1000), name: str | None = None) -> dict[str, Any]:
        run_ids = await store.recent_run_ids(limit, name)
        grouped = await store.spans_for_runs(run_ids)
        summaries = [summarize(grouped[rid]) for rid in run_ids if grouped[rid]]
        flag_cost_outliers(summaries)
        return {"runs": summaries, "names": await store.run_names()}

    @app.get("/v1/runs/{run_id}")
    async def run_detail(run_id: str) -> dict[str, Any]:
        spans = await store.run_spans(run_id)
        if not spans or root_span(spans) is None:
            raise HTTPException(404, f"run {run_id} not found")
        return {"run": summarize(spans), "spans": spans, "findings": analyse_run(spans)}

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    if static_dir and Path(static_dir).is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="ui")

    return app
