# blackbox

[![CI](https://github.com/thienlao1337/blackbox/actions/workflows/ci.yml/badge.svg)](https://github.com/thienlao1337/blackbox/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB) ![TypeScript](https://img.shields.io/badge/TypeScript-strict-3178C6) ![License: MIT](https://img.shields.io/badge/license-MIT-green)

**A flight recorder for LLM agents.** A tiny Python SDK records every model call, tool call and step
of an agent run; a collector stores them; a web UI replays each run on a tape, and an annunciator
panel lights up the failure modes that make agents expensive and unreliable: **tool loops, retry
storms, context bloat, slow calls, cost outliers and failures**, each pointing at the spans that
prove it.

**[Live demo with simulated recordings →](https://thienlao1337.github.io/blackbox/)**

![blackbox in dark theme: a refund agent stuck calling search_policy four times; the LOOP lamp is lit and the four calls glow on the tape](docs/screenshot-dark.png)

<details>
<summary>Light theme</summary>

![The same run in light theme](docs/screenshot-light.png)

</details>

> **How this was built:** developed with Claude Code as a coding agent; the architecture, the review of every change and the tests are my responsibility.

## Why

An agent rarely crashes. It calls the same tool four times because it doesn't trust the answer,
retries a rate-limited model until the budget is gone, or drags 20k tokens of tool output through
every call. Logs show a wall of text; what you need is the shape of the run. blackbox shows the run
as a timeline and names the problem.

## Record

```python
from blackbox import Recorder

bb = Recorder("http://localhost:7700", service="support-agent")

with bb.run("refund-request", input=question):
    with bb.llm("claude-haiku-5-5", input=messages) as call:
        reply = client.messages.create(...)
        call.record(output=reply.text, input_tokens=..., output_tokens=..., cost_usd=...)
    with bb.tool("get_order", args={"order_id": order_id}) as t:
        t.record(result=get_order(order_id))


@bb.traced(kind="tool")  # or decorate functions, sync or async
async def search_policy(query: str) -> str: ...
```

Spans nest automatically: the current span lives in a `ContextVar`, so concurrent asyncio tasks
each build their own tree. Work in a plain thread starts its own run; to nest it, run the thread
target inside `contextvars.copy_context().run(...)`.

## Run it

```bash
pip install -e ".[server]"
(cd web && npm ci && npm run build)
blackbox-server                                   # collector + UI on http://localhost:7700
blackbox-demo --post http://localhost:7700        # 80 simulated agent runs to look at
```

Or `docker build -t blackbox . && docker run -p 7700:7700 -v bb:/data blackbox`.

## What the lamps mean

| Lamp | Severity | Rule |
|---|---|---|
| FAILED | warning | the run ended with an error |
| RETRY STORM | caution, warning if the run failed | 3+ model calls failed in one run |
| LOOP | caution | the same tool called 3+ times with identical arguments (argument order doesn't matter) |
| CTX BLOAT | caution | the prompt grew 4× or more and past 12k tokens |
| SLOW | caution | one call took 2 s+ and over half of the run |
| COST | warning | 3× the median cost of runs with the same name (needs 5+ peers) |

Pressing a finding lights up its evidence on the tape and dims everything else. Pressing a lamp
in the top panel filters the flight log to runs with that problem.

## Design decisions

**Recording must never break the application.** Export runs on a background thread with a
bounded queue. A full queue drops spans and counts them instead of blocking; an unreachable
collector is retried, then given up on, without raising into the app. Tests cover a collector
that is down, a 500 followed by recovery, and a queue that never drains.

**Payloads are bounded and can be redacted before they leave the process.** Long strings are
truncated, deep structures capped, odd objects stringified. A `redact` hook runs on every
attribute dict; if the hook itself crashes, the attributes are dropped rather than sent
unredacted.

**Ingest is idempotent.** The span id is the primary key and inserts are `ON CONFLICT DO NOTHING`,
so an SDK retry after a timeout can't create duplicates. Children may arrive before their parent;
the UI attaches spans whose parent never arrived to the root instead of losing them.

**One implementation of the analysis.** Findings are computed in Python on the server; the demo
build ships data produced by the same functions. The UI only displays.

**Thresholds have floors.** Context bloat needs both a 4× ratio and 12k tokens: the first version
used a ratio alone, and normal research runs tripped it because their first call was a 700-token
plan. Cost outliers compare against the median of at least five peers, which outliers barely move.

**SQLite on purpose.** One file, zero setup, WAL for concurrent reads. Run summaries are computed
on read, which is fine for thousands of runs; the next step for scale is materialising summaries
on ingest and moving to Postgres.

## The interface

Each kind of event has its own shape, not only its own colour, so the tape reads in greyscale
too: model calls are solid blocks, tool calls are hatched, steps are brackets, the run is a rail
with end caps, failures carry red hazard hatching. The annunciator panel keeps every failure mode
in a fixed position, lit or dark. The look (graphite controls, Mulish, a dusk gradient header,
light and dark) is shared with my expense app [TripLedger](https://github.com/thienlao1337/tripledger).
Drag along the ruler to scrub: the read head lists what was in flight at that moment.
`j`/`k` move between runs.

React 19 + TypeScript (strict, `noUncheckedIndexedAccess`), no UI kit. The demo build inlines
everything into one HTML file that reads `demo.json`.

## Tests

```bash
pytest -q              # 34 tests: SDK, analysis rules, collector API, SDK → real collector
cd web && npm test     # 7 tests: tape layout, ticks, formatting
```

CI runs ruff, pytest, `tsc`, vitest and both builds, then publishes the demo to GitHub Pages.

## Layout

```
src/blackbox/
  sdk.py            Recorder: spans, nesting, background export, truncation, redaction
  analysis.py       failure-mode rules and run summaries (pure functions)
  demo.py           simulated agents with a simulated clock
  server/           FastAPI collector + SQLite store, serves the UI
web/src/
  lib/tape.ts       span tree → rows, ruler ticks, "in flight at t"
  components/       Casing, Annunciator, FlightLog, Tape, RunView
tests/              pytest suite
```

## License

MIT
