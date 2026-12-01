import { memo } from "react";
import * as fmt from "../lib/format";
import type { RunSummary } from "../types";

const KIND_VAR = { run: "--ink", step: "--step", llm: "--llm", tool: "--tool" } as const;

/** The whole run squeezed into one line: one tick per span, failures in red. */
const MiniTape = memo(function MiniTape({ run }: { run: RunSummary }) {
  const total = Math.max(run.duration_ms, 1);
  return (
    <svg className="minitape" viewBox="0 0 400 16" preserveAspectRatio="none" aria-hidden="true">
      <line x1="0" y1="15.5" x2="400" y2="15.5" stroke="var(--rule)" strokeWidth="1" />
      {run.minimap.map(([offset, duration, kind, failed], i) => {
        if (kind === "step") return null;
        const x = (offset / total) * 400;
        const w = Math.max(1.5, (duration / total) * 400);
        const y = kind === "llm" ? 2 : 8;
        return <rect key={i} x={x} y={y} width={w} height={6} fill={failed ? "var(--err)" : `var(${KIND_VAR[kind]})`} />;
      })}
    </svg>
  );
});

interface Props {
  runs: RunSummary[];
  names: string[];
  name: string | null;
  onName: (name: string | null) => void;
  selected: string | null;
  onSelect: (runId: string) => void;
}

export function FlightLog({ runs, names, name, onName, selected, onSelect }: Props) {
  return (
    <section className="bay" aria-label="Flight log">
      <div className="bay-head">
        <span className="engraved">Flight log · {runs.length} runs</span>
        <div className="names" role="group" aria-label="Filter by run name">
          <button type="button" aria-pressed={name === null} onClick={() => onName(null)}>all</button>
          {names.map((n) => (
            <button key={n} type="button" aria-pressed={name === n} onClick={() => onName(n)}>{n}</button>
          ))}
        </div>
      </div>
      <div className="log">
        {runs.length === 0 && <p className="empty-log">No runs match. Clear the lamp or name filter.</p>}
        {runs.map((r) => (
          <button
            key={r.run_id}
            type="button"
            className="entry"
            aria-current={r.run_id === selected}
            onClick={() => onSelect(r.run_id)}
          >
            <span className="when">
              {fmt.clock(r.start)}
              <small>{fmt.day(r.start)}</small>
            </span>
            <span className="what">
              <span className="title">
                <span className={`status-dot ${r.status === "error" ? "error" : ""}`} aria-label={r.status} />
                <b>{r.name}</b>
                <span className="flags">
                  {r.findings.map((f) => (
                    <span key={f.code} className={`flag ${f.severity}`}>{f.code}</span>
                  ))}
                </span>
              </span>
              <MiniTape run={r} />
            </span>
            <span className="nums">
              {fmt.duration(r.duration_ms)}
              <br />
              {fmt.cost(r.cost_usd)}
            </span>
          </button>
        ))}
      </div>
    </section>
  );
}
