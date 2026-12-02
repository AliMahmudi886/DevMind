# DevMind Phase 1 handoff

Observed 2026-12-02 (Asia/Tehran). The local workflow uses two checked-in TypeScript fixture revisions and a fixed synthetic npm advisory index. The parser performs a real AST and lockfile analysis. Both revisions parsed all three eligible source files.

| Revision | Pinned SHA-256 fixture digest | Findings | Import edges |
| --- | --- | ---: | ---: |
| Baseline | `0442b8749c142c06690793f2bc1236c2cfec13fa6355e5f2a89f8bcfebbbc684` | 3 | 2 |
| Remediated | `530ee3644f205363fba455be418b2cb3c24a76e2b55b3d0e9227ab7af268d34d` | 0 | 1 |

The baseline identifies a 64-line function in `src/orders.ts`, a two-module static import cycle and a v3 lockfile entry for `fixture-lib@1.2.0` matching `FIXTURE-001`. The remediated fixture yields three resolved findings. The API test also verifies that the same missing findings are all unverified when current coverage is partial.

## Verification

- `npm run test:analyzer` passed four tests for expected output, deterministic fingerprints, remediated output and explicit diagnostics.
- `npm run typecheck` and `npm run build` passed.
- `python -m devmind.migrate` applied the SQL migrations on PostgreSQL 16. Repeating the migration runner preserved applied versions. The runner uses a transaction lock and separate migration credentials.
- `python -m pytest -q backend/tests` passed four PostgreSQL-backed API tests, including non-owner roles, pooled tenant context, cross-tenant read/write policy, unauthorized dispatch, malformed scan inputs, live worker publication and triage. Starlette emitted a test-client dependency deprecation warning.
- `npm run test:ui` passed the Chromium-based Microsoft Edge workflow at a 390 px viewport. It covered a keyboard skip link, scan requests, evidence triage, a dismissal reason, reopen, import graph, coverage and comparison. It checked the page for horizontal overflow.
- `docker compose config -q` passed. Local verification ran PostgreSQL and the parser as Docker containers, with Next.js, FastAPI and the trusted worker running on Windows. Inspection confirmed the parser ran as UID 10001, with network mode `none`, a read-only root filesystem and a 256 MiB memory limit. The full local image build encountered registry failures on Docker's network. The first hosted CI run built and started a clean Compose stack and passed the PostgreSQL-backed API tests. The browser step exposed an unsupported Ubuntu 26.04 runner image for the pinned Playwright version. CI now specifies Ubuntu 24.04.

## Benchmark

`npm run benchmark:analyzer` ran 20 samples per size and cache mode on Windows, Intel Core i5-12400, Node 22.18.0. Byte totals include the lockfile. Cold means the first scan of a unique fixture copy in a fresh process. Warm means repeat scans of one copy in fresh processes. The operating system's filesystem cache was uncontrolled. RSS is the child process's maximum resident set. The process time includes startup. Fixture trees were generated as acyclic import chains, so these results cover the AST and graph work without modeling representative customer histories.

| Files | Actual bytes | Mode | Analyzer p50 / p95 (ms) | Process p95 (ms) | Peak RSS p95 (MiB) |
| ---: | ---: | --- | ---: | ---: | ---: |
| 100 | 520,298 | Cold | 97.75 / 114.14 | 687.46 | 86.55 |
| 100 | 520,298 | Warm | 100.09 / 118.80 | 623.30 | 86.66 |
| 1,000 | 8,388,298 | Cold | 655.68 / 712.00 | 1,181.21 | 103.16 |
| 1,000 | 8,388,298 | Warm | 692.83 / 801.87 | 1,318.84 | 103.24 |
| 4,000 | 52,428,298 | Cold | 2,562.96 / 2,912.42 | 3,448.70 | 149.65 |
| 4,000 | 52,428,298 | Warm | 2,649.05 / 3,111.25 | 3,693.61 | 149.65 |

Each run finished with complete coverage and produced the expected stable digest. Docker startup, archive transfer, queue latency under concurrency and host pricing remain capacity measurements for the connected workflow.

## Approved scope and remaining gates

- The fixture build uses a checked-in snapshot digest per revision, a daily admission quota and one active job per repository. Analyzer reports must match the admitted digest before publication. Application code uses a small versioned SQL migration runner. The proposed production migration tooling remains open.
- Authentication in this demo uses one fixed local member; the topology binds to loopback. Next require proper sign-in and authenticated GitHub owner proof. The demo accepts no remote fixture requests or source archives.
- GitHub installation, anchored GitHub source URLs, webhook intake, upstream advisory syncing, raw archive safety and revocation tests remain Phase 2/3 work. Hosted per-attempt isolation and approved source-retention policy gate any processing of private repository source.
- CI, the analyst-facing UI and all input formats should be exercised again on the first authorized GitHub connection. See the [security model](SECURITY_MODEL.md) and [implementation roadmap](IMPLEMENTATION_ROADMAP.md).
