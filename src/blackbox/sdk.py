"""Recording side: spans for runs, model calls, tool calls and steps.

Design rules:
- Recording must never break the application. Export happens on a background thread,
  every failure is swallowed and counted, and a full buffer drops spans instead of blocking.
- Nesting is automatic. The current span lives in a ContextVar, so concurrent asyncio tasks
  and threads each build their own correct tree.
- Payloads are bounded. Long strings are truncated and an optional `redact` hook runs on
  every attribute dict before it leaves the process.
"""

from __future__ import annotations

import atexit
import contextvars
import functools
import inspect
import logging
import os
import queue
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

log = logging.getLogger("blackbox")

Kind = Literal["run", "step", "llm", "tool"]

_current: contextvars.ContextVar[Span | None] = contextvars.ContextVar("blackbox_current_span", default=None)


def _new_id() -> str:
    return os.urandom(8).hex()


@dataclass
class Span:
    recorder: Recorder
    name: str
    kind: Kind
    run_id: str
    parent_id: str | None
    id: str = field(default_factory=_new_id)
    start: float = 0.0
    end: float | None = None
    status: Literal["ok", "error"] = "ok"
    attributes: dict[str, Any] = field(default_factory=dict)

    def record(self, **attributes: Any) -> None:
        """Attach data to the span: output, tokens, cost, result... Later values win."""
        self.attributes.update(attributes)

    def fail(self, error: BaseException | str) -> None:
        self.status = "error"
        self.attributes["error"] = error if isinstance(error, str) else f"{type(error).__name__}: {error}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "run_id": self.run_id,
            "parent_id": self.parent_id,
            "name": self.name,
            "kind": self.kind,
            "start": self.start,
            "end": self.end,
            "status": self.status,
            "attributes": self.recorder._clean(self.attributes),
        }


