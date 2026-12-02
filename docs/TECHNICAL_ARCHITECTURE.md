# DevMind technical architecture

Phase 0 proposal, 2026-12-02. Start with a modular monolith, one supported analyzer stack and one database. Run the web/API service and queue worker as separate processes. The parser runs in a separate disposable sandbox.

## System context

```mermaid
flowchart LR
  User[Workspace user] --> Web[Next.js UI and FastAPI API]
  User --> IdP[External OIDC identity provider]
  IdP --> Web
  GitHub[GitHub App webhook and REST API] --> Web
  Web --> DB[(PostgreSQL)]
  Worker[Private job worker] --> DB
  Worker --> GitHub
  Worker --> Parser[Ephemeral analyzer sandbox]
  OSV[OSV public advisory feed] --> Worker
```

## Scan data flow

```mermaid
sequenceDiagram
    participant A as API
    participant D as PostgreSQL
    participant W as Fetch and job worker
    participant G as GitHub
    participant P as Offline parser
    A->>D: Durable trigger and tenant-scoped job
    W->>D: Claim lease and read active binding
    W->>G: Fetch authorized repository at pinned SHA
    W->>P: Transfer opaque bounded archive and analyzer profile
    P-->>W: Bounded typed evidence, coverage and lookup candidates
    W->>W: Match candidates against local advisory index
    W->>D: Validate, recheck access and atomically publish
    A->>D: Read findings, triage and comparable baseline
```

## Components and storage

| Boundary | Ownership and data |
| --- | --- |
| Next.js UI | Tenant-aware screens, keyboard-accessible graph and same-origin API. No provider credentials or browser-side authorization decisions |
| FastAPI with Pydantic and SQLAlchemy | Server-side session checks, workspace workflows, webhook verification, triage and status. Alembic migrations executed under a distinct migration role |
| Trusted Python worker | Claims tenant-scoped jobs, retrieves GitHub source through a bound installation, controls disposable parsers, queries the local advisory index and writes verified evidence. No customer scripts run here |
| Fixed-image Node/TypeScript analyzer | TypeScript compiler AST, graph and lockfile extraction. Receives only input archive and profile. No GitHub, database, deployment or device credentials. No outbound network |
| PostgreSQL | OIDC identities, memberships, installation/access bindings, normalized webhook intake, job state, immutable results, triage and usage. Persist bounded evidence and aggregates; ephemeral storage holds source. No source archive bucket in MVP |

