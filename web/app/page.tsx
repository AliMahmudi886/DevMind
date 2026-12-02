"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { labels, type Comparison, type Finding, type Overview, type Report, type Revision, type TriageState } from "./data";

type View = "Findings" | "Import graph" | "Comparison" | "Coverage";
const views: View[] = ["Findings", "Import graph", "Comparison", "Coverage"];
const severityOrder = ["critical", "high", "medium", "low", "info", "unknown"];

async function fetchApi(path: string, method = "GET", data?: object) {
  const response = await fetch("/api/demo" + path, {
    method, cache: "no-store",
    ...(data ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) } : {}),
  });
  const result = await response.json().catch(() => null);
  if (!response.ok || !result) {
    throw new Error(typeof result?.detail === "string" ? result.detail : "DevMind could not reach the demo API.");
  }
  return result;
}

function sourceAnchor(finding: Finding) {
  return finding.path + (finding.start === null ? "" : ":" + finding.start
    + (finding.end !== finding.start ? "–" + finding.end : ""));
}

function Empty({ title, text }: { title: string; text: string }) {
  return <div className="empty"><span className="empty-icon" aria-hidden="true">⌁</span><h2>{title}</h2><p>{text}</p></div>;
}

function Evidence({ finding, snapshot, save, busy }: {
  finding: Finding; snapshot: string; save: (state: TriageState, reason?: string) => Promise<boolean>; busy: boolean;
}) {
  const [dismissing, setDismissing] = useState(false);
  const [reason, setReason] = useState("");
  return <aside className="evidence panel" aria-labelledby="evidence-title">
    <div className="evidence-heading">
      <span className={"pill severity " + finding.severity}>{finding.severity}</span>
      <code>{finding.rule}@{finding.version}</code>
      <h2 id="evidence-title">{finding.title}</h2>
      <p>{finding.rationale}</p>
    </div>
    <dl className="metadata">
      <div><dt>Source</dt><dd><code>{sourceAnchor(finding)}</code></dd></div>
      {finding.symbol && <div><dt>Symbol</dt><dd><code>{finding.symbol}</code></dd></div>}
      <div><dt>Snapshot</dt><dd><code title={snapshot}>{snapshot.slice(0, 12)}</code></dd></div>
      <div><dt>Confidence</dt><dd>High · deterministic match</dd></div>
    </dl>
    <div className="evidence-copy">
      <h3>Evidence</h3>
      <ul>{finding.evidence.map(item => <li key={item}>{item}</li>)}</ul>
      <h3>Remediation</h3><p>{finding.remediation}</p>
      <h3>Verification</h3><p>{finding.verification}</p>
    </div>
    <div className="actions">
      <p>Review state <strong>{finding.triage.state}</strong></p>
      {finding.triage.reason && <p className="reason">{finding.triage.reason}</p>}
      {finding.triage.occurred_at && <p className="muted">Demo member · {new Date(finding.triage.occurred_at).toLocaleString()}</p>}
      {dismissing ? <form onSubmit={async event => {
        event.preventDefault();
        if (await save("dismissed", reason.trim())) { setDismissing(false); setReason(""); }
      }}>
        <label htmlFor="reason">Dismissal reason</label>
        <textarea id="reason" required maxLength={400} rows={3} value={reason} onChange={event => setReason(event.target.value)} />
        <div className="button-row"><button type="submit" className="small-button" disabled={busy || !reason.trim()}>Confirm dismissal</button>
          <button type="button" className="quiet" onClick={() => setDismissing(false)}>Cancel</button></div>
      </form> : <div className="button-row">
        {finding.triage.state === "open" && <button className="small-button" disabled={busy} onClick={() => void save("acknowledged")}>Acknowledge</button>}
        {finding.triage.state !== "open" && <button className="small-button" disabled={busy} onClick={() => void save("open")}>Reopen</button>}
        {finding.triage.state !== "dismissed" && <button className="quiet" disabled={busy} onClick={() => setDismissing(true)}>Dismiss</button>}
      </div>}
    </div>
  </aside>;
}

