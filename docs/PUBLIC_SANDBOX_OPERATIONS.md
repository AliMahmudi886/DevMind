# Public sandbox pilot operations

Roadmap D9 preparation, 2026-12-02. Use the existing public sandbox to rehearse operator controls. Hosted identity, a live authorized App installation, private source handling, provider backup terms and real pilot measurements remain release gates.

## Observe the sandbox

The sandbox worker writes a database heartbeat every ten seconds while idle. The isolated parser updates its own marker on the shared exchange, without networking or credentials. A long-running worker operation can delay the heartbeat. Missing markers and stale observations are reported as unknown, stale or unverified.

An operator can opt into `GET /api/ops/status` using a dedicated `DEVMIND_OPERATOR_KEY` of at least 32 characters sourced from the local operator secret store. The endpoint returns queue and delivery counts, oldest queued age, expired leases, recent failure and revocation counts, last purge time and worker/parser health. It returns no repo names, source data, triage notes, credentials or job IDs. Keep this endpoint on loopback. If using a public webhook ingress, route only `POST /api/github/webhook`.

```powershell
$headers = @{ Authorization = 'Bearer ' + $env:DEVMIND_OPERATOR_KEY }
Invoke-RestMethod -Headers $headers -Uri 'http://127.0.0.1:3000/api/ops/status'
```

When a queue builds up, compare the oldest queued age with worker heartbeat, expired leases and pending deliveries. Inspect the local logs for the affected component and check GitHub rate-limit or permission errors. One public workspace admits at most 100 jobs per UTC day and one active job per repository. Busy or exhausted admission rolls back the proposed head update. Close real support incidents with observed timings and counts. Keep credentials and customer evidence out of the run log.

## Stop access and verify cleanup

- Disconnect locally or remove the repository from its authorized GitHub App installation. A signed removal immediately hides evidence pending provider verification. Confirmed loss invalidates the epoch and cancels outstanding jobs even if the notification is still pending. Reconnect requires admin proof and a new epoch.
- The worker runs retention maintenance every five minutes when healthy. After 24 hours it purges prior-epoch jobs and linked scan results and triage from a disconnected binding. After a successful reconnect, old-epoch data is already eligible for purge. The inactive binding retains a numeric repository tombstone and epoch while its name, branch and installation metadata are removed. A maintenance run processes at most 500 job rows before its next pass.
- Active sandbox findings expire after 90 days. Terminal jobs without results age out after 30 days. Processed or obsolete deliveries normally expire after seven days. The local audit window is 90 days. Append-only audit records contain action, service role, time and a job UUID or aggregate item count where applicable. Evidence deletion in PostgreSQL has its own lifecycle from provider backups.
- Confirm that a revoked result stops serving immediately, then inspect the deletion receipt and counts after the retention window. Provider-specific backup expiry, isolated-host cleanup and recovery time targets need verification before private data is admitted.

## Rehearse database recovery

```powershell
python ops/rehearse_recovery.py
```

The rehearsal launches a uniquely named, disposable PostgreSQL 16 container with no network. It seeds synthetic scan, triage and delivery rows, takes a logical dump, restores into a database named `devmind_restore_<12 lowercase hex>`, and applies `ops/quarantine_restore.sql`. It checks that restored findings, triage, delivery records and jobs are discarded, a quarantine receipt is created, both app roles are refused a database connection, and the synthetic source database is unchanged. The script destroys only its own container and volumes.

The quarantine script refuses the source database name. Use it only in an isolated restore environment with serving and workers stopped. DevMind also rejects connections opened to restore-prefixed databases or databases marked as quarantined. For this rehearsal, there is no independent authoritative revocation ledger, so every restored GitHub binding is invalidated and its data discarded. A production recovery procedure and retention of managed backups need their own approved rehearsal.

Local evidence on 2026-12-02 used Docker and a single synthetic report. Dump, restore and quarantine took **2.33 seconds**, two application roles were blocked, and zero restored reports remained servable. This is a functional rehearsal on a tiny fixture. Real workload capacity, provider restore time and pilot demand are unmeasured.

[PostgreSQL logical backup](https://www.postgresql.org/docs/16/app-pgdump.html) · [PostgreSQL restore](https://www.postgresql.org/docs/16/app-pgrestore.html)
