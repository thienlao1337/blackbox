import type { RunDetail, RunList } from "./types";

export const IS_DEMO: boolean = __DEMO__;

interface DemoFile extends RunList {
  details: Record<string, RunDetail>;
}

let demo: Promise<DemoFile> | null = null;

function loadDemo(): Promise<DemoFile> {
  demo ??= fetch("./demo.json").then((r) => {
    if (!r.ok) throw new Error(`demo data: HTTP ${r.status}`);
    return r.json() as Promise<DemoFile>;
  });
  return demo;
}

async function getJson<T>(url: string): Promise<T> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return (await r.json()) as T;
}

export async function listRuns(): Promise<RunList> {
  if (IS_DEMO) {
    const d = await loadDemo();
    return { runs: d.runs, names: d.names };
  }
  return getJson<RunList>("/v1/runs?limit=200");
}

export async function getRun(runId: string): Promise<RunDetail> {
  if (IS_DEMO) {
    const detail = (await loadDemo()).details[runId];
    if (!detail) throw new Error(`run ${runId} not found`);
    return detail;
  }
  return getJson<RunDetail>(`/v1/runs/${encodeURIComponent(runId)}`);
}
