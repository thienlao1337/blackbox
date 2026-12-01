"""The demo generator: realistic shapes, every lamp represented, and the CLI writes its file."""

import json
import sys

from blackbox import demo


def test_generated_runs_exercise_the_failure_modes():
    data = demo.to_static(demo.generate(runs=80, seed=7))
    codes = {f["code"] for r in data["runs"] for f in r["findings"]}
    assert {"FAILED", "RETRY STORM", "LOOP", "CONTEXT BLOAT", "SLOW", "COST"} <= codes
    assert len(data["runs"]) == 80 and set(data["details"]) == {r["run_id"] for r in data["runs"]}


def test_cli_creates_missing_directories(tmp_path, monkeypatch):
    target = tmp_path / "web" / "public" / "demo.json"  # like a fresh clone: web/public doesn't exist
    monkeypatch.setattr(sys, "argv", ["blackbox-demo", "--runs", "5", "--json", str(target)])
    demo.main()
    assert len(json.loads(target.read_text())["runs"]) == 5
