# DevMind product requirements

Phase 0 proposal, 2026-12-02. DevMind helps a technical lead select the next repository-level improvement and verify it after a change. The workflow is selected repository → immutable commit scan → evidence-backed triage → comparable baseline.

## Audience and jobs

| Role | Job | Hypothesis to validate |
| --- | --- | --- |
| Engineering manager or CTO, buyer | Decide whether and where to fund maintenance and review progress | Pays for fewer hours spent in review and demonstrable remediation |
| Technical lead, champion and likely Owner | Select a repository, check scan coverage, prioritize and review fixes | Uses DevMind during a recurring maintenance review |
| Senior developer, Member | Reproduce observations, acknowledge or dismiss, propose a fix and check the next scan | Trust increases when evidence and verification steps are auditable |
| Stakeholder, Viewer | Read results and limitations | Can inspect progress without changing triage |

Initial recruitment hypothesis is small to midsize GitHub teams maintaining active TypeScript or Python repositories. Start with one active TypeScript repository per workspace. Behavior and organization-level outcomes are the unit of analysis. Individual scoring and employee surveillance are excluded.

## MVP journeys and screens

1. **Connect and scan.** During a guided pilot, an Owner installs the read-only app for one selected repository. Show requested permissions and data handling before connection. Verify the binding, show queued/fetching/analyzing and terminal or retry states, and display branch, SHA, scan freshness and limits. Members can request a rescan of the current default-branch SHA, subject to quota. Demo opens a visibly labeled synthetic repo and runs the same analyzer without GitHub credentials.
2. **Prioritize.** The repository overview shows severity and confidence, coverage and exclusions, and a findings backlog with filters and available ranking factors. Retain all supported security findings and keep triage state visible in totals and filters. A finding opens line or symbol evidence at the pinned SHA, rationale, remediation, verification and rule version. Owners and Members can acknowledge, dismiss with reason, or reopen. Each transition records the actor and time.
3. **Explore imports.** The graph exposes local edges and cycles with a keyboard-accessible node/edge list, filters and unresolved-import totals. Show exclusions and incomplete graph evidence.
4. **Verify change.** Choose an eligible default-branch baseline. Show new, recurring, resolved and unverified findings with comparison coverage and the reason a baseline is ineligible. A later PR screen shows verified base/head SHAs, module and test-file changes, eligible finding deltas and partial coverage. Analysis stays in DevMind.
5. **Handle gaps.** All screens support narrow viewports, keyboard navigation, visible focus, meaningful loading announcements, retry actions where permitted, and empty states for no repo, no baseline, no eligible findings and unavailable data. Status uses text as well as color. Evidence and exclusions explain displayed metrics.

## Pilot and commercialization

Recruit 5 design-partner teams for a proposed four-week pilot, one repo per workspace. Include at least 3 teams with an existing quality/security tool. Ask the lead and buyer separately about the last maintenance decision, incumbent setup, installation eligibility and budget authority. Use 30 reviewed findings across at least 4 repos, stratified across all three rule families where present, and 10 attempted remediations across at least 3 teams. Track denominators, declines, unsuccessful connections, scan failures and elapsed time. Report per-rule results and raw counts. Treat sparse strata as inconclusive.

| Measure | Initial target and counting rule |
| --- | --- |
| Time to first evidence | Median ≤10 min from verified connection to first evidence-backed finding for eligible repos with findings. Report connected repos with zero findings, incomplete scans and timeouts separately plus elapsed time to first completed scan for every repo |
| Reviewer acceptance | ≥70% of sampled findings judged accurate and worth triage by the assigned reviewer. Count unresolved reviews separately and disclose missingness and disagreement. Double-review a subset of 10 |
| Fix verification | ≥8 of 10 attempted remediations yield a comparable follow-up scan where reviewers can verify whether the condition cleared. Record failure and unresolved cases |
| Return and buying intent | At least 3 of 5 teams complete a second review and 2 budget owners agree to a follow-up on a concrete paid offer. Record objections and actual commitments separately |

Test an illustrative USD 49 versus USD 99 monthly workspace offer in interviews, with one active repo and a documented scan quota. These are research anchors. Ask buyers what budget it replaces or complements, how procurement works and whether data residency or payment rails block purchase. Use paired timed tasks on the same repo and SHA with alternating order where feasible. Compare incumbent alone with incumbent plus DevMind and record task time, evidence quality and erroneous resolutions. Deployment, payment feasibility and willingness to pay are open.

## Competitive research

Official sources reviewed 2026-12-02. Buyer profiles, adoption friction and pilot opportunities are inferences from the documented workflows.

| Product | Workflow overlap | Likely buyer and adoption considerations | Pilot comparison |
| --- | --- | --- | --- |
| SonarQube Cloud | Branch and PR code analysis, issues, new-code focus and quality gates | Quality/engineering lead. Import a repository, configure analysis when needed and agree on a new-code definition | Measure whether a lead can choose and verify an import-cycle or oversized-function fix faster with DevMind's commit-pinned evidence review. [Quality gates](https://docs.sonarsource.com/sonarqube-cloud/standards/managing-quality-gates/introduction) · [First analysis](https://docs.sonarsource.com/sonarqube-cloud/getting-started/first-analysis) |
| CodeScene | Hotspots, Code Health changes and PR delta analysis | Engineering lead managing technical debt. Historical activity affects hotspot usefulness and PR automation has integration setup | Closest prioritization comparison. Give both tools the same changed modules and check action selection time, reviewer agreement and clarity of baseline limitations. [CodeScene 6.0.33 Delta Analysis](https://docs.enterprise.codescene.io/versions/6.0.33/guides/delta/automated-delta-analyses.html) |
| GitHub Code Security | Native CodeQL alert triage and dependency review in GitHub | AppSec or GitHub admin. Private/internal setup depends on licensing and repository or organization policy | Keep the native security workflow. Test whether a lead can review maintainability changes and exact-version advisory evidence in one maintenance session. [Repository security quickstart](https://docs.github.com/en/code-security/getting-started/quickstart-for-securing-your-repository) |
| Snyk | Repository import, dependency monitoring, PR checks and remediation workflows | AppSec or platform lead. SCM integration and team access scopes require configuration | Compare supported package-version evidence and whether combining it with maintainability findings improves the recurring review. Preserve existing security tooling. [Developer tooling](https://docs.snyk.io/developer-tools/overview) · [Snyk Monitor](https://docs.snyk.io/developer-tools/snyk-cli/commands/monitor) |

A focused hypothesis is that leads can run a weekly evidence review across maintainability and dependency findings, then verify fixes against a specific baseline with low setup. Incumbents overlap substantially and this advantage requires pilot evidence.

## Later milestones and boundaries

Defer GitLab, additional languages and lockfiles, custom architecture rules, broad analyzer integration, richer trends, flaky-test analysis, mutation testing, public GitHub output, AI and billing. Add trusted CI coverage artifacts only with commit provenance and explicit unknown state for missing coverage. Coverage remains a distinct metric from test effectiveness. Customer tests never run on the analysis host.

See [architecture](TECHNICAL_ARCHITECTURE.md), [analysis design](ANALYSIS_ENGINE_DESIGN.md) and [roadmap](IMPLEMENTATION_ROADMAP.md).
