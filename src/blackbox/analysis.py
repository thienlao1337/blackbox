"""What went wrong in a run, as pure functions over span dicts.

Each rule names a failure mode that agent builders actually hit, and returns the spans that
show it, so the UI can point at the evidence instead of just showing a red light.

Severity follows a cockpit annunciator panel: "caution" (amber, look at it) and
"warning" (red, something failed or money is burning).
"""

from __future__ import annotations

import json
import statistics
from collections import defaultdict
from typing import Any, TypedDict

LOOP_MIN_REPEATS = 3
RETRY_STORM_MIN_ERRORS = 3
BLOAT_MIN_RATIO = 4.0
BLOAT_MIN_TOKENS = 12_000  # absolute floor: a short first call makes any ratio look dramatic
SLOW_SHARE = 0.5
SLOW_MIN_SECONDS = 2.0
COST_OUTLIER_FACTOR = 3.0
COST_OUTLIER_MIN_PEERS = 5


class Finding(TypedDict):
    code: str
    severity: str  # caution | warning
    message: str
    span_ids: list[str]


def _duration(span: dict[str, Any]) -> float:
    return max(0.0, (span.get("end") or span["start"]) - span["start"])


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str)


def tool_loops(spans: list[dict[str, Any]]) -> list[Finding]:
    """The same tool called again and again with identical arguments: the agent isn't learning
    from the result. The most common way an agent burns money without failing."""
    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for s in spans:
        if s["kind"] == "tool":
            groups[(s["name"], _canonical(s["attributes"].get("args")))].append(s["id"])
    return [
        {
            "code": "LOOP",
            "severity": "caution",
            "message": f"`{name}` was called {len(ids)}× with identical arguments",
            "span_ids": ids,
        }
        for (name, _), ids in groups.items()
        if len(ids) >= LOOP_MIN_REPEATS
    ]


def retry_storm(spans: list[dict[str, Any]], run_failed: bool) -> list[Finding]:
    failed = [s["id"] for s in spans if s["kind"] == "llm" and s["status"] == "error"]
    if len(failed) < RETRY_STORM_MIN_ERRORS:
        return []
    return [
        {
            "code": "RETRY STORM",
            "severity": "warning" if run_failed else "caution",
            "message": f"{len(failed)} model calls failed in this run",
            "span_ids": failed,
        }
    ]


def context_bloat(spans: list[dict[str, Any]]) -> list[Finding]:
    """Prompt size growing call after call: history or tool output is piling up in the context."""
    calls = sorted(
        (s for s in spans if s["kind"] == "llm" and s["attributes"].get("input_tokens")), key=lambda s: s["start"]
    )
    if len(calls) < 2:
        return []
    first = calls[0]["attributes"]["input_tokens"]
    peak = max(calls, key=lambda s: s["attributes"]["input_tokens"])
    peak_tokens = peak["attributes"]["input_tokens"]
    if first <= 0 or peak_tokens < BLOAT_MIN_TOKENS or peak_tokens / first < BLOAT_MIN_RATIO:
        return []
    return [
        {
            "code": "CONTEXT BLOAT",
            "severity": "caution",
            "message": f"prompt grew from {first:,} to {peak_tokens:,} tokens ({peak_tokens / first:.0f}×)",
            "span_ids": [calls[0]["id"], peak["id"]],
        }
    ]


def slow_spans(spans: list[dict[str, Any]], run: dict[str, Any]) -> list[Finding]:
    total = _duration(run)
    if total <= 0:
        return []
    found: list[Finding] = []
    for s in spans:
        if s["kind"] in ("tool", "llm") and _duration(s) >= SLOW_MIN_SECONDS and _duration(s) / total >= SLOW_SHARE:
            found.append(
                {
                    "code": "SLOW",
                    "severity": "caution",
                    "message": f"`{s['name']}` took {_duration(s):.1f}s, {100 * _duration(s) / total:.0f}% of the run",
                    "span_ids": [s["id"]],
                }
            )
    return found


def failure(spans: list[dict[str, Any]], run: dict[str, Any]) -> list[Finding]:
    if run["status"] != "error":
        return []
    return [
        {
            "code": "FAILED",
            "severity": "warning",
            "message": str(run["attributes"].get("error") or "the run ended with an error"),
            "span_ids": [run["id"]],
        }
    ]


def analyse_run(spans: list[dict[str, Any]]) -> list[Finding]:
    root = root_span(spans)
    if root is None:
        return []
    failed = root["status"] == "error"
    findings = failure(spans, root) + retry_storm(spans, failed) + tool_loops(spans) + context_bloat(spans)
    findings += slow_spans(spans, root)
    order = {"warning": 0, "caution": 1}
    return sorted(findings, key=lambda f: order[f["severity"]])


def root_span(spans: list[dict[str, Any]]) -> dict[str, Any] | None:
    ids = {s["id"] for s in spans}
    roots = [s for s in spans if s["parent_id"] is None or s["parent_id"] not in ids]
    return min(roots, key=lambda s: s["start"]) if roots else None


def summarize(spans: list[dict[str, Any]]) -> dict[str, Any]:
    """One row of the run list, including a minimap of the run for the list view."""
    root = root_span(spans)
    assert root is not None
    start = root["start"]
    end = max((s.get("end") or s["start"]) for s in spans)
    llm = [s for s in spans if s["kind"] == "llm"]
    attrs = [s["attributes"] for s in llm]
    findings = analyse_run(spans)
    minimap = [
        [round((s["start"] - start) * 1000), round(_duration(s) * 1000), s["kind"], s["status"] == "error"]
        for s in sorted(spans, key=lambda s: s["start"])
        if s["id"] != root["id"]
    ][:240]
    return {
        "run_id": root["run_id"],
        "name": root["name"],
        "service": root["attributes"].get("service"),
        "start": start,
        "duration_ms": round((end - start) * 1000),
        "status": root["status"],
        "spans": len(spans),
        "llm_calls": len(llm),
        "tool_calls": sum(1 for s in spans if s["kind"] == "tool"),
        "errors": sum(1 for s in spans if s["status"] == "error"),
        "input_tokens": sum(int(a.get("input_tokens") or 0) for a in attrs),
        "output_tokens": sum(int(a.get("output_tokens") or 0) for a in attrs),
        "cost_usd": round(sum(float(a.get("cost_usd") or 0) for a in attrs), 6),
        "findings": [{"code": f["code"], "severity": f["severity"]} for f in findings],
        "minimap": minimap,
    }


def flag_cost_outliers(runs: list[dict[str, Any]]) -> None:
    """Mark runs that cost far more than their siblings (same run name). Needs enough peers to
    know what normal looks like; compares against the median, which outliers barely move."""
    by_name: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in runs:
        by_name[r["name"]].append(r)
    for peers in by_name.values():
        if len(peers) < COST_OUTLIER_MIN_PEERS:
            continue
        median = statistics.median(r["cost_usd"] for r in peers)
        if median <= 0:
            continue
        for r in peers:
            if r["cost_usd"] >= COST_OUTLIER_FACTOR * median:
                r["findings"].append({"code": "COST", "severity": "warning"})
                r["cost_vs_median"] = round(r["cost_usd"] / median, 1)
