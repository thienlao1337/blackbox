"""The recording SDK: nesting, errors, concurrency, payload limits, and never breaking the host app."""

import asyncio
import json
import threading

import httpx
import pytest

from blackbox import Recorder


class Clock:
    def __init__(self) -> None:
        self.t = 1_000.0

    def __call__(self) -> float:
        self.t += 0.5
        return self.t


def by_name(rec: Recorder) -> dict[str, dict]:
    return {s["name"]: s for s in rec.buffer}


def test_spans_nest_under_the_current_run():
    rec = Recorder(endpoint=None, service="support", clock=Clock())
    with rec.run("refund") as run:
        with rec.step("decide"):
            with rec.llm("claude-haiku-5-5") as call:
                call.record(output="approve", input_tokens=100, output_tokens=5, cost_usd=0.0001)
            with rec.tool("issue_refund", args={"order": "A-1"}) as t:
                t.record(result={"ok": True})
    s = by_name(rec)
    assert {x["run_id"] for x in rec.buffer} == {run.run_id}
    assert s["refund"]["parent_id"] is None and s["refund"]["attributes"]["service"] == "support"
    assert s["decide"]["parent_id"] == s["refund"]["id"]
    assert s["claude-haiku-5-5"]["parent_id"] == s["decide"]["id"]
    assert s["claude-haiku-5-5"]["attributes"]["model"] == "claude-haiku-5-5"
    assert s["issue_refund"]["attributes"] == {"args": {"order": "A-1"}, "result": {"ok": True}}
    assert all(x["end"] >= x["start"] for x in rec.buffer)
    # children are emitted before their parent (they finish first)
    assert [x["name"] for x in rec.buffer][-1] == "refund"


def test_separate_runs_get_separate_ids_and_a_nested_run_is_a_sub_agent():
    rec = Recorder(endpoint=None)
    with rec.run("first"):
        with rec.run("sub-agent"):
            pass
    with rec.run("second"):
        pass
    s = by_name(rec)
    assert s["sub-agent"]["run_id"] == s["first"]["run_id"]
    assert s["sub-agent"]["parent_id"] == s["first"]["id"]
    assert s["second"]["run_id"] != s["first"]["run_id"]


def test_exceptions_mark_the_span_and_still_propagate():
    rec = Recorder(endpoint=None)
    with pytest.raises(ValueError):
        with rec.run("refund"):
            with rec.tool("issue_refund"):
                raise ValueError("card declined")
    s = by_name(rec)
    assert s["issue_refund"]["status"] == "error"
    assert s["issue_refund"]["attributes"]["error"] == "ValueError: card declined"
    assert s["refund"]["status"] == "error"


async def test_concurrent_tasks_build_their_own_trees():
    rec = Recorder(endpoint=None)

    async def agent(name: str):
        with rec.run(name):
            for i in range(3):
                with rec.tool(f"{name}-tool-{i}"):
                    await asyncio.sleep(0.001)

    await asyncio.gather(agent("a"), agent("b"))
    runs = {s["name"]: s for s in rec.buffer if s["kind"] == "run"}
    for span in rec.buffer:
        if span["kind"] == "tool":
            owner = runs[span["name"].split("-")[0]]
            assert span["run_id"] == owner["run_id"] and span["parent_id"] == owner["id"]


def test_threads_do_not_inherit_the_current_span():
    # threading.Thread starts with an empty context, so work in a plain thread becomes its own
    # run. To nest it, run the target inside contextvars.copy_context() (documented in README).
    rec = Recorder(endpoint=None)

    def work():
        with rec.tool("background"):
            pass

    with rec.run("main"):
        worker = threading.Thread(target=work)
        worker.start()
        worker.join()
    s = by_name(rec)
    assert s["background"]["parent_id"] is None
    assert s["background"]["run_id"] != s["main"]["run_id"]


