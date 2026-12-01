"""Failure-mode rules, run summaries and cost outliers."""

from blackbox.analysis import analyse_run, flag_cost_outliers, summarize


def span(id, kind, name, start, end, parent="root", status="ok", **attrs):
    return {
        "id": id,
        "run_id": "run1",
        "parent_id": None if id == "root" else parent,
        "name": name,
        "kind": kind,
        "start": start,
        "end": end,
        "status": status,
        "attributes": attrs,
    }


def run(*children, status="ok", end=20.0, **attrs):
    return [span("root", "run", "agent", 0.0, end, status=status, **attrs), *children]


def codes(spans):
    return [f["code"] for f in analyse_run(spans)]


def test_clean_run_has_no_findings():
    spans = run(
        span("a", "llm", "m", 1, 2, input_tokens=500, output_tokens=50),
        span("b", "tool", "search", 2, 3, args={"q": "x"}),
    )
    assert analyse_run(spans) == []


def test_loop_needs_three_identical_calls():
    same = [span(f"t{i}", "tool", "search_policy", i, i + 0.5, args={"query": "refund"}) for i in range(3)]
    finding = analyse_run(run(*same))[0]
    assert finding["code"] == "LOOP" and finding["span_ids"] == ["t0", "t1", "t2"]
    varied = [span(f"t{i}", "tool", "search_policy", i, i + 0.5, args={"query": f"refund {i}"}) for i in range(3)]
    assert "LOOP" not in codes(run(*varied))  # different arguments = the agent is exploring
    two = same[:2]
    assert "LOOP" not in codes(run(*two))


def test_argument_order_does_not_hide_a_loop():
    calls = [
        span("a", "tool", "t", 1, 2, args={"x": 1, "y": 2}),
        span("b", "tool", "t", 2, 3, args={"y": 2, "x": 1}),
        span("c", "tool", "t", 3, 4, args={"x": 1, "y": 2}),
    ]
    assert "LOOP" in codes(run(*calls))


def test_retry_storm_is_a_warning_only_when_the_run_failed():
    errors = [span(f"e{i}", "llm", "m", i, i + 1, status="error") for i in range(3)]
    caution = analyse_run(run(*errors))
    assert caution[0]["code"] == "RETRY STORM" and caution[0]["severity"] == "caution"
    warning = [f for f in analyse_run(run(*errors, status="error", error="gave up")) if f["code"] == "RETRY STORM"]
    assert warning[0]["severity"] == "warning"


def test_context_bloat_needs_growth_and_a_big_prompt():
    growing = [span(f"c{i}", "llm", "m", i, i + 1, input_tokens=t) for i, t in enumerate([2000, 6000, 15000])]
    finding = [f for f in analyse_run(run(*growing)) if f["code"] == "CONTEXT BLOAT"][0]
    assert finding["span_ids"] == ["c0", "c2"] and "8×" in finding["message"]
    small = [span(f"c{i}", "llm", "m", i, i + 1, input_tokens=t) for i, t in enumerate([300, 1200, 3000])]
    assert "CONTEXT BLOAT" not in codes(run(*small))  # 10× growth, but still a short conversation


def test_slow_span_dominating_the_run():
    spans = run(span("db", "tool", "get_order", 1, 12), end=15.0)
    finding = analyse_run(spans)[0]
    assert finding["code"] == "SLOW" and "73%" in finding["message"]
    assert analyse_run(run(span("db", "tool", "get_order", 1, 2.5), end=4.0)) == []  # 1.5 s is not slow


def test_failed_run_comes_first():
    spans = run(*[span(f"t{i}", "tool", "x", i, i + 0.1, args={}) for i in range(3)], status="error", error="boom")
    findings = analyse_run(spans)
    assert findings[0]["code"] == "FAILED" and findings[0]["message"] == "boom"


def test_summary_aggregates_and_minimap():
    spans = run(
        span("a", "llm", "m", 1, 2, input_tokens=1000, output_tokens=100, cost_usd=0.01),
        span("b", "llm", "m", 3, 4, status="error"),
        span("c", "tool", "t", 4, 5.5, args={}),
    )
    summary = summarize(spans)
    assert summary["llm_calls"] == 2 and summary["tool_calls"] == 1 and summary["errors"] == 1
    assert summary["input_tokens"] == 1000 and summary["cost_usd"] == 0.01
    assert summary["duration_ms"] == 20_000
    assert summary["minimap"][0] == [1000, 1000, "llm", False]
    assert summary["minimap"][1][3] is True  # the failed call is marked


def test_spans_arriving_without_their_parent_still_summarize():
    orphan = [span("x", "tool", "t", 1, 2, parent="not-arrived-yet")]
    assert summarize(orphan)["spans"] == 1


def test_cost_outliers_against_the_median_of_peers():
    runs = [{"name": "a", "cost_usd": c, "findings": []} for c in [0.01, 0.011, 0.009, 0.012, 0.01, 0.05]]
    flag_cost_outliers(runs)
    flagged = [r for r in runs if r["findings"]]
    assert (
        len(flagged) == 1 and flagged[0]["cost_usd"] == 0.05 and flagged[0]["cost_vs_median"] == 4.8
    )  # median is 0.0105
    few = [{"name": "b", "cost_usd": c, "findings": []} for c in [0.01, 0.5]]
    flag_cost_outliers(few)
    assert all(not r["findings"] for r in few)  # two runs are not enough to know what's normal
