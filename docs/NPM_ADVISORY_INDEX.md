# Offline npm advisory index

DevMind can check exact resolved versions in a root npm v3 lockfile against a locally refreshed, public advisory index. The analysis runtime sends no package names, versions, lockfiles, or source to a lookup service. The operator refresh process downloads a fixed public feed separately from all scans.

## Refresh and mount

Use Python 3.12 with the backend requirements installed. From the DevMind root, choose a local directory readable by the API and worker containers:

```powershell
$env:PYTHONPATH = 'backend'
$env:DEVMIND_ADVISORY_DIR = '<absolute local advisory cache directory>'
python -m devmind.advisory_cache --directory $env:DEVMIND_ADVISORY_DIR
```

The default refresh fetches the official OSV npm ecosystem ZIP. For an independently downloaded copy of the same official artifact, pass `--archive <path>`. An alternative is the reviewed subset of the official GitHub Advisory Database in OSV format:

```powershell
git clone --depth 1 --filter=blob:none --sparse https://github.com/github/advisory-database.git <local-checkout>
git -C <local-checkout> sparse-checkout set advisories/github-reviewed
python -m devmind.advisory_cache --directory $env:DEVMIND_ADVISORY_DIR --reviewed-directory '<local-checkout>/advisories/github-reviewed'
```

Refresh the trusted checkout before subsequent imports. With the GitHub App settings configured, mount the cache read-only into the API and trusted worker:

```powershell
docker compose -f compose.yaml -f docker/github.compose.yaml -f docker/advisories.compose.yaml up -d --build --wait
```

A refresh writes a normalized content-addressed index and atomically updates the selection manifest. Keep artifacts available until jobs that reference them have finished. The 48-hour admission clock measures time since a successful refresh or operator import. It does not establish how recently an upstream advisory was published. Missing or expired data leaves advisory coverage unavailable. The parser receives a bounded copy of the exact selected index and runs without networking. It validates the digest before matching.

## How to read results

- The scan key includes the advisory index digest and analyzer revision. A new snapshot of the advisory data can trigger a new scan of the same source SHA. Unchanged digest, analyzer revision and SHA reuse the same result. Baseline comparisons use the same index version to prevent provider changes from appearing as source remediation.
- The matcher handles published exact versions and npm ecosystem intervals with valid SemVer boundaries, including inclusive last-affected and exclusive fixed or limit events. A limit is never presented as a fixed release. Withdrawn records are skipped. A package linked from a private registry, unverified alias, unsupported entry or unsupported advisory range can leave coverage partial.
- Evidence shows the exact installed version and lockfile location, advisory ID, match basis, index digest and published fixed versions when available. Severity uses an upstream published label when recognized and otherwise stays unknown. A result means the package version matched the reviewed data. Exploitability of a particular deployment remains outside this analysis.
- The fixture demo retains its synthetic advisory data. No provider data is committed to the DevMind repository. The public dataset remains subject to its upstream attribution and licensing.

## Rehearsal results

On 2026-12-02 the default OSV ZIP request returned HTTP 403 in the local environment. A reviewed checkout of GitHub Advisory Database at revision `d9bc18eacb` produced 3,278 normalized npm entries across 2,143 package names. The index was 362,371 bytes and was accepted by the network-disabled parser after digest validation. A two-version synthetic lockfile smoke against one official advisory produced one match for the affected version and zero for the updated version. A separate smoke parsed 23 files in the public DevMind archive at `424ab6e`. That scan used the full reviewed index and found no matching advisory among its supported resolved dependencies. The report remained partial because of unsupported lockfile entries and unresolved imports. Both rehearsals used local files. The GitHub App installation itself remains unverified.

[OSV ecosystem data](https://google.github.io/osv.dev/data/) · [OSV schema](https://ossf.github.io/osv-schema/) · [GitHub Advisory Database](https://github.com/github/advisory-database)
