"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import PullRequest from "./pull-request";
import { labels, type Comparison, type Finding, type Overview, type Report, type Revision, type TriageState } from "./data";

type View = "Findings" | "Import graph" | "Comparison" | "Coverage" | "Pull request";
const views: View[] = ["Findings", "Import graph", "Comparison", "Coverage", "Pull request"];
const severityOrder = ["critical", "high", "medium", "low", "info", "unknown"];

async function fetchApi(path: string, method: string, data?: object, ownerKey?: string) {
  const headers: Record<string, string> = {};
  if (data) headers["Content-Type"] = "application/json";
  if (ownerKey) headers.Authorization = "Bearer " + ownerKey;
  const response = await fetch((ownerKey ? "/api/github" : "/api/demo") + path, {
    method, cache: "no-store", headers, body: data ? JSON.stringify(data) : undefined,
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

function Evidence({ finding, snapshot, githubRepository, save, busy }: {
  finding: Finding; snapshot: string; githubRepository?: string; save: (state: TriageState, reason?: string) => Promise<boolean>; busy: boolean;
}) {
  const [dismissing, setDismissing] = useState(false);
  const [reason, setReason] = useState("");
  const source = githubRepository ? "https://github.com/" + githubRepository + "/blob/" + snapshot + "/"
    + finding.path.split("/").map(encodeURIComponent).join("/")
    + (finding.start ? "#L" + finding.start + (finding.end && finding.end !== finding.start ? "-L" + finding.end : "") : "") : null;
  return <aside className="evidence panel" aria-labelledby="evidence-title">
    <div className="evidence-heading">
      <span className={"pill severity " + finding.severity}>{finding.severity}</span>
      <code>{finding.rule}@{finding.version}</code>
      <h2 id="evidence-title">{finding.title}</h2>
      <p>{finding.rationale}</p>
    </div>
    <dl className="metadata">
      <div><dt>Source</dt><dd>{source ? <a href={source} target="_blank" rel="noreferrer"><code>{sourceAnchor(finding)}</code></a>
        : <code>{sourceAnchor(finding)}</code>}</dd></div>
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
      {finding.triage.occurred_at && <p className="muted">{githubRepository ? "Sandbox owner" : "Demo member"} · {new Date(finding.triage.occurred_at).toLocaleString()}</p>}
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
      {report.coverage.localStyleImports != null && <div><dt>Local CSS imports</dt><dd>{report.coverage.localStyleImports}</dd></div>}
      {report.coverage.localWorkspaces != null && <div><dt>Local workspaces</dt><dd>{report.coverage.localWorkspaces}</dd></div>}
      {report.coverage.workspaceLinks != null && <div><dt>Workspace links</dt><dd>{report.coverage.workspaceLinks}</dd></div>}
    </dl>
    {!!report.coverage.excludedPaths.length && <ul className="edge-list">{report.coverage.excludedPaths.map(item => <li key={item}><code>{item}</code></li>)}</ul>}
    <h3>Diagnostics ({report.coverage.diagnosticsTotal})</h3>
    {report.diagnostics.length ? <ul className="change-list">{report.diagnostics.map((item, index) =>
      <li key={index}><code>{item.path}{item.line ? ":" + item.line : ""}</code><span>{item.kind} · {item.detail}</span></li>)}</ul>
      : <p className="muted">No scan diagnostics.</p>}
  </section>;
}

function GitHubCompare({ head, candidates, compare }: {
  head?: string; candidates: NonNullable<Overview["baselines"]>;
  compare: (baseline: string, head: string) => Promise<Comparison>;
}) {
  const [picked, setPicked] = useState("");
  const [result, setResult] = useState<Comparison | null>(null);
  const [loading, setLoading] = useState(false);
  if (!head || !candidates.length) return <Compare comparison={null} />;
  const baseline = candidates.some(item => item.sha === picked) ? picked : candidates[0].sha;
  return <>
    <div className="panel comparison-picker">
      <form className="scan-form" onSubmit={async event => {
        event.preventDefault(); setLoading(true); setResult(null);
        try { setResult(await compare(baseline, head)); }
        catch (error) { setResult({ available: false, reason: (error as Error).message }); }
        finally { setLoading(false); }
      }}>
        <label htmlFor="github-baseline">Scanned baseline</label>
        <select id="github-baseline" value={baseline} onChange={event => {
          setPicked(event.target.value); setResult(null);
        }} disabled={loading}>
          {candidates.map(item => <option key={item.sha} value={item.sha}>{item.sha.slice(0, 12)}</option>)}
        </select>
        <button type="submit" className="small-button" disabled={loading}>{loading ? "Checking ancestry…" : "Compare snapshots"}</button>
      </form>
    </div>
    {result && <Compare comparison={result} />}
  </>;
}

export default function Dashboard({ githubMode = false }: { githubMode?: boolean }) {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [view, setView] = useState<View>("Findings");
  const [revision, setRevision] = useState<Revision>("baseline");
  const [selection, setSelection] = useState("");
  const [filter, setFilter] = useState("all");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [ownerKey, setOwnerKey] = useState("");
  const [draftKey, setDraftKey] = useState("");
  const [configured, setConfigured] = useState<boolean | null>(null);
  const [pullEnabled, setPullEnabled] = useState(false);
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);
  const request = useRef(0);
  const callApi = useCallback((path: string, method = "GET", data?: object) =>
    fetchApi(path, method, data, githubMode ? ownerKey : undefined), [githubMode, ownerKey]);

  useEffect(() => {
    if (!githubMode) return;
    void fetch("/api/github/config", { cache: "no-store" }).then(response => response.json())
      .then(data => { setConfigured(data.enabled === true); setPullEnabled(data.pull_requests === true); })
      .catch(() => setConfigured(false));
  }, [githubMode]);

  const refresh = useCallback(async () => {
    if (githubMode && !ownerKey) return;
    const requestId = ++request.current;
    try {
      const result: Overview = await callApi("");
      if (requestId === request.current) setOverview(result);
    } catch (problem) {
      if (requestId === request.current) {
        if (githubMode) setOverview(null);
        setError((problem as Error).message);
      }
    }
  }, [callApi, githubMode, ownerKey]);
  const scan = overview?.scan;
  const report = scan?.report;
  const inFlight = scan?.status === "queued" || scan?.status === "running";
  const hasOverview = Boolean(overview);
  useEffect(() => { void refresh(); return () => { request.current++; }; }, [refresh]);
  useEffect(() => {
    if (!inFlight && !(githubMode && ownerKey && hasOverview)) return;
    const interval = window.setInterval(() => void refresh(), inFlight ? 850 : 5000);
    return () => window.clearInterval(interval);
  }, [githubMode, inFlight, ownerKey, hasOverview, refresh]);

  const findings = [...(report?.findings ?? [])].sort((a, b) =>
    severityOrder.indexOf(a.severity) - severityOrder.indexOf(b.severity) || a.title.localeCompare(b.title));
  const filtered = findings.filter(finding => filter === "all" || finding.triage.state === filter);
  const finding = filtered.find(item => item.fingerprint === selection) ?? filtered[0];

  async function runScan() {
    setError(""); setNotice(""); setBusy(true);
    try {
      await callApi("/scans", "POST", githubMode ? {} : { revision });
      setSelection(""); setFilter("all"); setView(githubMode || revision === "baseline" ? "Findings" : "Comparison");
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
      await callApi("/scans/" + scan.id + "/findings/" + finding.fingerprint + "/triage", "PUT", { state, reason });
      await refresh();
      setNotice("Review state updated.");
      return true;
    } catch (problem) {
      setError((problem as Error).message);
      return false;
    } finally { setSaving(false); }
  }

  async function disconnect() {
    setError(""); setNotice(""); setBusy(true);
    try {
      await callApi("/disconnect", "POST", {});
      setConfirmDisconnect(false);
      await refresh();
      setNotice("Repository disconnected.");
    } catch (problem) { setError((problem as Error).message); }
    finally { setBusy(false); }
  }

  const unlocked = !githubMode || Boolean(ownerKey && overview);
  const scanLabel = githubMode ? (scan?.branch ?? overview?.branch ?? "Default branch")
    : scan?.revision && scan.revision !== "github" ? labels[scan.revision] : "Fixture analyzer";

  return <>
    <a className="skip" href="#main">Skip to repository</a>
    <header className="topbar">
      <div className="brand"><span className="brand-mark" aria-hidden="true">⌘</span>DevMind</div>
      <div className="top-right"><Link href={githubMode ? "/" : "/github"}>{githubMode ? "Fixture demo" : "GitHub sandbox"}</Link>
        <span className="demo"><i /> {githubMode ? "Public sandbox" : "Synthetic demo"}</span>
        <span className="avatar" aria-label={githubMode ? "Sandbox owner" : "Demo member"}>DM</span></div>
    </header>
    <div className="shell">
      <aside className="sidebar">
        <p>Workspace</p><div className="workspace"><span aria-hidden="true">{githubMode ? "G" : "N"}</span><div><strong>{githubMode ? "GitHub" : "Northstar"}</strong><small>{githubMode ? "Public sandbox" : "Demo workspace"}</small></div></div>
        <p>Repository</p>
        <nav aria-label="Repository sections">{views.filter(item => githubMode || item !== "Pull request").map(item => <button key={item} type="button"
          aria-current={view === item ? "page" : undefined} onClick={() => setView(item)}>
          <span aria-hidden="true">{["≡", "⌘", "⇄", "◐", "↳"][views.indexOf(item)]}</span>{item}</button>)}</nav>
      </aside>
      <main id="main">
        {githubMode && !unlocked ? <section className="panel data-panel">
          <div className="section-title"><div><h1>GitHub sandbox</h1><p>Review a selected public repository at an immutable commit.</p></div></div>
          {configured === false ? <Empty title="GitHub App setup required" text="Configure a read-only GitHub App to enable this workspace." /> :
            <form className="github-access" onSubmit={event => {
              event.preventDefault(); setError(""); setOwnerKey(draftKey.trim()); setDraftKey("");
            }}><label htmlFor="owner-key">Local owner key</label>
              <input id="owner-key" type="password" autoComplete="off" required minLength={32} maxLength={1024}
                value={draftKey} onChange={event => setDraftKey(event.target.value)} />
              <button type="submit" className="primary" disabled={configured !== true}>Open workspace</button>
              {error && <p role="alert" className="alert">{error}</p>}
            </form>}
        </section> : <>
        <div className="hero">
          <div><div className="breadcrumbs">Repositories <span aria-hidden="true">/</span> {githubMode ? "GitHub" : "Northstar"}</div>
            <h1>{overview?.repository ?? (githubMode ? "GitHub sandbox" : "northstar-fixture")}</h1>
            <div className="snapshot">{(!githubMode || overview?.branch) && <code>{overview?.branch ?? "main"}</code>}{scan && <code title={scan.expected_snapshot}>{scan.expected_snapshot.slice(0, 12)}</code>}
              <span>{scan?.finished_at ? "Scanned " + new Date(scan.finished_at).toLocaleString() : githubMode ? "Selected public repository" : "Local fixture repository"}</span></div></div>
          {(!githubMode || overview?.repository) && <form className="scan-form" onSubmit={event => { event.preventDefault(); void runScan(); }}>
            {!githubMode && <><label htmlFor="revision" className="sr-only">Fixture revision</label>
            <select id="revision" value={revision} onChange={event => setRevision(event.target.value as Revision)}>
              <option value="baseline">{labels.baseline}</option><option value="remediated">{labels.remediated}</option>
            </select></>}
            <button type="submit" className="primary" disabled={!overview || busy || inFlight}>
              <span aria-hidden="true">▶</span> {busy || inFlight ? "Scanning…" : "Run scan"}
            </button>
          </form>}
        </div>
        {githubMode && overview?.connection === "disconnected" && <div className="panel"><Empty title="No selected repository"
          text="Use the DevMind enrollment command to verify an administrator and connect one public repository." /></div>}
        {githubMode && overview?.repository && <div className="github-connection">
          <span>{overview.connection === "unverified" ? "GitHub access could not be verified. Findings are hidden." : "Read-only connection"}</span>
          {confirmDisconnect ? <div className="button-row"><button className="small-button" disabled={busy} onClick={() => void disconnect()}>Confirm disconnect</button>
            <button className="quiet" disabled={busy} onClick={() => setConfirmDisconnect(false)}>Cancel</button></div>
            : <button className="quiet" onClick={() => setConfirmDisconnect(true)}>Disconnect repository</button>}
        </div>}
        {(!githubMode || overview?.repository) && <><div className="status-strip" role="status"><i className={report?.status === "complete" ? "green" : ""} />
          <strong>{scan?.status ?? (overview ? "Ready to scan" : "Connecting to demo")}</strong>
          <span>{scanLabel}{scan && scan.attempts > 1 ? " · " + scan.attempts + " attempts" : ""}</span>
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
              text={inFlight ? "The worker is preparing evidence for this revision." : report ? "Change the review-state filter or scan another revision." : githubMode ? "Scan the current default branch to review its evidence and import graph." : "Run the baseline fixture to inspect its evidence and import graph."} />}
          </section>
          {finding && report && <Evidence key={scan?.id + finding.fingerprint} finding={finding} snapshot={report.snapshot} githubRepository={githubMode ? overview?.repository : undefined} save={save} busy={saving} />}
        </div>}
        {view === "Pull request" && overview?.connection === "connected" && <PullRequest
          key={overview.repository + ":" + overview.connection_epoch} enabled={pullEnabled} load={number => callApi("/pulls/" + number)} />}
        {view === "Comparison" && (githubMode ? <GitHubCompare key={scan ? scan.expected_snapshot + ":" + scan.advisory_revision + ":" + scan.analysis_revision : "missing"}
          head={scan?.expected_snapshot} candidates={overview?.baselines ?? []}
          compare={(baseline, head) => callApi("/comparison", "POST", { baseline, head })} />
          : <Compare comparison={overview?.comparison ?? null} />)}
        {view === "Import graph" && (report ? <Graph key={report.snapshot} report={report} /> :
          <div className="panel"><Empty title="No graph yet" text="Run a scan to map the fixture’s static imports." /></div>)}
        {view === "Coverage" && (report ? <Coverage report={report} /> :
          <div className="panel"><Empty title="No coverage data yet" text="Run a scan to see which paths were parsed, excluded or incomplete." /></div>)}</>}
        </>}
      </main>
    </div>
  </>;
}
