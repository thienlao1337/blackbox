// Shapes returned by the collector API (src/blackbox/server/app.py).

export type Kind = "run" | "step" | "llm" | "tool";
export type Severity = "caution" | "warning";
export type FindingCode = "FAILED" | "RETRY STORM" | "LOOP" | "CONTEXT BLOAT" | "SLOW" | "COST";

export interface Span {
  id: string;
  run_id: string;
  parent_id: string | null;
  name: string;
  kind: Kind;
  start: number; // unix seconds
  end: number | null;
  status: "ok" | "error";
  attributes: Record<string, unknown>;
}

export interface Finding {
  code: FindingCode;
  severity: Severity;
  message: string;
  span_ids: string[];
}

/** [offset ms, duration ms, kind, failed] */
export type MinimapMark = [number, number, Kind, boolean];

export interface RunSummary {
  run_id: string;
  name: string;
  service: string | null;
  start: number;
  duration_ms: number;
  status: "ok" | "error";
  spans: number;
  llm_calls: number;
  tool_calls: number;
  errors: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  findings: { code: FindingCode; severity: Severity }[];
  minimap: MinimapMark[];
  cost_vs_median?: number;
}

export interface RunList {
  runs: RunSummary[];
  names: string[];
}

export interface RunDetail {
  run: RunSummary;
  spans: Span[];
  findings: Finding[];
}

/** Every lamp on the annunciator panel, in panel order. */
export const LAMPS: { code: FindingCode; label: string; hint: string }[] = [
  { code: "FAILED", label: "FAILED", hint: "The run ended with an error" },
  { code: "RETRY STORM", label: "RETRY STORM", hint: "Three or more model calls failed" },
  { code: "LOOP", label: "LOOP", hint: "A tool called 3+ times with identical arguments" },
  { code: "CONTEXT BLOAT", label: "CTX BLOAT", hint: "The prompt grew 4× or more, past 12k tokens" },
  { code: "SLOW", label: "SLOW", hint: "One call took over half of the run" },
  { code: "COST", label: "COST", hint: "3× the median cost of runs with the same name" },
];