function Graph({ report }: { report: Report }) {
  const [node, setNode] = useState("");
  const edges = report.graph.edges.filter(edge => !node || edge.source === node || edge.target === node);
  return <section className="panel data-panel">
    <div className="section-title"><div><h2>Static import graph</h2><p>Local runtime imports and re-exports confirmed by this snapshot.</p></div>
      <label className="inline-field">Module<select value={node} onChange={event => setNode(event.target.value)}>
        <option value="">All modules</option>{report.graph.nodes.map(item => <option key={item}>{item}</option>)}
      </select></label>
    </div>
    <ul className="graph-nodes" aria-label="Scanned modules">{report.graph.nodes.map(item =>
      <li key={item}><button aria-pressed={node === item} onClick={() => setNode(node === item ? "" : item)}>{item}</button></li>)}</ul>
    <h3>Import edges</h3>
    {edges.length ? <ul className="edge-list">{edges.map((edge, index) =>
      <li key={edge.source + edge.target + edge.line + index}><code>{edge.source}:{edge.line}</code><span aria-label="imports">→</span><code>{edge.target}</code></li>)}</ul>
      : <p className="muted">No confirmed edges for the selected modules.</p>}
  </section>;
}

function Compare({ comparison }: { comparison: Comparison | null }) {
  if (!comparison?.available) return <div className="panel"><Empty title="No comparable baseline"
    text={comparison?.reason ?? "Run the baseline fixture, then scan the remediated fixture."} /></div>;
  return <section className="panel data-panel">
    <div className="section-title"><div><h2>Baseline comparison</h2><p><code>{comparison.baseline.slice(0, 12)}</code> → <code>{comparison.current.slice(0, 12)}</code></p></div></div>
    <div className="delta-grid">
      <div><strong>{comparison.new}</strong><span>New</span></div>
      <div><strong>{comparison.recurring}</strong><span>Recurring</span></div>
      <div><strong>{comparison.resolved.length}</strong><span>Resolved</span></div>
      <div><strong>{comparison.unverified.length}</strong><span>Unverified</span></div>
    </div>
    {(["resolved", "unverified"] as const).map(kind => comparison[kind].length > 0 && <div key={kind}>
      <h3 className="capitalize">{kind} findings</h3>
      <ul className="change-list">{comparison[kind].map((item, index) =>
        <li key={item.title + item.path + index}><strong>{item.title}</strong><code>{item.path}</code></li>)}</ul>
    </div>)}
  </section>;
}

function Coverage({ report }: { report: Report }) {
  return <section className="panel data-panel">
    <div className="section-title"><div><h2>Scan coverage</h2><p>{report.coverage.parsed} of {report.coverage.eligible} eligible source files parsed.</p></div></div>
    <dl className="metadata coverage-meta">
      <div><dt>Analyzer</dt><dd><code>{report.analyzer}</code></dd></div>
      <div><dt>TypeScript</dt><dd><code>{report.compiler}</code></dd></div>
      <div><dt>Advisory index</dt><dd><code>{report.advisory}</code></dd></div>
      <div><dt>Snapshot digest</dt><dd><code>{report.snapshot}</code></dd></div>
      <div><dt>Excluded paths</dt><dd>{report.coverage.excluded}</dd></div>
    </dl>
    {!!report.coverage.excludedPaths.length && <ul className="edge-list">{report.coverage.excludedPaths.map(item => <li key={item}><code>{item}</code></li>)}</ul>}
    <h3>Diagnostics ({report.coverage.diagnosticsTotal})</h3>
    {report.diagnostics.length ? <ul className="change-list">{report.diagnostics.map((item, index) =>
      <li key={index}><code>{item.path}{item.line ? ":" + item.line : ""}</code><span>{item.kind} · {item.detail}</span></li>)}</ul>
      : <p className="muted">No scan diagnostics.</p>}
  </section>;
}

