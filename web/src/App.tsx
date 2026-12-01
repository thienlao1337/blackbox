import { useCallback, useEffect, useMemo, useState } from "react";
import { Annunciator } from "./components/Annunciator";
import { Casing } from "./components/Casing";
import { FlightLog } from "./components/FlightLog";
import { RunView } from "./components/RunView";
import { getRun, listRuns } from "./data";
import type { FindingCode, RunDetail, RunList, Severity } from "./types";

function initialDark(): boolean {
  try {
    const saved = localStorage.getItem("bb-theme");
    if (saved) return saved === "dark";
  } catch {
    /* storage unavailable: fall back to the system setting */
  }
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false;
}

export function App() {
  const [dark, setDark] = useState(initialDark);
  const [list, setList] = useState<RunList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState<string | null>(null);
  const [lamp, setLamp] = useState<FindingCode | null>(null);
  const [selected, setSelected] = useState<string | null>(() => location.hash.slice(1) || null);
  const [detail, setDetail] = useState<RunDetail | null>(null);

  useEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    try {
      localStorage.setItem("bb-theme", dark ? "dark" : "light");
    } catch {
      /* ignore */
    }
  }, [dark]);

  useEffect(() => {
    listRuns().then(setList, (e: Error) => setError(e.message));
  }, []);

  const runs = useMemo(() => {
    const all = list?.runs ?? [];
    return all.filter((r) => (!name || r.name === name) && (!lamp || r.findings.some((f) => f.code === lamp)));
  }, [list, name, lamp]);

  // Fleet-wide lamps: how many runs show each failure mode, and the worst severity seen.
  const fleet = useMemo(() => {
    const m = new Map<FindingCode, { severity: Severity; count: number }>();
    for (const r of list?.runs ?? []) {
      if (name && r.name !== name) continue;
      for (const f of r.findings) {
        const cur = m.get(f.code);
        m.set(f.code, {
          severity: cur?.severity === "warning" || f.severity === "warning" ? "warning" : "caution",
          count: (cur?.count ?? 0) + 1,
        });
      }
    }
    return m;
  }, [list, name]);

  // Keep a run selected: the one in the URL, else the first visible one.
  useEffect(() => {
    if (!runs.length) return;
    if (!selected || !runs.some((r) => r.run_id === selected)) setSelected(runs[0]!.run_id);
  }, [runs, selected]);

  useEffect(() => {
    if (!selected) return;
    let live = true;
    setDetail(null);
    getRun(selected).then(
      (d) => live && setDetail(d),
      (e: Error) => live && setError(e.message),
    );
    history.replaceState(null, "", `#${selected}`);
    return () => {
      live = false;
    };
  }, [selected]);

  const step = useCallback(
    (delta: number) => {
      const i = runs.findIndex((r) => r.run_id === selected);
      const next = runs[Math.min(runs.length - 1, Math.max(0, i + delta))];
      if (next) setSelected(next.run_id);
    },
    [runs, selected],
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.metaKey || e.ctrlKey) return;
      if (e.key === "j") step(1);
      if (e.key === "k") step(-1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [step]);

  return (
    <>
      <Casing dark={dark} onToggleTheme={() => setDark((d) => !d)} />
      <main className="deck">
        {error && (
          <div className="boot">
            <b>No signal from the recorder</b>
            {error}. Is the collector running on port 7700?
          </div>
        )}
        {!list && !error && (
          <div className="boot">
            <b>Reading the recorder…</b>
          </div>
        )}
        {list && (
          <>
            <Annunciator
              label="Failure modes across all runs. Press a lamp to show only those runs."
              lit={fleet}
              active={lamp}
              onPress={(code) => setLamp((cur) => (cur === code ? null : code))}
            />
            <div className="bays">
              <FlightLog runs={runs} names={list.names} name={name} onName={setName} selected={selected} onSelect={setSelected} />
              {detail ? (
                <RunView key={detail.run.run_id} detail={detail} listed={list.runs.find((r) => r.run_id === detail.run.run_id)} />
              ) : (
                <section className="bay boot">
                  <b>Rewinding the tape…</b>
                </section>
              )}
            </div>
            <p className="keys">
              <kbd>j</kbd> / <kbd>k</kbd> next / previous run · lamps filter the log · findings light up their evidence on the tape
            </p>
          </>
        )}
      </main>
    </>
  );
}
