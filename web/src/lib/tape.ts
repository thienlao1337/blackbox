// Pure layout logic for the tape (timeline) view. Kept free of React so it is easy to test.

import type { Span } from "../types";

export interface Row {
  span: Span;
  depth: number;
  /** ms from the start of the run */
  offset: number;
  duration: number;
}

/**
 * Depth-first order, siblings by start time: the order a person reads a trace in.
 * Spans whose parent never arrived are attached to the root rather than dropped.
 */
export function buildRows(spans: Span[]): Row[] {
  if (spans.length === 0) return [];
  const ids = new Set(spans.map((s) => s.id));
  const roots = spans.filter((s) => s.parent_id === null || !ids.has(s.parent_id));
  roots.sort((a, b) => a.start - b.start);
  const root = roots[0]!;
  const children = new Map<string, Span[]>();
  for (const s of spans) {
    if (s === root) continue;
    const parent = s.parent_id !== null && ids.has(s.parent_id) ? s.parent_id : root.id;
    const list = children.get(parent) ?? [];
    list.push(s);
    children.set(parent, list);
  }
  for (const list of children.values()) list.sort((a, b) => a.start - b.start);

  const rows: Row[] = [];
  const t0 = root.start;
  const visit = (s: Span, depth: number) => {
    rows.push({ span: s, depth, offset: (s.start - t0) * 1000, duration: ((s.end ?? s.start) - s.start) * 1000 });
    for (const c of children.get(s.id) ?? []) visit(c, depth + 1);
  };
  visit(root, 0);
  return rows;
}

/** Tick spacing of 1, 2 or 5 × 10^n ms, giving roughly `target` ticks across the range. */
export function niceStep(rangeMs: number, target = 8): number {
  if (rangeMs <= 0) return 1;
  const raw = rangeMs / target;
  const pow = 10 ** Math.floor(Math.log10(raw));
  const unit = raw / pow;
  const nice = unit <= 1 ? 1 : unit <= 2 ? 2 : unit <= 5 ? 5 : 10;
  return nice * pow;
}

export function ticks(rangeMs: number, target = 8): number[] {
  const step = niceStep(rangeMs, target);
  const out: number[] = [];
  for (let t = 0; t <= rangeMs + 1e-9; t += step) out.push(Math.round(t * 1000) / 1000);
  return out;
}

/** Spans in flight at time `atMs` (excluding the run itself). */
export function activeAt(rows: Row[], atMs: number): Row[] {
  return rows.filter((r) => r.depth > 0 && r.offset <= atMs && atMs <= r.offset + r.duration);
}
