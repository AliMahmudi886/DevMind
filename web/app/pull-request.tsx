"use client";

import { useState } from "react";

type FileState = "absent" | "excluded" | "unscanned" | "scanned_clear" | "scanned_findings";
type Evidence = { title: string; path: string; rule: string; snapshot: string; url: string };
type Changes = { available: false; reason: string } | { available: true } & Record<"new" | "recurring" | "resolved" | "unverified", Evidence[]>;

export type PullRequestContext = {
  number: number; title: string; base: string | null; head: string | null; merge_base: string | null;
  base_ref: string | null; head_ref: string | null; total_files: number | null; issues: string[];
  files: { path: string; previous_path: string | null; status: string; test: boolean; module: boolean;
    baseline_status: FileState; head_status: FileState; url: string; snapshot: string }[];
  comparison: Changes | null;
};

const fileLabels: Record<FileState, string> = {
  absent: "Absent", excluded: "Excluded", unscanned: "Unscanned",
  scanned_clear: "Scanned · no findings", scanned_findings: "Scanned · findings",
};
const groups = ["new", "recurring", "resolved", "unverified"] as const;

export default function PullRequest({ enabled, load }: {
  enabled: boolean; load: (number: string) => Promise<PullRequestContext>;
}) {
  const [number, setNumber] = useState("");
  const [context, setContext] = useState<PullRequestContext | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const comparison = context?.comparison;
  if (!enabled) {
    return <section className="panel data-panel">
      <div className="section-title"><div><h2>Pull request context</h2>
      <p>Enable the GitHub App’s Pull requests read permission and the DevMind PR context setting.</p></div></div>
    </section>;
  }
  return <section className="panel data-panel" aria-label="Pull request context">
    <div className="section-title">
      <div><h2>Pull request context</h2><p>Review the changes and available scan evidence for a pull request in this repository.</p></div>
      <form className="scan-form pr-form" onSubmit={async event => {
        event.preventDefault();
        setBusy(true); setContext(null); setError("");
        try { setContext(await load(number)); }
        catch (problem) { setError((problem as Error).message); }
        finally { setBusy(false); }
      }}>
        <label htmlFor="pr-number" className="sr-only">Pull request number</label>
        <input id="pr-number" placeholder="PR number" type="number" inputMode="numeric"
          min="1" max="2147483647" step="1" value={number} onChange={event => {
            setNumber(event.target.value); setContext(null); setError("");
          }} disabled={busy} required />
        <button className="primary" type="submit" disabled={busy}>{busy ? "Loading…" : "Load PR"}</button>
      </form>
    </div>
    {error && <p className="alert" role="alert">{error}</p>}
    {context && <>
      <div className="pr-summary">
        <h3>#{context.number} {context.title}</h3>
        <dl className="metadata">
          <div><dt>Base {context.base_ref ?? ""}</dt><dd><code>{context.base ?? "Unavailable"}</code></dd></div>
          <div><dt>Merge base</dt><dd><code>{context.merge_base ?? "Unavailable"}</code></dd></div>
          <div><dt>Head {context.head_ref ?? ""}</dt><dd><code>{context.head ?? "Unavailable"}</code></dd></div>
        </dl>
        {context.issues.length > 0 && <div className="alert" role="status">
          <strong>Partial PR context</strong><ul>{context.issues.map(issue => <li key={issue}>{issue}</li>)}</ul>
        </div>}
      </div>
      <div className="delta-grid">
        <div><strong>{context.merge_base ? context.files.length : "—"}</strong><span>Files in view{context.total_files !== null ? " / " + context.total_files : ""}</span></div>
        <div><strong>{context.merge_base ? context.files.filter(file => file.module).length : "—"}</strong><span>Changed modules in view</span></div>
        <div><strong>{context.merge_base ? context.files.filter(file => file.test).length : "—"}</strong><span>Test files in view</span></div>
      </div>
      {context.files.length > 0 && <div className="pr-section">
        <h3>Changed files</h3>
        <ul className="change-list">{context.files.map(file => <li key={file.path}>
          <div className="pr-file">
            <a href={file.url} target="_blank" rel="noreferrer"><code>{file.path}</code></a>
            {file.previous_path && <small>From {file.previous_path}</small>}
          </div>
          <span className="pill">{file.status}</span>
          {file.test && <span className="pill">Test</span>}
          <span>Merge base {fileLabels[file.baseline_status]}</span>
          <span>Head {fileLabels[file.head_status]}</span>
        </li>)}</ul>
      </div>}
      {comparison && <div className="pr-section">
        <h3>Findings on changed files</h3>
        {comparison.available ? <div className="pr-groups">
          {groups.map(kind => {
            const items = comparison[kind];
            return <div key={kind}>
              <h4 className="capitalize">{kind} ({items.length})</h4>
              <ul className="change-list">{items.map(item => <li key={item.url + item.rule + item.title}>
                <strong>{item.title}</strong>
                <a href={item.url} target="_blank" rel="noreferrer"><code>{item.path}</code></a>
                <code>{item.snapshot.slice(0, 12)}</code>
              </li>)}</ul>
            </div>;
          })}
        </div> : <p className="muted">{comparison.reason}</p>}
      </div>}
    </>}
  </section>;
}
