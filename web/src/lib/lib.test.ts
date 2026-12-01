import { describe, expect, it } from "vitest";
import type { Span } from "../types";
import { cost, duration, tick, tokens } from "./format";
import { activeAt, buildRows, niceStep, ticks } from "./tape";

const span = (id: string, parent: string | null, start: number, end: number, kind: Span["kind"] = "tool"): Span => ({
  id,
  run_id: "r",
  parent_id: parent,
  name: id,
  kind,
  start,
  end,
  status: "ok",
  attributes: {},
});

describe("buildRows", () => {
  it("orders depth-first with siblings by start time", () => {
    const rows = buildRows([
      span("late", "root", 105, 106),
      span("root", null, 100, 110, "run"),
      span("step", "root", 101, 104, "step"),
      span("inner", "step", 102, 103),
    ]);
    expect(rows.map((r) => [r.span.id, r.depth])).toEqual([
      ["root", 0],
      ["step", 1],
      ["inner", 2],
      ["late", 1],
    ]);
    expect(rows[2]).toMatchObject({ offset: 2000, duration: 1000 });
  });

  it("attaches spans whose parent never arrived to the root", () => {
    const rows = buildRows([span("root", null, 100, 110, "run"), span("orphan", "missing", 101, 102)]);
    expect(rows.map((r) => [r.span.id, r.depth])).toEqual([
      ["root", 0],
      ["orphan", 1],
    ]);
  });

  it("treats an unfinished span as zero length", () => {
    const rows = buildRows([{ ...span("root", null, 100, 100, "run"), end: null }]);
    expect(rows[0]!.duration).toBe(0);
  });

  it("returns nothing for no spans", () => {
    expect(buildRows([])).toEqual([]);
  });
});

describe("ticks", () => {
  it("uses 1-2-5 steps", () => {
    expect(niceStep(10_000)).toBe(2000);
    expect(niceStep(7_000)).toBe(1000);
    expect(niceStep(300)).toBe(50);
    expect(ticks(10_000)).toEqual([0, 2000, 4000, 6000, 8000, 10000]);
  });

  it("finds the spans in flight at a moment", () => {
    const rows = buildRows([span("root", null, 0, 10, "run"), span("a", "root", 1, 3), span("b", "root", 2, 5)]);
    expect(activeAt(rows, 2500).map((r) => r.span.id)).toEqual(["a", "b"]);
    expect(activeAt(rows, 4000).map((r) => r.span.id)).toEqual(["b"]);
  });
});

describe("format", () => {
  it("formats durations, costs and tokens", () => {
    expect(duration(840)).toBe("840 ms");
    expect(duration(3421)).toBe("3.42 s");
    expect(duration(125_000)).toBe("2 m 05 s");
    expect(cost(0)).toBe("$0");
    expect(cost(0.00002)).toBe("<$0.0001");
    expect(cost(0.0123)).toBe("$0.0123");
    expect(tokens(950)).toBe("950");
    expect(tokens(12_400)).toBe("12.4k");
    expect(tick(4000, 2000)).toBe("4s");
    expect(tick(250, 50)).toBe("250ms");
  });
});
