// Typed access to the FlowMedic API (flowmedic/server/app.py). The UI never sees hidden answers.

export type Checks = {
  ok: boolean;
  lint?: { ok: boolean; summary: string; log_path?: string };
  sim?: { ok: boolean; summary: string; log_path?: string };
  synth?: { ok: boolean; summary: string; log_path?: string };
  failed_tests?: string[];
};

export type AgentEvent = { type: string; t: number; [k: string]: unknown };

export type QueueRow = {
  case_id: string; split: string; design: string; tier: string; run_id: string; outcome: string;
  model: string; confidence: string; stage: string; signature: string; first_seen: number;
  last_run: number; runs: number; owner: string; tag: "NEW" | "KNOWN" | "REGRESSED" | "WAIVED"; age_s: number;
  waived?: string | null; duplicate_of?: string | null; comments?: number; bin?: string;
  condition: string; title: string; action: string; escalation: string; verified: boolean; decision: string;
  live_state: "" | "awaiting_review" | "investigating" | "interrupted";
};

export type Health = { ok: boolean; docker: boolean | null; user: string; spend_usd: number; cap_usd: number };

export type Diagnosis = {
  title?: string; root_cause?: string; file?: string; line?: number; category?: string; evidence?: string[];
  confidence?: string; action?: string; escalation?: string | null;
};

export type GateItem = { key: string; label: string; status: "ok" | "pending" | "fail" | "info"; detail: string };

export type FalseFix = { hidden_failed: string[]; visible_passed: string[]; escalation_case: boolean };
export type Consulted = {
  docs: { title: string; score: number | null; snippet: string; query: string; cited: boolean }[];
  past_fixes: { case_id: string | null; summary?: string; cited: boolean }[];
  graph: { kind: string; signal: string; summary: string; cited: boolean }[];
};
export type RunView = {
  run_id: string;
  consulted?: Consulted;
  work_dir?: string;
  false_fix?: FalseFix | null;
  case: { case_id: string; split?: string; design?: string; tier?: string };
  record: {
    case_id?: string; case_path?: string; condition?: string; model?: string; plan?: string;
    tool_calls?: { tool: string; args: Record<string, unknown>; ok: boolean; summary: string; step: number; attempt: number }[];
    diagnosis?: Diagnosis; diff?: string; patch_error?: string | null; outcome?: string; reason?: string; review?: string;
    verify?: { ok?: boolean; branch?: string; seeds?: { seed: number; ok: boolean; deterministic: boolean }[]; skipped?: boolean }[];
    usage?: { cost_usd?: number; input_tokens?: number; output_tokens?: number; cached_tokens?: number; llm_calls?: number };
    wall_s?: number; initial_checks?: Checks; final_checks?: Checks;
    versions?: Record<string, string> | null; attempts?: number;
  };
  events: AgentEvent[];
  live: boolean;
  awaiting_review: boolean;
  first_failure: { test: string; message: string; signal?: string; expected?: string; observed?: string; cycle?: number } | null;
  probes: { signals: string[]; start: number; end: number }[];
  calibration: { confidence: string; k: number; n: number; tier: string } | null;
  gate: { items: GateItem[]; not_verified: string[]; can_approve: boolean; approve_reason: string };
  scored: { label: string; visible_fix: string; hidden_pass: string; false_fix: string; hidden_failed: string } | null;
  engineer: { decision: string; note: string } | null;
  logs: string[];
  tests?: string[];
  control?: { stop?: boolean; pause_before_apply?: boolean; steer?: { text: string; consumed: boolean }[] } | null;
  replay_recorded: string;
  escalated: boolean;
  escalation: string | null;
};

