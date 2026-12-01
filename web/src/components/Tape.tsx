import { useMemo, useRef, useState, type PointerEvent } from "react";
import * as fmt from "../lib/format";
import { activeAt, niceStep, type Row } from "../lib/tape";

const ZOOMS = [1, 2, 4, 8, 16];
const TAG = { run: "RUN", step: "STEP", llm: "LLM", tool: "TOOL" } as const;

interface Props {
  rows: Row[];
  totalMs: number;
  selected: string | null;
  evidence: Set<string>;
  onSelect: (spanId: string) => void;
}

/** The run as a multitrack recording: one lane per span, a ruler, and a playhead to scrub. */
export function Tape({ rows, totalMs, selected, evidence, onSelect }: Props) {
  const [zoom, setZoom] = useState(1);
  const [playhead, setPlayhead] = useState<number | null>(null);
  const inner = useRef<HTMLDivElement>(null);
  const total = Math.max(totalMs, 1);
  const step = niceStep(total / zoom, 7);
  const rulerTicks = useMemo(() => {
    const out: number[] = [];
    for (let t = 0; t <= total + 1e-9; t += step) out.push(t);
    return out;
  }, [total, step]);
  const pct = (ms: number) => `${(ms / total) * 100}%`;
  const hasEvidence = evidence.size > 0;
  const inFlight = playhead === null ? [] : activeAt(rows, playhead);

  const scrub = (e: PointerEvent<HTMLDivElement>) => {
    const rect = inner.current?.getBoundingClientRect();
    if (!rect) return;
    const x = Math.min(Math.max(e.clientX - rect.left, 0), rect.width);
    setPlayhead((x / rect.width) * total);
  };

  return (
    <div>
      <div className="tape-head">
        <span className="engraved">Tape · {rows.length - 1} events</span>
        <span className="legend">
          <span><span className="kind-tag k-llm">LLM</span> model call</span>
          <span><span className="kind-tag k-tool">TOOL</span> tool call</span>
          <span><span className="kind-tag k-step">STEP</span> agent step</span>
        </span>
        <div className="zoom" role="group" aria-label="Zoom">
          <button type="button" aria-label="Zoom out" disabled={zoom === ZOOMS[0]} onClick={() => setZoom(ZOOMS[ZOOMS.indexOf(zoom) - 1]!)}>−</button>
          <span>×{zoom}</span>
          <button type="button" aria-label="Zoom in" disabled={zoom === ZOOMS[ZOOMS.length - 1]} onClick={() => setZoom(ZOOMS[ZOOMS.indexOf(zoom) + 1]!)}>+</button>
        </div>
      </div>
      <div className="readhead" aria-live="polite">
        {playhead === null ? (
          <span>Drag along the ruler to scrub through the run.</span>
        ) : (
          <>
            <b>T+{fmt.duration(playhead)}</b>
            <span>{inFlight.length ? `in flight: ${inFlight.map((r) => r.span.name).join(", ")}` : "nothing in flight"}</span>
          </>
        )}
      </div>
      <div className="tape">
        <div className="labels">
          <div className="ruler-pad" />
          {rows.map((r) => (
            <button
              key={r.span.id}
              type="button"
              className={`label ${selected === r.span.id ? "selected" : ""} ${hasEvidence && !evidence.has(r.span.id) ? "dim" : ""}`}
              style={{ paddingLeft: 8 + r.depth * 12 }}
              onClick={() => onSelect(r.span.id)}
            >
              <span className={`kind-tag k-${r.span.kind}`}>{TAG[r.span.kind]}</span>
              <span className="nm">{r.span.name}</span>
            </button>
          ))}
        </div>
        <div className="tracks">
          <div className="tracks-in" ref={inner} style={{ width: `${zoom * 100}%` }}>
            <div
              className="ruler"
              onPointerDown={(e) => {
                e.currentTarget.setPointerCapture(e.pointerId);
                scrub(e);
              }}
              onPointerMove={(e) => {
                if (e.buttons) scrub(e);
              }}
            >
              {rulerTicks.map((t) => (
                <span key={t} className="t" style={{ left: pct(t) }}>{fmt.tick(t, step)}</span>
              ))}
            </div>
            <div className="lanes" style={{ backgroundSize: `${(step / total) * 100}% 100%` }}>
              {rows.map((r) => {
                const cls = [
                  "bar",
                  `k-${r.span.kind}`,
                  r.span.status === "error" ? "error" : "",
                  selected === r.span.id ? "selected" : "",
                  evidence.has(r.span.id) ? "evidence" : hasEvidence ? "dim" : "",
                ].join(" ");
                return (
                  <div className="lane" key={r.span.id}>
                    <button
                      type="button"
                      className={cls}
                      style={{ left: pct(r.offset), width: pct(r.duration) }}
                      title={`${r.span.name} · ${fmt.duration(r.duration)}`}
                      aria-label={`${r.span.kind} ${r.span.name}, ${fmt.duration(r.duration)}`}
                      onClick={() => onSelect(r.span.id)}
                    />
                  </div>
                );
              })}
            </div>
            {playhead !== null && <div className="playhead" style={{ left: pct(playhead) }} />}
          </div>
        </div>
      </div>
    </div>
  );
}
