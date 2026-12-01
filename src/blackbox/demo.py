"""Simulated agents that produce realistic recordings, including the failures blackbox flags.

    blackbox-demo --post http://localhost:7700      # send to a running collector
    blackbox-demo --json web/public/demo.json       # static data for the UI demo build

The recordings go through the real SDK with a simulated clock, so three days of history are
generated in a second and every span has exactly the shape the SDK produces.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path
from typing import Any

import httpx

from blackbox.analysis import analyse_run, flag_cost_outliers, summarize
from blackbox.sdk import Recorder

PRICES = {  # USD per 1M tokens (example values)
    "claude-sonnet-5-5": (3.0, 15.0),
    "claude-haiku-5-5": (1.0, 5.0),
    "gpt-5.6-mini": (0.25, 2.0),
}


class SimClock:
    def __init__(self, start: float):
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += max(0.0, seconds)


class Sim:
    def __init__(self, rec: Recorder, clock: SimClock, rng: random.Random):
        self.rec, self.clock, self.rng = rec, clock, rng

    def wait(self, mean: float, spread: float = 0.35) -> None:
        self.clock.advance(max(0.02, self.rng.gauss(mean, mean * spread)))

    def llm(self, model: str, prompt: str, reply: str, input_tokens: int, output_tokens: int, fail: str | None = None):
        input_tokens = max(1, round(input_tokens * self.rng.uniform(0.85, 1.15)))
        output_tokens = max(1, round(output_tokens * self.rng.uniform(0.7, 1.3)))
        with self.rec.llm(model, input=[{"role": "user", "content": prompt}]) as call:
            self.wait(0.15 + output_tokens / 90)
            if fail:
                call.fail(fail)
                call.record(input_tokens=input_tokens, output_tokens=0, cost_usd=0.0)
                return None
            p_in, p_out = PRICES[model]
            cost = (input_tokens * p_in + output_tokens * p_out) / 1_000_000
            call.record(output=reply, input_tokens=input_tokens, output_tokens=output_tokens, cost_usd=round(cost, 6))
            return reply

    def tool(self, name: str, args: dict[str, Any], result: Any, seconds: float, fail: str | None = None) -> Any:
        with self.rec.tool(name, args=args) as t:
            self.wait(seconds)
            if fail:
                t.fail(fail)
                return None
            t.record(result=result)
            return result


# ---------------------------------------------------------------- scenarios

ORDERS = ["A-1042", "A-1077", "B-2213", "C-0931", "A-1188", "B-2290"]
PRODUCTS = ["noise-cancelling headphones", "standing desk", "espresso machine", "mechanical keyboard"]


def support_agent(sim: Sim, scenario: str) -> None:
    rng = sim.rng
    order = rng.choice(ORDERS)
    product = rng.choice(PRODUCTS)
    question = f"My {product} (order {order}) arrived broken. Can I get a refund?"
    with sim.rec.run("refund-request", input=question, user_tier=rng.choice(["free", "pro"])) as run:
        with sim.rec.step("triage"):
            sim.llm(
                "claude-haiku-5-5", f"Classify the intent: {question}", "intent=refund, sentiment=negative", 380, 14
            )
        with sim.rec.step("gather facts"):
            slow = scenario == "slow"
            sim.tool(
                "get_order",
                {"order_id": order},
                {
                    "order_id": order,
                    "product": product,
                    "paid_eur": rng.choice([89, 249, 399]),
                    "days_ago": rng.randint(2, 40),
                },
                9.5 if slow else 0.4,
            )
            repeats = 4 if scenario == "loop" else 1
            for _ in range(repeats):
                sim.tool(
                    "search_policy",
                    {"query": "refund damaged item"},
                    "Damaged items can be refunded within 30 days with a photo.",
                    0.6,
                )
                if repeats > 1:
                    sim.llm(
                        "claude-sonnet-5-5",
                        "Is the policy clear enough to decide?",
                        "I should double-check the refund policy.",
                        2100,
                        22,
                    )
        with sim.rec.step("decide"):
            if scenario == "retry":
                for _ in range(3):
                    sim.llm(
                        "claude-sonnet-5-5",
                        "Decide on the refund",
                        "",
                        2600,
                        0,
                        fail="429 rate_limit_error: too many requests",
                    )
                    sim.wait(1.2)
            decision = sim.llm(
                "claude-sonnet-5-5",
                "Decide on the refund using the facts and policy.",
                "Approve: damaged on arrival, within 30 days.",
                2600,
                64,
            )
            if scenario == "fail":
                sim.tool(
                    "issue_refund",
                    {"order_id": order, "amount_eur": "full"},
                    None,
                    1.1,
                    fail="PaymentProviderError: card network timeout",
                )
                run.fail("refund could not be issued: payment provider timeout")
                raise RuntimeError("payment provider timeout")
            sim.tool(
                "issue_refund",
                {"order_id": order, "amount_eur": "full"},
                {"refund_id": f"R-{rng.randint(1000, 9999)}"},
                0.8,
            )
        with sim.rec.step("reply"):
            sim.llm(
                "claude-haiku-5-5",
                f"Write a short, friendly reply. Decision: {decision}",
                "Sorry about the damage! Your refund is on its way and should arrive in 3-5 days.",
                900,
                48,
            )
        run.record(output="refund approved")


TOPICS = [
    "EU AI Act obligations for startups",
    "heat pump market in Germany",
    "LLM gateway vendors",
    "EV charging in Poland",
]


def research_agent(sim: Sim, scenario: str) -> None:
    rng = sim.rng
    topic = rng.choice(TOPICS)
    with sim.rec.run("market-brief", input=f"Write a one-page brief: {topic}") as run:
        with sim.rec.step("plan"):
            sim.llm(
                "claude-sonnet-5-5", f"Plan research for: {topic}", "1. regulation 2. market size 3. players", 700, 120
            )
        context = 1800
        bloat = scenario == "bloat"
        with sim.rec.step("research"):
            for q in ["overview", "market size 2026", "main players"]:
                sim.tool("web_search", {"query": f"{topic} {q}"}, [f"https://example.org/{q.replace(' ', '-')}"], 1.3)
                page = sim.tool("fetch_page", {"url": f"https://example.org/{q.replace(' ', '-')}"}, "…page text…", 0.9)
                context += 7000 if bloat else 900
                sim.llm(
                    "claude-sonnet-5-5",
                    f"Extract facts. Context so far: {context} tokens",
                    f"notes on {q}",
                    context,
                    260,
                )
                assert page is not None
        with sim.rec.step("write"):
            sim.llm("claude-sonnet-5-5", "Write the brief from the notes.", f"# {topic}\n…", context + 400, 900)
        run.record(output=f"brief: {topic}")


QUESTIONS = [
    "revenue by country last quarter",
    "top 10 customers by churn risk",
    "weekly active users trend",
    "average order value by channel",
]


def sql_copilot(sim: Sim, scenario: str) -> None:
    rng = sim.rng
    q = rng.choice(QUESTIONS)
    model = "claude-sonnet-5-5" if scenario == "expensive" else "gpt-5.6-mini"
    with sim.rec.run("sql-question", input=q) as run:
        sim.tool("get_schema", {"tables": ["orders", "customers", "events"]}, "orders(id, customer_id, amount, …)", 0.2)
        sql = sim.llm(
            model,
            f"Write SQL for: {q}",
            "SELECT country, SUM(amount) FROM orders …",
            16000 if scenario == "expensive" else 3200,
            180,
        )
        if scenario == "sqlfix":
            sim.tool("run_query", {"sql": sql}, None, 0.5, fail='column "country" does not exist')
            sql = sim.llm(
                model,
                "Fix the SQL. Error: column country does not exist",
                "SELECT c.country, SUM(o.amount) FROM orders o JOIN customers c …",
                3500,
                190,
            )
        rows = sim.tool("run_query", {"sql": sql}, [["DE", 182340.5], ["PL", 90211.0], ["UA", 40112.25]], 1.4)
        sim.llm(model, "Explain the result in two sentences.", "Germany leads with 58% of revenue…", 1200, 70)
        run.record(output=f"{len(rows or [])} rows")


AGENTS = [
    (support_agent, [("ok", 58), ("loop", 12), ("retry", 10), ("fail", 10), ("slow", 10)]),
    (research_agent, [("ok", 70), ("bloat", 30)]),
    (sql_copilot, [("ok", 72), ("sqlfix", 18), ("expensive", 10)]),
]


def generate(runs: int = 80, seed: int = 7, hours: float = 72) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    end = time.time()
    clock = SimClock(end - hours * 3600)
    rec = Recorder(endpoint=None, service="demo", clock=clock)
    sim = Sim(rec, clock, rng)
    for _ in range(runs):
        clock.advance(rng.uniform(0.3, 1.7) * hours * 3600 / runs)
        agent, scenarios = rng.choices(AGENTS, weights=[5, 2, 3])[0]
        names, weights = zip(*scenarios, strict=True)
        try:
            agent(sim, rng.choices(names, weights=weights)[0])
        except RuntimeError:
            pass  # a failed run is still recorded
    return rec.buffer


def to_static(spans: list[dict[str, Any]]) -> dict[str, Any]:
    by_run: dict[str, list[dict[str, Any]]] = {}
    for s in spans:
        by_run.setdefault(s["run_id"], []).append(s)
    details = {}
    summaries = []
    for rid, group in by_run.items():
        group.sort(key=lambda s: s["start"])
        details[rid] = {"run": summarize(group), "spans": group, "findings": analyse_run(group)}
        summaries.append(summarize(group))
    summaries.sort(key=lambda r: r["start"], reverse=True)
    flag_cost_outliers(summaries)
    names = sorted({r["name"] for r in summaries})
    return {"runs": summaries, "names": names, "details": details}


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate demo recordings")
    parser.add_argument("--runs", type=int, default=80)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--post", help="collector URL to send spans to, e.g. http://localhost:7700")
    parser.add_argument("--json", help="write a static demo file for the UI instead")
    args = parser.parse_args()
    spans = generate(args.runs, args.seed)
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(to_static(spans), f, separators=(",", ":"))
        print(f"wrote {args.json}: {len({s['run_id'] for s in spans})} runs, {len(spans)} spans")
    if args.post:
        with httpx.Client(timeout=10) as client:
            for i in range(0, len(spans), 500):
                client.post(f"{args.post.rstrip('/')}/v1/spans", json={"spans": spans[i : i + 500]}).raise_for_status()
        print(f"sent {len(spans)} spans to {args.post}")
    if not args.json and not args.post:
        parser.error("pass --post URL or --json FILE")


if __name__ == "__main__":
    main()