export type EvidenceKind = "log" | "waveform" | "source" | "fact" | "repair";
export type EvidenceItem = {
  n: number; kind: EvidenceKind; text: string; file?: string; line?: number; log?: string; log_line?: number;
  signal?: string; cycle?: number; observed?: string; expected?: string; checked_at?: number; divergence?: boolean;
  test?: string; files?: string[]; added?: number; removed?: number;
};
export type InvestigationPath = {
  failure: { n: number; label: string } | null;
  divergence: { n: number; signal: string; observed: string; checked_at: number } | null;
  source: { n: number | null; file: string; line?: number } | null;
  root_cause: { n: number | null; label: string } | null;
  repair: { n: number; added: number; removed: number } | null;
  verified: { ok: boolean; k: number; n: number; deterministic: boolean; label: string } | null;
};
export type Evidence = { items: EvidenceItem[]; path: InvestigationPath; headline: string; explanation: string; title: string };
export type Origin = { found: boolean; cycle?: number; signal?: string; reason?: string };

export type Rate = { k: number; n: number; p: number | null; lo: number; hi: number };
export type ResultsData = {
  tiers: { tier: string; small_sample: boolean; verdict: { n: number; only_cheap_agent: number; only_big_oneshot: number; p: number } | null;
           arms: { label: string; model: string; condition: string; fix: Rate; root_cause: Rate; false_fix: Rate; cost_per_case: number; cost_per_1000: number }[] }[];
  calibration: { model: string; confidence: string; root_cause: Rate }[];
  cirfix: { label: string; plausible: Rate; correct: Rate; false_fix: Rate; cost_per_case: number }[];
  totals: { runs: number; spend_usd: number; cache_saved_usd: number; by_model: Record<string, number> };
  models: { big: string; cheap: string };
};

export type GraphCone = {
  nodes: { id: string; label: string; kind?: string; module?: string; src?: string; cited?: boolean; on_path?: boolean; [k: string]: unknown }[];
  edges: { source: string; target: string; on_path?: boolean; [k: string]: unknown }[];
  [k: string]: unknown;
};

export type Waveform = {
  columns: string[]; short: string[]; period: number; rows: [number, string[]][]; start: number; end: number;
  simulator: string; design: string; widths?: number[]; vcd?: string;
};

async function get<T>(url: string): Promise<T> {
  const r = await fetch(url);
  if (!r.ok) {
    const body = await r.json().catch(() => ({}));
    throw new Error(body.detail || body.error || `${r.status} ${r.statusText}`);
  }
  return r.json() as Promise<T>;
}

async function post<T>(url: string, body: unknown): Promise<T> {
  const r = await fetch(url, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) {
    const b = await r.json().catch(() => ({}));
    throw new Error(b.detail || b.error || `${r.status}`);
  }
  return r.json() as Promise<T>;
}

export const api = {
  health: () => get<Health>("/api/health"),
  queue: () => get<{ rows: QueueRow[] }>("/api/queue"),
  run: (id: string) => get<RunView>(`/api/runs/${encodeURIComponent(id)}`),
  file: (id: string, path: string, rev: "base" | "fix") =>
    get<{ text: string }>(`/api/runs/${encodeURIComponent(id)}/file?path=${encodeURIComponent(path)}&rev=${rev}`),
  log: (id: string, name: string) => get<{ text: string }>(`/api/runs/${encodeURIComponent(id)}/log/${encodeURIComponent(name)}`),
  waveform: (id: string, signals: string[], start: number, end: number, rev: "base" | "fix" = "base") =>
    get<Waveform>(`/api/runs/${encodeURIComponent(id)}/waveform?signals=${encodeURIComponent(signals.join(","))}&start=${start}&end=${end}&rev=${rev}`),
  driver: (id: string, signal: string) =>
    get<{ signal: string; file: string; line: number | null; declared: string }>(`/api/runs/${encodeURIComponent(id)}/driver?signal=${encodeURIComponent(signal)}`),
  index: (id: string) =>
    get<{ files: string[]; signals: { name: string; module: string; width: number; src: string }[] }>(`/api/runs/${encodeURIComponent(id)}/index`),
  graph: (id: string, k = 2) => get<GraphCone>(`/api/runs/${encodeURIComponent(id)}/graph?k=${k}`),
  evidence: (id: string) => get<Evidence>(`/api/runs/${encodeURIComponent(id)}/evidence`),
  origin: (id: string, signal: string, value: string, before: number) =>
    get<Origin>(`/api/runs/${encodeURIComponent(id)}/origin?signal=${encodeURIComponent(signal)}&value=${encodeURIComponent(value)}&before=${before}`),
  cells: (id: string) => get<{ before: number | null; after: number | null }>(`/api/runs/${encodeURIComponent(id)}/cells`),
  results: () => get<ResultsData>("/api/results"),
  startLive: (case_id: string, model = "dev", note = "") => post<{ run_id: string }>("/api/live", { case_id, model, note }),
  control: (id: string, body: { stop?: boolean; pause_before_apply?: boolean; steer?: string }) =>
    post(`/api/runs/${encodeURIComponent(id)}/control`, body),
  review: (id: string, decision: "approve" | "reject" | "escalate", note = "") =>
    post(`/api/runs/${encodeURIComponent(id)}/review`, { decision, note }),
};

