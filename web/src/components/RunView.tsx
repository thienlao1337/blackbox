import { useMemo, useState } from "react";
import * as fmt from "../lib/format";
import { buildRows } from "../lib/tape";
import type { FindingCode, RunDetail, RunSummary, Severity, Span } from "../types";
import { Annunciator } from "./Annunciator";
import { Tape } from "./Tape";

function Readout({ label, value, unit, error }: { label: string; value: string; unit?: string; error?: boolean }) {
  return (
    <div className="readout">
      <div className="engraved">{label}</div>
      <div className={`v ${error ? "err" : ""}`}>
        {value}
        {unit && <small>{unit}</small>}
      </div>
    </div>
  );
}

function Payload({ title, value, error }: { title: string; value: unknown; error?: boolean }) {
  if (value === undefined || value === null || value === "") return null;
  return (
    <div className={`payload ${error ? "error" : ""}`}>
      <span className="engraved">{title}</span>
      <pre>{fmt.pretty(value)}</pre>
    </div>
  );
}

function Inspector({ span, runStart }: { span: Span; runStart: number }) {
  const a = span.attributes;
  const dur = ((span.end ?? span.start) - span.start) * 1000;
  const inTok = Number(a.input_tokens ?? 0);
  const outTok = Number(a.output_tokens ?? 0);
  const skip = new Set(["input", "output", "args", "result", "error", "model", "input_tokens", "output_tokens", "cost_usd", "service"]);
  const extra = Object.fromEntries(Object.entries(a).filter(([k]) => !skip.has(k)));
  return (
    <div className="inspector">
      <div className="spec">
        <span className={`kind-tag k-${span.kind}`} style={{ justifySelf: "start" }}>{span.kind.toUpperCase()}</span>
        <h2>{span.name}</h2>
        <dl>
          <dt>status</dt>
          <dd style={{ color: span.status === "error" ? "var(--err)" : "var(--ok)" }}>{span.status}</dd>
          <dt>starts at</dt>
          <dd>T+{fmt.duration((span.start - runStart) * 1000)}</dd>
          <dt>duration</dt>
          <dd>{fmt.duration(dur)}</dd>
          {span.kind === "llm" && (
            <>
              <dt>tokens in / out</dt>
              <dd>{fmt.tokens(inTok)} / {fmt.tokens(outTok)}</dd>
              <dt>cost</dt>
              <dd>{fmt.cost(Number(a.cost_usd ?? 0))}</dd>
            </>
          )}
        </dl>
        {span.kind === "llm" && inTok + outTok > 0 && (
          <div className="tokbar" title="input vs output tokens">
            <span className="in" style={{ width: `${(inTok / (inTok + outTok)) * 100}%` }} />
            <span className="out" style={{ width: `${(outTok / (inTok + outTok)) * 100}%` }} />
          </div>
        )}
      </div>
      <div className="payloads">
        <Payload title="Error" value={a.error} error />
        <Payload title={span.kind === "tool" ? "Arguments" : "Input"} value={a.args ?? a.input} />
        <Payload title={span.kind === "tool" ? "Result" : "Output"} value={a.result ?? a.output} />
        {Object.keys(extra).length > 0 && <Payload title="Attributes" value={extra} />}
      </div>
    </div>
  );
}

/**
 * `listed` is the same run as it appears in the run list, where it was compared with its peers
 * (cost outliers need the other runs). The detail endpoint only looks at this one run.
 */
export function RunView({ detail, listed }: { detail: RunDetail; listed?: RunSummary }) {
  const { spans, findings } = detail;
  const run = listed ? { ...detail.run, findings: listed.findings, cost_vs_median: listed.cost_vs_median } : detail.run;
  const rows = useMemo(() => buildRows(spans), [spans]);
  const root = rows[0]?.span;
  const [selectedSpan, setSelectedSpan] = useState<string | null>(null);
  const [activeFinding, setActiveFinding] = useState<FindingCode | null>(null);

  const lit = useMemo(() => {
    const m = new Map<FindingCode, { severity: Severity }>();
    for (const f of findings) m.set(f.code, { severity: f.severity });
    for (const f of run.findings) if (!m.has(f.code)) m.set(f.code, { severity: f.severity });
    return m;
  }, [findings, run.findings]);

  const evidence = useMemo(() => {
    const f = findings.find((x) => x.code === activeFinding);
    return new Set(f?.span_ids ?? []);
  }, [findings, activeFinding]);

  const selected = spans.find((s) => s.id === selectedSpan) ?? null;
  const toggleFinding = (code: FindingCode) => setActiveFinding((cur) => (cur === code ? null : code));

  return (
    <section className="bay" aria-label={`Run ${run.name}`}>
      <div className="runhead">
        <span className="engraved">Run · {fmt.day(run.start)} {fmt.clock(run.start)}</span>
        <h1>{run.name}</h1>
        <div className="meta">
          <span>id {run.run_id}</span>
          {run.service && <span>service {run.service}</span>}
          <span>{run.spans} spans</span>
        </div>
      </div>
      <div className="readouts">
        <Readout label="Duration" value={fmt.duration(run.duration_ms)} />
        <Readout label="Model calls" value={String(run.llm_calls)} unit={run.errors ? `${run.errors} err` : undefined} error={run.errors > 0} />
        <Readout label="Tool calls" value={String(run.tool_calls)} />
        <Readout label="Tokens in" value={fmt.tokens(run.input_tokens)} />
        <Readout label="Tokens out" value={fmt.tokens(run.output_tokens)} />
        <Readout label={run.cost_vs_median ? "Cost · vs median" : "Cost"} value={fmt.cost(run.cost_usd)} unit={run.cost_vs_median ? `${run.cost_vs_median}×` : undefined} error={!!run.cost_vs_median} />
      </div>
      <div className="run-ann">
        <Annunciator label="Findings for this run" lit={lit} active={activeFinding} onPress={toggleFinding} />
        {findings.length > 0 ? (
          <div className="findings">
            {findings.map((f) => (
              <button key={f.code} type="button" className="finding" aria-pressed={activeFinding === f.code} onClick={() => toggleFinding(f.code)}>
                <span className={`flag ${f.severity}`}>{f.code}</span>
                <span className="msg" dangerouslySetInnerHTML={{ __html: escapeWithCode(f.message) }} />
              </button>
            ))}
            <span className="keys">Press a finding to light up its evidence on the tape.</span>
          </div>
        ) : (
          <span className="keys">All lamps dark: nothing unusual in this run.</span>
        )}
      </div>
      <Tape rows={rows} totalMs={run.duration_ms} selected={selectedSpan} evidence={evidence} onSelect={setSelectedSpan} />
      {selected && root ? (
        <Inspector span={selected} runStart={root.start} />
      ) : (
        <p className="hint">Select an event on the tape to see its input, output, tokens and cost.</p>
      )}
    </section>
  );
}

/** Messages use `backticks` for names; render those as code, escape everything else. */
function escapeWithCode(text: string): string {
  const esc = text.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);
  return esc.replace(/`([^`]+)`/g, "<code>$1</code>");
}