class Recorder:
    """Entry point of the SDK. One per process is typical.

    `endpoint=None` keeps spans in memory only (useful in tests: read `recorder.buffer`).
    """

    def __init__(
        self,
        endpoint: str | None = "http://localhost:7700",
        *,
        service: str = "agent",
        batch_size: int = 100,
        flush_interval_s: float = 1.0,
        max_queue: int = 10_000,
        max_field_chars: int = 8_000,
        redact: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        clock: Callable[[], float] = time.time,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.service = service
        self.endpoint = endpoint.rstrip("/") if endpoint else None
        self.batch_size = batch_size
        self.flush_interval_s = flush_interval_s
        self.max_field_chars = max_field_chars
        self.redact = redact
        self.clock = clock
        self.dropped = 0
        self.export_errors = 0
        self.buffer: list[dict[str, Any]] = []  # in-memory mode only
        self._queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=max_queue)
        self._client = httpx.Client(timeout=5.0, transport=transport) if self.endpoint else None
        self._stop = threading.Event()
        self._idle = threading.Event()
        self._idle.set()
        self._thread: threading.Thread | None = None
        if self.endpoint:
            self._thread = threading.Thread(target=self._export_loop, name="blackbox-exporter", daemon=True)
            self._thread.start()
            atexit.register(self.close)

    # ------------------------------------------------------------ public API

    @contextmanager
    def run(self, name: str, **attributes: Any) -> Iterator[Span]:
        """A top-level agent run. Nested spans inside it get its run_id automatically."""
        with self._span(name, "run", attributes) as span:
            yield span

    @contextmanager
    def step(self, name: str, **attributes: Any) -> Iterator[Span]:
        with self._span(name, "step", attributes) as span:
            yield span

    @contextmanager
    def llm(self, model: str, **attributes: Any) -> Iterator[Span]:
        """A model call. Record `output`, `input_tokens`, `output_tokens`, `cost_usd` on the span."""
        with self._span(model, "llm", {"model": model, **attributes}) as span:
            yield span

    @contextmanager
    def tool(self, name: str, **attributes: Any) -> Iterator[Span]:
        """A tool call. Pass `args=...`, record `result=...`."""
        with self._span(name, "tool", attributes) as span:
            yield span

    def traced(self, kind: Kind = "step", name: str | None = None) -> Callable:
        """Decorator for sync and async functions."""

        def decorate(func: Callable) -> Callable:
            span_name = name or func.__name__
            factory = self.run if kind == "run" else self.tool if kind == "tool" else self.step

            if inspect.iscoroutinefunction(func):

                @functools.wraps(func)
                async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                    with factory(span_name) as span:
                        result = await func(*args, **kwargs)
                        span.record(result=result)
                        return result

                return async_wrapper

            @functools.wraps(func)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                with factory(span_name) as span:
                    result = func(*args, **kwargs)
                    span.record(result=result)
                    return result

            return wrapper

        return decorate

    def flush(self, timeout_s: float = 5.0) -> bool:
        """Wait until everything queued has been sent (or given up on). True if drained."""
        if not self.endpoint:
            return True
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self._queue.empty() and self._idle.is_set():
                return True
            time.sleep(0.01)
        return False

    def close(self) -> None:
        if self._thread and self._thread.is_alive():
            self.flush()
            self._stop.set()
            self._thread.join(timeout=2)
        if self._client:
            self._client.close()

    # ------------------------------------------------------------ internals

    @contextmanager
    def _span(self, name: str, kind: Kind, attributes: dict[str, Any]) -> Iterator[Span]:
        # One rule: inside a span, you belong to its run and nest under it (a run started inside
        # another run is a sub-agent); outside any span, you start a new run as its root.
        parent = _current.get()
        if parent is None:
            run_id, parent_id = _new_id(), None
        else:
            run_id, parent_id = parent.run_id, parent.id
        span = Span(self, name, kind, run_id, parent_id, start=self.clock(), attributes=dict(attributes))
        if kind == "run" and parent_id is None:
            span.attributes.setdefault("service", self.service)
        token = _current.set(span)
        try:
            yield span
        except BaseException as exc:
            span.fail(exc)
            raise
        finally:
            _current.reset(token)
            span.end = self.clock()
            self._emit(span)

    def _clean(self, attributes: dict[str, Any]) -> dict[str, Any]:
        data = attributes
        if self.redact:
            try:
                data = self.redact(dict(data))
            except Exception:  # a broken redact hook must not break the app, nor leak data
                log.exception("blackbox: redact hook failed, dropping attributes")
                return {"redact_error": True}
        return {k: self._bound(v) for k, v in data.items()}

    def _bound(self, value: Any, depth: int = 0) -> Any:
        if isinstance(value, str):
            limit = self.max_field_chars
            return value if len(value) <= limit else value[:limit] + f"… [{len(value) - limit} chars truncated]"
        if isinstance(value, (int, float, bool)) or value is None:
            return value
        if depth > 6:
            return "[nested too deep]"
        if isinstance(value, dict):
            return {str(k): self._bound(v, depth + 1) for k, v in list(value.items())[:200]}
        if isinstance(value, (list, tuple)):
            return [self._bound(v, depth + 1) for v in list(value)[:200]]
        return self._bound(repr(value), depth + 1)

    def _emit(self, span: Span) -> None:
        try:
            data = span.to_dict()
        except Exception:  # never let a weird attribute crash the caller
            log.exception("blackbox: could not serialise span %s", span.name)
            return
        if not self.endpoint:
            self.buffer.append(data)
            return
        try:
            self._queue.put_nowait(data)
        except queue.Full:
            self.dropped += 1

    def _export_loop(self) -> None:
        while not self._stop.is_set():
            batch = self._take_batch()
            if batch:
                self._idle.clear()
                self._send(batch)
                self._idle.set()

    def _take_batch(self) -> list[dict[str, Any]]:
        batch: list[dict[str, Any]] = []
        try:
            batch.append(self._queue.get(timeout=self.flush_interval_s))
        except queue.Empty:
            return batch
        while len(batch) < self.batch_size:
            try:
                batch.append(self._queue.get_nowait())
            except queue.Empty:
                break
        return batch

    def _send(self, batch: list[dict[str, Any]]) -> None:
        assert self._client is not None and self.endpoint is not None
        for attempt in range(3):
            try:
                response = self._client.post(f"{self.endpoint}/v1/spans", json={"spans": batch})
                if response.status_code < 500:
                    if response.status_code >= 400:
                        log.warning("blackbox: collector rejected batch: %s", response.text[:200])
                        self.export_errors += 1
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.2 * 2**attempt)
        self.export_errors += 1
        self.dropped += len(batch)