def test_copied_context_nests_thread_work_under_the_run():
    import contextvars

    rec = Recorder(endpoint=None)

    def work():
        with rec.tool("background"):
            pass

    with rec.run("main"):
        ctx = contextvars.copy_context()
        worker = threading.Thread(target=ctx.run, args=(work,))
        worker.start()
        worker.join()
    s = by_name(rec)
    assert s["background"]["parent_id"] == s["main"]["id"]


async def test_decorator_works_for_sync_and_async_functions():
    rec = Recorder(endpoint=None)

    @rec.traced(kind="tool")
    def lookup(order_id: str) -> dict:
        return {"order": order_id}

    @rec.traced(kind="tool", name="fetch")
    async def fetch(url: str) -> str:
        await asyncio.sleep(0)
        return "<html>"

    with rec.run("agent"):
        assert lookup("A-1") == {"order": "A-1"}
        assert await fetch("https://example.org") == "<html>"
    s = by_name(rec)
    assert s["lookup"]["attributes"]["result"] == {"order": "A-1"}
    assert s["fetch"]["kind"] == "tool" and s["fetch"]["parent_id"] == s["agent"]["id"]


def test_long_values_are_truncated_and_odd_objects_stringified():
    rec = Recorder(endpoint=None, max_field_chars=10)
    with rec.run("r") as run:
        run.record(prompt="x" * 50, obj=object(), nested={"deep": ["y" * 20]})
    attrs = rec.buffer[0]["attributes"]
    assert attrs["prompt"] == "x" * 10 + "… [40 chars truncated]"
    assert attrs["obj"].startswith("<object ob")  # repr, then truncated like any string
    assert attrs["nested"]["deep"][0].startswith("y" * 10)
    json.dumps(rec.buffer)  # everything is JSON-serialisable


def test_redact_hook_runs_and_a_broken_hook_drops_the_data():
    def redact(attrs: dict) -> dict:
        if "email" in attrs:
            attrs["email"] = "***"
        return attrs

    rec = Recorder(endpoint=None, redact=redact)
    with rec.run("r") as run:
        run.record(email="ivan@example.org", amount=5)
    assert rec.buffer[0]["attributes"]["email"] == "***"

    def broken(_attrs: dict) -> dict:
        raise RuntimeError("bug in redaction")

    rec2 = Recorder(endpoint=None, redact=broken)
    with rec2.run("r") as run:
        run.record(secret="sk-123")
    assert rec2.buffer[0]["attributes"] == {"redact_error": True}  # fail closed: nothing leaks


def test_exporter_batches_and_retries_server_errors():
    calls: list[int] = []
    responses = iter([500, 202, 202, 202])

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(len(json.loads(request.content)["spans"]))
        return httpx.Response(next(responses), json={"accepted": 1})

    rec = Recorder("http://collector", transport=httpx.MockTransport(handler), flush_interval_s=0.05)
    with rec.run("r"):
        with rec.tool("t"):
            pass
    assert rec.flush()
    rec.close()
    assert sum(calls[1:]) == 2  # first attempt failed with 500, the retry delivered both spans
    assert rec.export_errors == 0 and rec.dropped == 0


def test_an_unreachable_collector_never_raises_into_the_app():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("collector down")

    rec = Recorder("http://collector", transport=httpx.MockTransport(handler), flush_interval_s=0.01)
    with rec.run("r"):
        pass
    assert rec.flush(timeout_s=10)
    rec.close()
    assert rec.dropped == 1 and rec.export_errors == 1


def test_full_queue_drops_instead_of_blocking():
    class StuckExporter(Recorder):
        def _export_loop(self) -> None:  # never consumes the queue
            self._stop.wait()

    rec = StuckExporter("http://collector", transport=httpx.MockTransport(lambda r: httpx.Response(202)), max_queue=2)
    for i in range(5):
        with rec.tool(f"t{i}"):
            pass
    assert rec.dropped == 3
    while not rec._queue.empty():
        rec._queue.get_nowait()
    rec.close()
