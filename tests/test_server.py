"""Collector API, and the SDK talking to a real running collector."""

import socket
import threading
import time

import httpx
import pytest
import uvicorn

from blackbox import Recorder
from blackbox.server.app import create_app


def sp(id, run_id="r1", parent=None, kind="tool", start=100.0, end=101.0, name=None, **attrs):
    return {
        "id": id,
        "run_id": run_id,
        "parent_id": parent,
        "name": name or id,
        "kind": kind,
        "start": start,
        "end": end,
        "status": "ok",
        "attributes": attrs,
    }


@pytest.fixture
async def client(tmp_path):
    app = create_app(str(tmp_path / "test.db"))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://bb") as c:
            yield c


async def test_ingest_is_idempotent(client):
    batch = {"spans": [sp("root", kind="run"), sp("child", parent="root")]}
    first = await client.post("/v1/spans", json=batch)
    again = await client.post("/v1/spans", json=batch)  # an SDK retry after a timeout
    assert first.status_code == 202 and first.json() == {"accepted": 2, "duplicates": 0}
    assert again.json() == {"accepted": 0, "duplicates": 2}
    detail = (await client.get("/v1/runs/r1")).json()
    assert len(detail["spans"]) == 2


async def test_children_may_arrive_before_their_parent(client):
    await client.post("/v1/spans", json={"spans": [sp("child", parent="root")]})
    await client.post("/v1/spans", json={"spans": [sp("root", kind="run", start=99.0, end=102.0)]})
    run = (await client.get("/v1/runs/r1")).json()["run"]
    assert run["name"] == "root" and run["spans"] == 2 and run["duration_ms"] == 3000


@pytest.mark.parametrize(
    "bad",
    [
        sp("x", end=50.0),  # ends before it starts
        {**sp("x"), "kind": "database"},  # unknown kind
        {**sp("x"), "id": "has spaces"},  # ids are restricted
        sp("x", blob="y" * 300_000),  # attributes too large
    ],
)
async def test_invalid_spans_are_rejected(client, bad):
    assert (await client.post("/v1/spans", json={"spans": [bad]})).status_code == 422


async def test_empty_and_oversized_batches_are_rejected(client):
    assert (await client.post("/v1/spans", json={"spans": []})).status_code == 422
    many = {"spans": [sp(f"s{i}") for i in range(1001)]}
    assert (await client.post("/v1/spans", json=many)).status_code == 422


async def test_run_list_has_summaries_findings_and_names(client):
    spans = [sp("root", kind="run", start=100, end=120, run_id="r1")]
    spans += [
        sp(f"t{i}", parent="root", run_id="r1", start=101 + i, end=101.5 + i, name="search", args={"q": "same"})
        for i in range(3)
    ]
    spans += [sp("root2", kind="run", run_id="r2", start=200, end=201)]
    await client.post("/v1/spans", json={"spans": spans})
    body = (await client.get("/v1/runs")).json()
    assert [r["run_id"] for r in body["runs"]] == ["r2", "r1"]  # newest first
    assert body["names"] == ["root", "root2"]
    r1 = body["runs"][1]
    assert r1["tool_calls"] == 3 and {"code": "LOOP", "severity": "caution"} in r1["findings"]
    filtered = (await client.get("/v1/runs", params={"name": "root2"})).json()["runs"]
    assert [r["run_id"] for r in filtered] == ["r2"]


async def test_unknown_run_is_404(client):
    assert (await client.get("/v1/runs/nope")).status_code == 404


def test_sdk_to_a_real_collector(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(str(tmp_path / "e2e.db")), port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    try:
        rec = Recorder(f"http://127.0.0.1:{port}", service="e2e", flush_interval_s=0.05)
        with rec.run("checkout") as run:
            with rec.llm("claude-haiku-5-5") as call:
                call.record(input_tokens=120, output_tokens=8, cost_usd=0.0002)
            with rec.tool("charge", args={"eur": 10}):
                pass
        assert rec.flush()
        rec.close()
        detail = httpx.get(f"http://127.0.0.1:{port}/v1/runs/{run.run_id}").json()
        assert detail["run"]["llm_calls"] == 1 and detail["run"]["cost_usd"] == 0.0002
        assert {s["name"] for s in detail["spans"]} == {"checkout", "claude-haiku-5-5", "charge"}
    finally:
        server.should_exit = True
        thread.join(timeout=5)
