# GitHub public sandbox setup

DevMind Phase 2 adds an opt-in, loopback-only workspace for a single authorized public repository. Fixture mode continues to work without GitHub configuration.

## Register and install the app

1. Under your GitHub account’s **Settings → Developer settings → GitHub Apps**, register a new app. For this single-account sandbox choose **Only on this account**. Use an owned homepage URL such as the DevMind project URL. Leave **Webhook Active** and **Request user authorization (OAuth) during installation** off. Enable **Device Flow**.
2. Grant repository **Contents: Read-only**. Keep the mandatory **Metadata: Read-only**. Leave all other repository and organization permissions unset.
3. Generate one private key and store the PEM outside the repository. Record the numeric App ID and the distinct Client ID. Install this app with **Only select repositories**, select one public sandbox with an initialized default branch, and record the numeric installation ID from its installation settings URL. Use a repository whose contents you are authorized to analyze.
4. Set the following values in the local operator shell. Use a randomly generated high-entropy ASCII owner key of at least 32 characters. Keep the owner key and PEM in your local secret storage. Ensure UID 10001, the backend container user, can read the mounted key while keeping the key restricted to the operator and required services.

```powershell
$env:DEVMIND_GITHUB_APP_ID = '<numeric App ID>'
$env:DEVMIND_GITHUB_KEY_FILE = '<absolute path to the PEM outside the checkout>'
$env:DEVMIND_GITHUB_OWNER_KEY = '<random owner key from local secret storage>'
docker compose -f compose.yaml -f docker/github.compose.yaml up -d --build --wait
```

5. In a Python 3.12 environment with `backend/requirements.txt` installed, enroll from the repository root. The command prompts for the local owner key and for a GitHub device authorization in the repository administrator's browser session. Keep the authorization device code private. The user token is used only for the enrollment request and is discarded from process memory when the command exits.

```powershell
$env:PYTHONPATH = 'backend'
python -m devmind.enroll --client-id '<Client ID>' --installation-id 12345 --repository 'owner/public-sandbox'
```

If the loopback web port differs, pass `--local-url http://127.0.0.1:<port>`. Open the **GitHub sandbox** tab and enter the local owner key. The first job is queued on successful enrollment. **Run scan** resolves the default branch again and queues or reuses the result for that exact SHA. Links in the finding detail point to the exact commit.

[Registering a GitHub App](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/registering-a-github-app) · [Device authorization for GitHub Apps](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-a-user-access-token-for-a-github-app) · [Installation access tokens](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app)

## Live sandbox acceptance

- Test on a public sandbox with a committed TypeScript finding. Verify the app is installed for selected repositories, only read permissions apply, and a wrong installation or repository is rejected. Confirm the local enrollment account proof has admin rights for that repository.
- Compare the dashboard SHA and source links with the default branch commit from GitHub. Repeat a scan for the same SHA and verify job reuse. Push a small authorized change to the sandbox and verify a new manual scan. Public npm advisory data is unavailable for this phase, so the scan reports partial coverage while retaining valid source findings.
- Remove the selected repository from the installation in GitHub or disconnect through DevMind. Check that results and future requests become unavailable. DevMind polls access every 30 seconds in the healthy idle case and hides results when verification is older than 90 seconds. Disconnect invalidates the local epoch and cancels outstanding jobs immediately. GitHub-side uninstall remains an operator action in GitHub settings.
- Inspect runtime logs for credential or archive-URL disclosure and check that transient archives are removed. A hard-stop can leave a bounded exchange file until the worker has restarted and its 150-second stale-file cleanup runs.

The public sandbox uses local owner access, a fixed workspace and GitHub administrator proof at enrollment. Organization SSO and private repository ingestion remain separately gated. GitHub App credentials and the local owner key stay outside source control. The parser sees a bounded archive plus job metadata and runs without GitHub credentials or network access.
