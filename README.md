# DevMind

DevMind helps engineering teams review repository findings backed by source evidence and verify changes against a previous scan. Phase 1 is an isolated local demo using a checked-in TypeScript fixture and a synthetic advisory index.

## Run the demo

Docker with Compose is required. From the repository root:

```sh
docker compose up -d --build --wait --wait-timeout 180
```

Open [DevMind](http://127.0.0.1:3000). Choose **Baseline fixture** and select **Run scan**. The report shows a dependency advisory, a large function and a static import cycle. Open a finding to inspect evidence and change its review state. Review the import graph and coverage. Then choose **Remediated fixture** and run it. Comparison shows the findings that cleared.

The demo binds to loopback. `DEVMIND_PORT` changes the web port if 3000 is occupied. No GitHub App, account credentials or model API key is needed. The fixed workspace and demo actor exist solely for local fixture review. Keep this Compose stack private and use separate infrastructure for any hosted pilot.

```sh
docker compose ps
docker compose logs api worker parser
docker compose down
```

The database volume keeps scan and triage history across restarts. The parser is a non-root, read-only container with network disabled and a short-lived subprocess per scan. FastAPI and the worker use distinct database roles. The only exchange is a local spool carrying a fixture revision selector and bounded result data.

## Verification

Node 22 and Python 3.12 are used in CI. Start the stack with the test override for host-side database integration tests. The override publishes PostgreSQL only on loopback.

```sh
npm ci
npm run test:analyzer
npm run typecheck
npm run build
python -m pip install -r backend/requirements-dev.txt
docker compose -f compose.yaml -f docker/test.compose.yaml up -d --build --wait --wait-timeout 180
PYTHONPATH=backend DATABASE_URL=postgresql+psycopg://devmind_api:demo-api@127.0.0.1:55433/devmind python -m pytest -q backend/tests
npx playwright install chromium
npm run test:ui
npm run benchmark:analyzer
```

For PowerShell, set `$env:PYTHONPATH = 'backend'` and `$env:DATABASE_URL = 'postgresql+psycopg://devmind_api:demo-api@127.0.0.1:55433/devmind'` before invoking pytest. Run the Python and browser integration suites sequentially against a single demo workspace. `DEVMIND_BASE_URL` can point the browser suite to a different local web port, and `DEVMIND_BROWSER_CHANNEL` can select an installed Chromium-based browser. The benchmark defaults to 20 samples per size and cache mode.

## Connect a public GitHub sandbox

GitHub analysis is opt-in. Follow the [GitHub public sandbox setup](docs/GITHUB_SANDBOX_SETUP.md) to register a read-only GitHub App, enroll one public repository and scan its default branch at a pinned commit. The [Phase 2 handoff](docs/PHASE_2_RESULTS.md) records verification and the live installation gate. See [GitHub automation and baseline comparison](docs/GITHUB_AUTOMATION.md) for automatic public sandbox scans and verified comparisons. [Read-only pull request context](docs/GITHUB_PULL_REQUESTS.md) is available with separate permission approval. See [public sandbox operations](docs/PUBLIC_SANDBOX_OPERATIONS.md) for queue health, retention and the isolated recovery rehearsal. See the [offline npm advisory index](docs/NPM_ADVISORY_INDEX.md) for dependency checking without sending package coordinates. The [analyzer coverage report](docs/ANALYZER_COVERAGE.md) records the verified CSS and workspace handling.

Phase 0 proposals are in [docs](docs/IMPLEMENTATION_ROADMAP.md). See the [Phase 1 handoff](docs/PHASE_1_RESULTS.md) for measured results and gates before GitHub setup.