export default function Home() {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [view, setView] = useState<View>("Findings");
  const [revision, setRevision] = useState<Revision>("baseline");
  const [selection, setSelection] = useState("");
  const [filter, setFilter] = useState("all");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const request = useRef(0);

  const refresh = useCallback(async () => {
    const requestId = ++request.current;
    try {
      const result: Overview = await fetchApi("");
      if (requestId === request.current) setOverview(result);
    } catch (problem) {
      if (requestId === request.current) setError((problem as Error).message);
    }
  }, []);
  const scan = overview?.scan;
  const report = scan?.report;
  const inFlight = scan?.status === "queued" || scan?.status === "running";
  useEffect(() => { void refresh(); return () => { request.current++; }; }, [refresh]);
  useEffect(() => {
    if (!inFlight) return;
    const interval = window.setInterval(() => void refresh(), 850);
    return () => window.clearInterval(interval);
  }, [inFlight, refresh]);

  const findings = [...(report?.findings ?? [])].sort((a, b) =>
    severityOrder.indexOf(a.severity) - severityOrder.indexOf(b.severity) || a.title.localeCompare(b.title));
  const filtered = findings.filter(finding => filter === "all" || finding.triage.state === filter);
  const finding = filtered.find(item => item.fingerprint === selection) ?? filtered[0];

  async function runScan() {
    setError(""); setNotice(""); setBusy(true);
    try {
      await fetchApi("/scans", "POST", { revision });
      setSelection(""); setFilter("all"); setView(revision === "baseline" ? "Findings" : "Comparison");
      await refresh();
    } catch (problem) {
      setError((problem as Error).message);
      await refresh();
    } finally { setBusy(false); }
  }

  async function save(state: TriageState, reason?: string) {
    if (!scan || !finding) return false;
    setSaving(true); setError(""); setNotice("");
    try {
      await fetchApi("/scans/" + scan.id + "/findings/" + finding.fingerprint + "/triage", "PUT", { state, reason });
      await refresh();
      setNotice("Review state updated.");
      return true;
    } catch (problem) {
      setError((problem as Error).message);
      return false;
    } finally { setSaving(false); }
  }

  return <>
    <a className="skip" href="#main">Skip to repository</a>
    <header className="topbar">
      <div className="brand"><span className="brand-mark" aria-hidden="true">⌘</span>DevMind</div>
      <div className="top-right"><span className="demo"><i /> Synthetic demo</span><span className="avatar" aria-label="Demo member">DM</span></div>
    </header>
    <div className="shell">
      <aside className="sidebar">
        <p>Workspace</p><div className="workspace"><span aria-hidden="true">N</span><div><strong>Northstar</strong><small>Demo workspace</small></div></div>
        <p>Repository</p>
        <nav aria-label="Repository sections">{views.map((item, index) => <button key={item} type="button"
          aria-current={view === item ? "page" : undefined} onClick={() => setView(item)}>
          <span aria-hidden="true">{["≡", "⌘", "⇄", "◐"][index]}</span>{item}</button>)}</nav>
      </aside>
      <main id="main">
        <div className="hero">
          <div><div className="breadcrumbs">Repositories <span aria-hidden="true">/</span> Northstar</div>
            <h1>{overview?.repository ?? "northstar-fixture"}</h1>
            <div className="snapshot"><code>{overview?.branch ?? "main"}</code>{scan && <code title={scan.expected_snapshot}>{scan.expected_snapshot.slice(0, 12)}</code>}
              <span>{scan?.finished_at ? "Scanned " + new Date(scan.finished_at).toLocaleString() : "Local fixture repository"}</span></div></div>
          <form className="scan-form" onSubmit={event => { event.preventDefault(); void runScan(); }}>
            <label htmlFor="revision" className="sr-only">Fixture revision</label>
            <select id="revision" value={revision} onChange={event => setRevision(event.target.value as Revision)}>
              <option value="baseline">{labels.baseline}</option><option value="remediated">{labels.remediated}</option>
            </select>
            <button type="submit" className="primary" disabled={!overview || busy || inFlight}>
              <span aria-hidden="true">▶</span> {busy || inFlight ? "Scanning…" : "Run scan"}
            </button>
          </form>
        </div>
        <div className="status-strip" role="status"><i className={report?.status === "complete" ? "green" : ""} />
          <strong>{scan?.status ?? (overview ? "Ready to scan" : "Connecting to demo")}</strong>
          <span>{scan ? labels[scan.revision] : "Fixture analyzer"}{scan && scan.attempts > 1 ? " · " + scan.attempts + " attempts" : ""}</span>
          {notice && <span className="notice">{notice}</span>}</div>
        {(error || scan?.error) && <div role="alert" className="alert">{error || scan?.error}
          {!overview && <button className="quiet" onClick={() => { setError(""); void refresh(); }}>Retry connection</button>}
          {overview && error && <button className="quiet" onClick={() => setError("")}>Clear message</button>}</div>}
        <div className="metrics" aria-label="Scan totals">
          <div><span>Findings</span><strong>{report ? findings.length : "—"}</strong></div>
          <div><span>High severity</span><strong>{report ? findings.filter(item => ["high", "critical"].includes(item.severity)).length : "—"}</strong></div>
          <div><span>Files parsed</span><strong>{report ? report.coverage.parsed + "/" + report.coverage.eligible : "—"}</strong></div>
          <div><span>Import edges</span><strong>{report ? report.graph.edges.length : "—"}</strong></div>
        </div>
        {view === "Findings" && <div className={"results " + (finding && report ? "two-column" : "")}>
          <section className="panel findings-panel" aria-labelledby="findings-title">
            <div className="section-title"><div><h2 id="findings-title">Findings</h2><p>Ranked by severity for this snapshot.</p></div>
              {report && <label className="inline-field">Review state<select value={filter} onChange={event => setFilter(event.target.value)}>
                <option value="all">All states</option><option value="open">Open</option><option value="acknowledged">Acknowledged</option><option value="dismissed">Dismissed</option>
              </select></label>}
            </div>
            {filtered.length ? <ul className="finding-list">{filtered.map(item => <li key={item.fingerprint}>
              <button aria-pressed={finding?.fingerprint === item.fingerprint} onClick={() => setSelection(item.fingerprint)}>
                <span className={"pill severity " + item.severity}>{item.severity}</span>
                <span className="finding-main"><strong>{item.title}</strong><code>{sourceAnchor(item)}</code></span>
                <span className="finding-state">{item.triage.state}</span></button>
            </li>)}</ul> : <Empty title={inFlight ? "Scan in progress" : report ? findings.length ? "No findings match this view" : "No findings in this snapshot" : "Ready for the first scan"}
              text={inFlight ? "The worker is preparing evidence for this revision." : report ? "Change the review-state filter or scan another revision." : "Run the baseline fixture to inspect its evidence and import graph."} />}
          </section>
          {finding && report && <Evidence key={scan?.id + finding.fingerprint} finding={finding} snapshot={report.snapshot} save={save} busy={saving} />}
        </div>}
        {view === "Comparison" && <Compare comparison={overview?.comparison ?? null} />}
        {view === "Import graph" && (report ? <Graph key={report.snapshot} report={report} /> :
          <div className="panel"><Empty title="No graph yet" text="Run a scan to map the fixture’s static imports." /></div>)}
        {view === "Coverage" && (report ? <Coverage report={report} /> :
          <div className="panel"><Empty title="No coverage data yet" text="Run a scan to see which paths were parsed, excluded or incomplete." /></div>)}
      </main>
    </div>
  </>;
}