export function pct(r: Rate | null | undefined): string {
  return r && r.p !== null ? `${Math.round(r.p * 100)}%` : "–";
}
export function interval(r: Rate): string {
  return `${Math.round(r.lo * 100)}–${Math.round(r.hi * 100)}`;
}
export function money(v: number, digits = 4): string {
  return `$${v.toFixed(digits)}`;
}
export function age(seconds: number): string {
  if (seconds < 3600) return `${Math.max(1, Math.round(seconds / 60))} min`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)} h`;
  return `${Math.round(seconds / 86400)} d`;
}

/** Display names for benchmark tiers (sentence case, proper nouns kept). */
export function tierName(t: string): string {
  return ({ e2e: "End-to-end", cirfix: "CirFix" } as Record<string, string>)[t] || (t ? t.charAt(0).toUpperCase() + t.slice(1) : t);
}

export type TriageAction = "assign" | "duplicate" | "waive" | "unwaive" | "comment" | "rebin";
export type TriageState = {
  owner: string; assigned_by: string; assigned_at: number | null; duplicate_of: string | null; waived: string | null;
  comments: { ts: number; actor: string; text: string }[]; bin: string | null;
};
export type Bin = {
  bin: string; size: number; stage: string; stage_share: number; outcome: string; outcome_share: number;
  designs: string[]; manual: boolean;
  members: { case_id: string; run_id: string; design: string; stage: string; outcome: string; tag: string; owner: string }[];
};
export type Blame = { available: boolean; reason?: string; file?: string; note?: string;
  lines?: { commit: string; line: number; author?: string; time?: number; summary?: string; text: string; cited: boolean }[] };
export type Audit = { entries: { ts: number; run_id: string; case_id: string; action: string; actor: string; detail: Record<string, unknown> }[];
  spend_by_model: Record<string, number>; scope: string[] };

export const triageApi = {
  act: (action: TriageAction, case_ids: string[], value = "") => post<{ ok: boolean }>("/api/triage", { action, case_ids, value }),
  get: (caseId: string) => fetch(`/api/triage/${encodeURIComponent(caseId)}`).then((r) => r.json() as Promise<TriageState>),
  bins: () => fetch("/api/bins").then((r) => r.json() as Promise<{ bins: Bin[] }>),
  blame: (runId: string) => fetch(`/api/runs/${encodeURIComponent(runId)}/blame`).then((r) => r.json() as Promise<Blame>),
  audit: () => fetch("/api/audit").then((r) => r.json() as Promise<Audit>),
};

/** A signature for display: drop the generic "N of N tests failed. |" chunk so the distinguishing
 *  part (the failing test and message) comes first. The full text stays in the title. */
export function sigLabel(sig: string): string {
  return (sig || "").replace(/N of N tests failed\.\s*\|\s*/, "").replace(/^(\w+) failed:\s*/, "$1: ");
}
