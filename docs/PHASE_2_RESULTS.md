# DevMind Phase 2 handoff

Observed 2026-12-02 (Asia/Tehran). The public sandbox integration has been implemented and exercised with recorded-style provider responses and a real public GitHub archive. Live authentication against a registered DevMind GitHub App requires an operator-owned installation.

## Implemented

- One opt-in public repository per local sandbox workspace. A GitHub user token from device authorization is used once to prove repository admin access. The local owner key separately guards the sandbox dashboard and mutations.
- The API checks the installation belongs to the configured GitHub App, is active, uses selected repositories and grants only metadata/contents read. A short-lived token is requested for one numeric repository ID and verified through the installation repository list.
- Initial enrolment and manual scans resolve the current default branch to an immutable Git SHA. A repeat request for the same SHA/epoch/profile reuses the active or completed job. A scan on a different SHA uses a different analysis job. The dashboard shows the requested snapshot and source paths linking to that SHA.
- The trusted worker receives the bounded gzip stream only from GitHub's dedicated codeload host after validating the API redirect. Authorization is stripped at the host boundary and signed archive URLs are refused. The parser runs in the existing networkless container, reads the archive in memory without extraction, and analyzes the TypeScript AST without running project scripts. The source digest is stored with the result. The routing exchange removes the archive after the attempt and has a stale-file sweep.
- Polling, pre-fetch and pre-publication checks validate selected repository access. Expired access verification hides findings. Disconnect increments the epoch and cancels outstanding jobs. Reassignment requires new proof, and a previous epoch's results stay inaccessible through the API.
- Public dependency advisory coverage is explicitly partial because the live npm advisory index is pending. The synthetic fixture still scans against its checked-in advisory data. No package coordinates are sent to a third party.

## Evidence

| Check | Result |
| --- | --- |
| Public provider request | GitHub's repository-contents archive endpoint for `429a8c7bf8761ae35807d8406b7a7d1dc9df4066` returned a redirect to codeload at the same SHA |
| Parser, database and queue smoke | The actual public archive of that commit passed through the local PostgreSQL queue, trusted worker and isolated parser with simulated App authorization. The result was partial with 17 parsed files and 4 source findings. The transient archive was removed and the API hid the scan after disconnect |
| Automated backend and analyzer | 7 Python tests passed, including a real signature check over a synthetic App JWT, scoped permission and repository checks, rejected private repositories and foreign redirect hosts, rate-limit handling, disabled/owner-only access, same-SHA deduplication, and stale/revoked access. 6 Node tests passed, including bounded archive validation and fixture analysis |
| Web runtime | Production build and type checking passed. The browser suite covers both sandbox setup state and a simulated connected view, SHA-pinned source links, disconnect and the existing mobile fixture workflow |
| Unavailable | No DevMind GitHub App registration or credentials were configured in this workspace. A live selected installation, admin approval, token scope verification against it and provider-driven revocation remain to be tested end to end |

The checked-in [sandbox setup guide](GITHUB_SANDBOX_SETUP.md) lists the short operator steps and the live acceptance checks. Webhook intake, PR metadata, hosted identity, real advisory sync and private repository ingestion remain separate gates. The local loopback sandbox owner key supports development only. Hosting requires approved identity, isolation, source handling, and retention controls.
