export type Revision = "baseline" | "remediated";
export type TriageState = "open" | "acknowledged" | "dismissed";
export type Finding = {
  fingerprint: string; rule: string; version: number; title: string; category: string;
  severity: string; confidence: "high"; path: string; symbol: string | null;
  start: number | null; end: number | null; evidence: string[];
  rationale: string; remediation: string; verification: string;
  triage: { state: TriageState; reason?: string; occurred_at?: string; actor_id?: string };
};
export type Report = {
  snapshot: string; sourceDigest?: string | null; analyzer: string; compiler: string; advisory: string; status: "complete" | "partial";
  findings: Finding[];
  coverage: { eligible: number; parsed: number; excluded: number; excludedPaths: string[]; diagnosticsTotal: number;
    localStyleImports?: number | null; localWorkspaces?: number | null; workspaceLinks?: number | null };
  diagnostics: { path: string; line: number | null; kind: string; detail: string }[];
  graph: { nodes: string[]; edges: { source: string; target: string; line: number }[] };
};
type Delta = { title: string; path: string };
export type Comparison = { available: false; reason: string } | {
  available: true; baseline: string; current: string; new: number; recurring: number;
  resolved: Delta[]; unverified: Delta[];
};
export type Overview = {
  repository?: string; branch?: string; mode: "fixture" | "github";
  connection?: "connected" | "disconnected" | "unverified";
  connection_epoch?: number;
  scan: null | {
    id: string; revision: Revision | "github"; status: "queued" | "running" | "complete" | "partial" | "failed" | "canceled";
    attempts: number; error: string | null; created_at: string; finished_at: string | null; expected_snapshot: string; advisory_revision?: string; analysis_revision?: string; branch?: string | null; report: Report | null;
  };
  comparison?: Comparison | null;
  baselines?: { sha: string; finished_at: string }[];
};
export const labels: Record<Revision, string> = { baseline: "Baseline fixture", remediated: "Remediated fixture" };
