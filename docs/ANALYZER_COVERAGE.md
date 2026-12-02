# Analyzer 1.1 coverage verification

On 2026-12-02 both analyzer revisions processed the same public DevMind archive at `424ab6eea5716465a31b3db1b4a7721b02191683` with advisory index `osv-npm-v1-bf8dd861433a394e73a77966f740cebd157fc8e98b2fac87a56513ec38d99995`.

| Result | Analyzer 1.0.0 | Analyzer 1.1.0 |
| --- | ---: | ---: |
| Eligible source files parsed | 23 of 23 | 23 of 23 |
| Coverage diagnostics | 5 | 0 |
| Source findings | 6 | 6 |
| Matching npm advisories | 0 | 0 |
| Outcome | Partial | Complete |

Analyzer 1.1 recognizes existing local CSS imports by exact repository path. That is evidence of a resolved stylesheet reference. CSS content remains outside the TypeScript and JavaScript dependency graph. An absent stylesheet continues to produce a diagnostic.

For a root npm v3 lockfile, a workspace requires a matching declaration in the root manifest and a workspace manifest matching its lockfile identity. A linked workspace additionally requires an exact local target and package name in the root lockfile. The new report counted one CSS reference, two workspace packages and two verified local links. Workspace path patterns support exact segments and literal single-segment `*` wildcards. Unverified links, unsupported patterns, malformed entries and unresolved imports remain coverage gaps. Advisory matching continues for verified registry dependencies nested under workspaces.

The job identity includes the analyzer and advisory revisions. The same source SHA can receive a new scan when either revision changes. Existing admitted jobs retain the analyzer they were assigned, and stored reports remain readable. Update API, worker and parser together so they share the request format. Default-branch comparisons require matching analyzer and advisory revisions.

“Complete” in this rehearsal covers the analyzer’s supported inputs at the exact snapshot and advisory index. The test used a downloaded public archive and public advisory data. It did not validate a live GitHub App installation.

[npm workspaces](https://docs.npmjs.com/cli/v11/using-npm/workspaces/) · [npm lockfile format](https://docs.npmjs.com/cli/v11/configuring-npm/package-lock-json/)
