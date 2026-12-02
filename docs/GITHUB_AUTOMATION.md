# GitHub automation and baseline comparison

DevMind supports optional webhook intake for the existing selected public sandbox and manual comparison of completed scan reports. The [public sandbox setup](GITHUB_SANDBOX_SETUP.md) remains the prerequisite for a live test.

## Enable the sandbox automation

Set `DEVMIND_GITHUB_AUTOMATION=1` on the local operator shell and set `DEVMIND_GITHUB_WEBHOOK_SECRET` to an independently generated high-entropy secret of at least 32 characters. Restart the existing stack with its GitHub Compose override to apply the two settings. The receiver is `POST /api/github/webhook` on the web entry point. To test real deliveries, provide an HTTPS entry point whose routing allows only that endpoint, then configure the same secret and enable **Push** on the GitHub App. The two installation lifecycle notifications are supplied by GitHub App subscriptions automatically. Keep the loopback dashboard behind its existing boundary.

A GitHub delivery is checked against the raw body with HMAC-SHA256, limited to 2 MiB and acknowledged after transaction commit. The database retains bounded metadata and a body digest for duplicate detection. It does not retain the raw delivery or the signature. Processed and obsolete deliveries age out after seven days. Only events for the selected installation and repository can trigger scans. A push is a wake-up signal. The worker asks GitHub for the current default branch and its exact SHA, which avoids running an old or reordered payload as the current head. Healthy idle workers check the mailbox about every five seconds and poll current access and the opted-in branch head about every 30 seconds. Provider errors and quota delays can extend those times.

An authenticated removal from the selected installation immediately hides results pending a provider check. Verified loss of access invalidates the epoch and cancels outstanding work. A delayed removal for an installation that still grants access can only cause a temporary recheck. The existing public-only, read-only scope remains in force. Webhook delivery and source credentials use separate secrets.

## Compare scanned snapshots

Open **Comparison** in the GitHub sandbox and choose a scanned baseline for the displayed head. The API requires both snapshots in the same repository connection epoch and branch, comparable analyzer/compiler/advisory versions, and GitHub confirmation that the selected baseline commit is the head's ancestor. Diverged or inaccessible history gives an explicit unavailable state.

The page shows counts for new, recurring, resolved and unverified findings. A missing finding is unverified when either report is partial. Public sandbox scans remain partial when their [local npm advisory index](NPM_ADVISORY_INDEX.md) is missing or expired.

## Verification and release gates

The automated suite exercises signature, payload size, duplicate delivery IDs and bodies, out-of-order pushes, missed-delivery poll recovery, stale access, selected repository boundaries, verified ancestry, diverged history, and partial comparisons. A live test still needs the operator-owned GitHub App installed on one authorized public repository and an approved HTTPS webhook path. Inspect test delivery history, trigger a small commit, check the exact SHA and compare it with an earlier scan, then remove repository access and confirm results stop displaying.

This milestone covers roadmap D6 and D7. See [read-only PR context](GITHUB_PULL_REQUESTS.md) for D8 and its separate Pull requests read approval. Private repository ingestion remains outside the public sandbox.

[GitHub signature validation](https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries) · [GitHub webhook event payloads](https://docs.github.com/en/webhooks/webhook-events-and-payloads) · [GitHub commit comparison](https://docs.github.com/en/rest/commits/commits#compare-two-commits)