Use same-origin TLS and a reverse proxy for Next.js and FastAPI. Build project code into pinned images. On a developer machine after approval, Docker Compose provides the web, worker and PostgreSQL services. Use a disposable network-disabled parser with synthetic inputs. Keep Docker daemon access outside request-handling processes. On hosted pilot, one web service, one private worker, managed PostgreSQL and a short-lived network-disabled parser sandbox per scan. Candidate Render Sandboxes are public beta. Validate region, end-to-end file transfer under deny-all, image pinning, deletion, crash recovery and data-processing terms with synthetic data before private material. If that environment fails, qualify an isolated Linux worker host with a narrowly scoped job runner and recost. Local Compose results alone cannot satisfy that gate. [Render sandbox capabilities](https://render.com/docs/sandboxes) · [Oregon launch availability](https://render.com/blog/introducing-render-sandboxes)

## Identity, storage and authorization

Invite-only OIDC sign-in uses issuer and subject as identity and server-managed sessions. Workspace membership links identity to one role. Owner maps to workspace admin, manages membership and connections, and can request scans and triage. Member requests scans and triages. Viewer reads. Repo access further requires an active repo binding. A GitHub App installation authenticates worker access to GitHub independently. The [security model](SECURITY_MODEL.md) defines the guided pilot binding ceremony.

Key tables: `identities`, `workspaces`, `memberships`, `installations`, `repositories`, `repository_bindings` with access epoch and default branch, `deliveries`, `snapshots`, `jobs`, `runs`, `findings`, `evidence`, `triage_events`, `usage_reservations` and `audit_events`. Snapshot identity is tenant + repo ID + immutable SHA. Each run also records branch/ref observed, profile digest, analyzer/tool versions, advisory revision, result status and coverage. Use composite tenant/repo foreign keys down to evidence and triage. Global provider IDs route verified events into constrained bindings, and a partial uniqueness constraint prevents the same GitHub repo from being actively assigned to multiple pilot workspaces. Triage history is append-only per tenant, repo, branch lineage and comparable fingerprint. Scan results remain immutable during triage.

Enable and force PostgreSQL row-level security on tenant data in addition to composite constraints. Use transaction-local tenant context with non-owner, non-bypass API and scoped worker roles. A separate restricted dispatch interface may claim jobs and return routing IDs only. Tenant writes always verify the job binding and lease. Connection pools must clear context between transactions. Tenant, repo, access epoch and full analyzer/config/format digest scope output reuse and any cache or future artifact key. Exports follow the same authorization and retention rules. [PostgreSQL row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)

## Job lifecycle and triggers

- Once a verified connect, authorized manual request or default-branch push is accepted, obtain the exact SHA from provider branch metadata or the signed event. Pin the run. For retries use the stored SHA. Push branch deletion, empty repos and out-of-scope refs get an explicit skipped or empty state. A default-branch reconciliation loop sweeps every 10 minutes initially and on every scan admission.
- For webhook intake, verify raw bytes, then atomically deduplicate, durably record normalized event fields and enqueue follow-up processing or apply a removal. The transport key is GitHub App identity + delivery GUID. Job key uses tenant, repo, access epoch, SHA and analysis profile digest. Branch observations link to a run separately. A routine repeat can reuse a successful same-key result. Explicit rescan after drift or transient degradation can start a new attempt under that logical key with no concurrent duplicate, and an updated advisory dataset produces a new profile digest.
- Start at one running job per repo, one per pilot tenant, two global sandboxes and 100 admitted scans per tenant per month. Reserve quota atomically with enqueue by locking the tenant-period counter, count each distinct admission once, and settle usage idempotently at terminal state. Internal retries share admission and consume separately recorded runtime. Retain at most one waiting **automatic** head request per repo and mark replaced requests superseded with no finding delta. Manual and initial jobs preserve their pinned requests subject to quota.
- Queued → leased → fetching → analyzing → publishing → complete/partial. Retryable errors such as timeout, 429/5xx, rate-limited 403 and sandbox interruption enter retry-wait. Respect upstream retry/reset headers, apply capped jittered backoff and cap at four total attempts and 24 hours. Terminal states include revoked/canceled, unsupported, bounded-input failure or exhausted retry. Unavailable advisory data yields partial unless an eligible pinned index is available.
- Claim with `FOR UPDATE SKIP LOCKED` and a 60-second lease with 15-second heartbeats. Use a monotone fencing token for atomic result publication and usage settlement. Recovery requeues expired attempts, cleans orphaned ephemeral work and prevents stale workers from publishing. Revalidate access epoch at claim/fetch/publish. Out-of-order events may add historical runs but only a verified current head updates the branch pointer. Branch change/force-push requires re-evaluating baseline ancestry. Access loss overrides late results. [PostgreSQL locking clause](https://www.postgresql.org/docs/current/sql-select.html)

## Decision records

| ID | Proposed decision | Alternative and revisit trigger |
| --- | --- | --- |
| ADR-01 | Next.js and FastAPI modular monolith with private worker, TS analyzer image | An all-TypeScript stack avoids interop, but a Pydantic API and a typed analyzer contract leave room for Python AST later. Revisit if maintaining two runtimes consistently slows delivery |
| ADR-02 | PostgreSQL job queue for pilot | Redis/Celery supplies broker tooling and worker routing but adds infrastructure, visibility timeout behavior and DB-to-broker coordination. Revisit if a measured queue lag or DB contention target fails for eligible workloads after tuning, e.g. p95 eligible claim delay >30 s without saturated parser capacity. [Celery Redis transport](https://docs.celeryq.dev/en/stable/getting-started/backends-and-brokers/redis.html) |
| ADR-03 | TypeScript/JavaScript with npm lockfile v3 first | Python AST is a viable slice if qualified pilot repos primarily use Python. Confirm repo and lockfile fit before implementing or scope expansion |
| ADR-04 | Minimal evidence in Postgres and transient archive; separate fetch and parse | Durable object storage becomes relevant only at measured volume or approved artifact import. Candidate hosted sandbox remains contingent on pre-private gates |
| ADR-05 | Invite-only OIDC and guided GitHub installation linking | Self-service GitHub ownership proof later; choose OIDC vendor after reviewing terms, identity egress and pricing |

## Monthly cost model

USD before tax. Rates reviewed 2026-12-02. Hosting comparison assumes Render Oregon (US), redacted logs and metrics via included Render dashboards. Local demo uses existing hardware and synthetic fixture. Pilot estimates 6 workspaces in capacity (5 recruited), 600 attempts/month, 5 GB database allocation and 18 GB metered outbound. Small cohort estimates 30 workspaces, 6,000 attempts/month (up to 3,000 admissions at an assumed two attempts per admission), 20 GB allocation and 40 GB outbound. Metered outbound includes UI/API and transfers to sandbox and external services where billed. Count billable transfers in the benchmark. Each hosted attempt is modeled at 60 CPU-seconds and 120 provisioned seconds, with a 1 CPU / 2 GB parser. Attempt counts include retries. Fix the assumptions with a capacity run before commitments.

| Monthly item | Local demo | Private pilot | Small paid cohort |
| --- | ---: | ---: | ---: |
| Workspace plan | 0 | 25 Pro | 25 Pro |
| Web/API service | 0 | 7 × 1 | 25 × 1 |
| Trusted worker | 0 | 7 × 1 | 25 × 1 |
| PostgreSQL compute | 0 | 19 | 40 |
| Database storage at $0.30/GB-month provisioned | existing disk | 1.50 | 6.00 |
| Parser at $0.12/CPU-hour + $0.038/provisioned hour | existing machine | 1.96 | 19.60 |
| Persistent source/object storage | 0 | 0 | 0 |
| Public outbound at $0.15/GB beyond Pro's 25 GB | 0 | 0 | 2.25 |
| Monitoring and standard log retention | local logs, 0 incremental | 0 incremental, 14 days | 0 incremental, 14 days |
| **Modeled incremental total** | **$0** | **$61.46** | **$142.85** |

Evidence and storage retention targets, seven-day Pro point-in-time recovery and no persistent source storage are detailed in the [security model](SECURITY_MODEL.md). Included database recovery and ephemeral parser filesystem are within listed compute/prices. Dedicated external uptime paging, OIDC vendor charges, domain, operator hours, local electricity/hardware, cross-region disaster recovery, taxes and sandbox transfer charges beyond modeled metered usage are excluded or unresolved. Add OIDC vendor base fee plus billable active users × unit price. Add any separate sandbox-transfer fees as billable GB × provider unit rate once metering and terms are confirmed. If monitoring needs external paging/logs, add base fee plus ingestion, retention and probe volumes × vendor rates. At twice the modeled runtime per attempt, parser costs are $3.92 and $39.20 before other effects. Service and DB sizing are hypotheses. [Compute and workspace rates](https://render.com/pricing) · [Sandbox pricing](https://render.com/docs/sandboxes-limits) · [Outbound bandwidth](https://render.com/docs/outbound-bandwidth) · [Log retention](https://render.com/docs/logging) · [Database recovery](https://render.com/docs/postgresql-backups)

Optional AI is disabled in this budget. Model its monthly cost as successful and retried calls × ((mean input tokens × input price + mean output tokens × output price) / 1,000,000) + inference gateway, any embedding/index fees and extra egress. Example volume assumptions: 500 pilot or 5,000 cohort calls with 2,000 input and 500 output tokens each. Vendor, unit prices and retention terms require separate approval before quoting.
