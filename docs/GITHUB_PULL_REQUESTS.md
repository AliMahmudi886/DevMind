# Read-only GitHub pull request context

The GitHub sandbox can show an immutable PR comparison for its selected public repository. Pull request context is opt-in. The [public sandbox setup](GITHUB_SANDBOX_SETUP.md) and live installation approval remain prerequisites.

## Enable the PR view

1. In GitHub App settings set repository permission **Pull requests: Read-only**. The account or organization owner approves the new installation permission. Keep the installation restricted to the selected public sandbox.
2. Set `DEVMIND_GITHUB_PR_CONTEXT=1` in the local operator shell and restart the API with the existing GitHub Compose override. In the GitHub sandbox dashboard, open **Pull request**, enter a number from the selected repository and choose **Load PR**.
3. For live acceptance, try one same-repository PR and one PR from a fork. Review the exact base, merge-base and head SHAs. Compare a removed file link against the merge base, and an added or adjusted file link against the head.

The existing default-branch scan and webhook worker still request only Contents and Metadata read, even when the App installation has approved PR read. Opening the PR view requests a read-only token scoped to the selected public repository for that operation. DevMind reads PR metadata and the commit comparison through GitHub’s REST API. Results stay in the dashboard and the operation creates no GitHub comments, checks or other writes.

## Interpreting the result

- The PR view uses verified PR base and head commit SHAs to identify the merge base, then compares the merge base with the exact head. It rechecks the PR metadata before showing file results. Forks, missing commits, a changing PR head, inconsistent metadata and diffs capped by GitHub appear as partial results.
- Module totals count changed TypeScript and JavaScript paths. Test-file totals use path naming conventions such as `tests/` and `*.test.ts`. If GitHub truncates the file list, both totals cover only the visible subset.
- Each file has independent baseline and head coverage. The states are absent, excluded by analysis, unscanned, scanned with no findings, and scanned with findings. Source and finding links point to the exact snapshot and include line anchors for evidence when available.
- Finding changes use compatible scan reports already stored for the exact merge base and PR head in the current repository access epoch. The PR view does not enqueue source scans. If no comparable reports exist, metadata and file changes remain visible while finding comparison is unavailable. Missing evidence on truncated or partial reports and ambiguous renamed paths cannot become resolved findings.
- Tests exercised same-repository PRs, forks, unavailable commits, moving heads, truncated diffs, SHA-pinned evidence links, optional permissions and the mobile dashboard using simulated provider responses. A real App installation with owner approval is still required to validate live PR access.

[Get a pull request](https://docs.github.com/en/rest/pulls/pulls#get-a-pull-request) · [Compare two commits](https://docs.github.com/en/rest/commits/commits#compare-two-commits)
