# DevMind implementation roadmap

Phase 0 proposal, 2026-12-02. Architecture approval gates implementation. S/M/L are relative complexity estimates. Priorities reflect dependency order and private data risk.

## Highest-priority backlog

| ID | Priority and size | Dependencies | Acceptance |
| --- | --- | --- | --- |
| D1 | P0 · M · Project foundation | Architecture approval | Local Compose, pinned dependencies, migrations, CI, minimal Next.js/FastAPI integration, DB-backed job and typed analyzer contract. Synthetic zero-to-first-job verified from normal app entry point |
| D2 | P0 · L · Tenant and execution boundaries | D1 | Owner/Member/Viewer and composite constraints/RLS with network-disabled disposable parser, quotas, fenced worker and source bounds. Two tenants, retries, stale publishes and cleanup verified before ingesting private source |
| D3 | P0 · L · Deterministic analyzer | D1, D2; confirm pilot language/lockfile | Golden output, coverage reasons, exact evidence, stable fingerprints and npm advisory fixture. A later fixture clears real conditions without silently resolving the partial scan case |
| D4 | P0 · M · Evidence review and demo | D2, D3 | Labeled demo, status, backlog, details, graph/list and triage with audit history. Complete one acknowledge/dismiss/reopen flow using keyboard and mobile sizing |
| D5 | P0 · L · Selected GitHub repository | D2–D4 and sandbox authorization | One owner-bound selected repo with scoped credential, manual immutable default-head scan, pinned links and revoke/reconcile. Verify recorded fixtures and authorized source; private source requires proven isolation and retention terms first |

## Subsequent backlog and release gates

| Phase | ID and size | Depends on | Gate and acceptance |
| --- | --- | --- | --- |
| 1 · Fixture slice | D1–D4 | Approval | Full fixture → queue → worker → findings → UI review. Benchmarks and deterministic results recorded. No private GitHub material |
| 2 · GitHub install | D5 | Phase 1 | Verify App token scopes and first immutable scan on an authorized sandbox repo. Use polling/reconciliation for lost access. Release admission requires cleared tenant and parser boundaries, approved region and deletion readiness for any private input |
| 3 · Default-branch automation | D6 · M · Webhook intake | D5 | Signature and durable dedup tests, initial/push/manual scans, race handling and access removals. Inspect mixed older/newer pushes, default branch changes and poll recovery |
| 3 · Baseline | D7 · M · Comparison UI | D3, D5, D6 | Choose same-lineage verified baseline. Recall exact new/recurring/resolved/unverified fixtures, preserve triage after shifts, none silently resolved on incomplete coverage |
| 3 · PR context | D8 · L · Read-only PR analysis | D7 and Pull requests read approval | Verified immutable base/head and merge-base file scope, test-file change count, provenance and partial states for missing forks, changed PR head and truncated diffs. DevMind-only display |
| 4 · Private pilot | D9 · L · Operate and measure | D6–D8 | Monitoring, caps, audited recovery/purge and operator runbook. Rehearse restore and revoke. Record actual measured costs, recruiting funnel, usage and acceptance. Private pilot remains invitation-only |
| 5 · Expansion | D10 · L · Evidence-based prioritization | Pilot review | Decide second language, CI coverage, AI and billing independently based on findings, revision completeness and buyer signals |

## Planned verification

Commands are proposed from the future repository root. Actual script names should be wired in Phase 1. Record command/build hashes, fixture digests, environments, outputs and limits at each release gate.

- API, tenant and data lifecycle with `python -m pytest -q` including PostgreSQL integration, migrations against clean and pre-existing fixtures, queue retries and worker fencing.
- Analyzer with `npm run test:analyzer` for golden outputs, import/cycle rules, npm locks and advisory, compatibility and comparison. Benchmark using `npm run benchmark:analyzer` against fixed fixture sizes with cold, warm and concurrency cases.
- Compose with `docker compose config` and `docker compose up --build -d`, checking health, one labeled demo, no credential exposure and teardown on dedicated development systems.
- UI with `npm run lint`, `npm run build` and `npx playwright test`. Smoke test mobile/narrow viewport, keyboard and readable statuses, normal triage, insufficient baseline, partial/error states, and two-tenant route denial.
- Before GitHub release, recorded signed fixtures and one authorized sandbox installation with endpoint/token evidence, successful scan, webhook redelivery or recovery, revocation and unsupported PR cases. Before private pilot, benchmark actual capacity, verify paid-provider boundaries with synthetic source, restore in isolation and record purge SLA outcomes.

## Leading risks and decisions

| Risk | Mitigation or decision |
| --- | --- |
| Pilot repos use Python or a different lockfile | Confirm with an eligible repo or authorized metadata during pilot qualification. Commit to one slice at the approval gate |
| Beta sandbox cannot satisfy region, content handling, limits or deletion | Qualify before private input, retain synthetic development path and recost a Linux isolation alternative before deployment |
| No useful recommendation in first review | Test seeded fixture and existing-tool task pairs. Use adjudicated findings and track scan-without-finding rates |
| Job queue or parser bottleneck | Instrument end-to-end before sizing, maintain small concurrency and benchmark leases and quota behavior |
| Advisory coverage or false resolutions undermine trust | Pin index/coverage, preserve unknowns and test semantics through fixture revisions |
| Buyer or setup friction blocks adoption | Separate lead, security admin and budget owner signals. Validate demand and buying process in pilot |
| Restore revives stale evidence | Quarantine restores, replay verified state and discard restored private data when revocations cannot be reconstructed |

Decide architecture and first language, acceptable hosting/processing region and sandbox fallback, identity provider and guided authorization, retention targets, and pilot access criteria. Defer GitLab, broader rules and languages, public GitHub comments/checks, test execution, coverage import, AI and billing. Complete all phase gates with results, test evidence, docs updates and known limitations before advancing to the next release scope.

See [workspace audit](COMPREHENSIVE_AUDIT.md), [product requirements](PRODUCT_REQUIREMENTS.md), [technical architecture](TECHNICAL_ARCHITECTURE.md), [analysis design](ANALYSIS_ENGINE_DESIGN.md) and [security model](SECURITY_MODEL.md).
