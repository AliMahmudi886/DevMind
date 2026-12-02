import base64
import json
import re
import time
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

API = "https://api.github.com"
MAX_ARCHIVE_BYTES = 10 * 1024 * 1024
COMMIT = re.compile(r"[0-9a-f]{40}")
SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/(?![.]{1,2}$)[A-Za-z0-9_.-]{1,100}")
PERMISSIONS = {"metadata": "read", "contents": "read"}
PR_PERMISSIONS = {**PERMISSIONS, "pull_requests": "read"}

class GitHubError(Exception):
    def __init__(self, message, *, transient=False, revoked=False, retry_after=0):
        super().__init__(message)
        self.transient = transient
        self.revoked = revoked
        self.retry_after = retry_after

def encoded(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=")

class GitHub:
    def __init__(self, app_id: str, private_key: Path, client=None):
        self.app_id = app_id
        self.private_key = private_key
        self.client = client or httpx.Client(timeout=httpx.Timeout(8, connect=5), follow_redirects=False, trust_env=False)

    def close(self):
        self.client.close()

    def jwt(self):
        now = int(time.time())
        try:
            key = serialization.load_pem_private_key(self.private_key.read_bytes(), password=None)
        except (OSError, ValueError, TypeError) as error:
            raise GitHubError("The GitHub App key is unavailable.", transient=True) from error
        if not isinstance(key, rsa.RSAPrivateKey) or key.key_size < 2048:
            raise GitHubError("The GitHub App key must be RSA with at least 2048 bits.")
        claims = encoded(json.dumps({"iat": now - 30, "exp": now + 480, "iss": self.app_id}).encode())
        message = b"eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9." + claims
        return (message + b"." + encoded(key.sign(message, padding.PKCS1v15(), hashes.SHA256()))).decode()

    def headers(self, token):
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,4096}", token):
            raise GitHubError("GitHub returned an invalid credential.")
        return {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2026-03-10"}

    def check(self, response, allowed):
        if response.status_code in allowed:
            return
        retry = response.headers.get("retry-after", "")
        rate_limited = response.status_code == 429 or (response.status_code == 403 and (
            bool(retry) or response.headers.get("x-ratelimit-remaining") == "0"
            or (response.is_stream_consumed and "rate limit" in response.text[:4096].lower())
        ))
        if rate_limited:
            reset = response.headers.get("x-ratelimit-reset", "")
            wait = int(retry) if retry.isdecimal() and len(retry) < 10 else 60
            if reset.isdecimal() and len(reset) < 12:
                wait = max(wait, int(reset) - int(time.time()))
            raise GitHubError("GitHub rate limited this check. Try again later.",
                              transient=True, retry_after=max(1, min(wait, 3600)))
        if response.status_code >= 500 or response.status_code == 408:
            raise GitHubError("GitHub is temporarily unavailable.", transient=True)
        if response.status_code in {403, 404, 410}:
            raise GitHubError("GitHub access is unavailable for this installation or repository.", revoked=True)
        if response.status_code == 401:
            raise GitHubError("GitHub rejected the App credential.", transient=True)
        raise GitHubError("GitHub rejected the request.")

    def request(self, method, path, token, *, payload=None, allowed=(200,)):
        if not path.startswith("/") or path.startswith("//"):
            raise ValueError("Invalid GitHub API path")
        try:
            response = self.client.request(method, API + path, headers=self.headers(token), json=payload)
            self.check(response, allowed)
            return response
        except httpx.HTTPError as error:
            raise GitHubError("Could not reach GitHub.", transient=True) from error

    def object(self, response):
        try:
            payload = response.json()
        except ValueError as error:
            raise GitHubError("GitHub returned an invalid response.", transient=True) from error
        if not isinstance(payload, dict):
            raise GitHubError("GitHub returned an invalid response.", transient=True)
        return payload

    def get(self, path, token):
        return self.object(self.request("GET", path, token))

    def installation(self, installation_id):
        data = self.get(f"/app/installations/{installation_id}", self.jwt())
        if (str(data.get("app_id")) != self.app_id or data.get("id") != installation_id
                or data.get("repository_selection") != "selected" or data.get("suspended_at") is not None
                or data.get("target_type") not in {"User", "Organization"}
                or data.get("permissions") not in (PERMISSIONS, PR_PERMISSIONS)):
            raise GitHubError("Use an active GitHub App installation with selected repositories and read-only access.",
                              revoked=True)
        return data

    def user_repository(self, installation_id, full_name, proof):
        for page in range(1, 11):
            path = f"/user/installations/{installation_id}/repositories?per_page=100&page={page}"
            response = self.request("GET", path, proof)
            entries = self.object(response).get("repositories")
            if not isinstance(entries, list):
                raise GitHubError("GitHub returned an invalid repository list.")
            for entry in entries:
                if isinstance(entry, dict) and str(entry.get("full_name", "")).casefold() == full_name.casefold():
                    if (entry.get("permissions") or {}).get("admin") is not True:
                        raise GitHubError("The GitHub account must administer the selected repository.")
                    return entry
            if "next" not in response.links:
                break
        raise GitHubError("The requested repository was not found in the GitHub account's accessible installation.")

    def token(self, installation_id, repository_id, permissions=PERMISSIONS):
        data = self.object(self.request("POST", f"/app/installations/{installation_id}/access_tokens",
                                        self.jwt(), payload={"repository_ids": [repository_id],
                                                             "permissions": permissions}, allowed=(201,)))
        if data.get("permissions") != permissions:
            raise GitHubError("GitHub did not issue the required read-only permissions.", revoked=permissions == PERMISSIONS)
        token = data.get("token")
        self.headers(token)
        listing = self.get("/installation/repositories?per_page=2", token)
        entries = listing.get("repositories")
        if (listing.get("total_count") != 1 or not isinstance(entries, list) or len(entries) != 1
                or not isinstance(entries[0], dict) or entries[0].get("id") != repository_id):
            raise GitHubError("The installation token could not be verified for exactly one repository.", revoked=True)
        return token

    def access(self, installation_id, repository_id, full_name, *, pull_requests=False):
        installation = self.installation(installation_id)
        if pull_requests and installation.get("permissions") != PR_PERMISSIONS:
            raise GitHubError("Approve Pull requests: Read for the selected GitHub App installation.")
        permissions = PR_PERMISSIONS if pull_requests else PERMISSIONS
        token = self.token(installation_id, repository_id, permissions)
        metadata = self.get("/repos/" + full_name, token)
        if (metadata.get("id") != repository_id or metadata.get("visibility") != "public"
                or metadata.get("private") is not False
                or str(metadata.get("full_name", "")).casefold() != full_name.casefold()):
            raise GitHubError("Only the selected public sandbox repository can be analyzed.", revoked=True)
        branch = metadata.get("default_branch")
        if not isinstance(branch, str) or not branch or len(branch) > 250 or any(ord(char) < 32 for char in branch):
            raise GitHubError("The default branch is unavailable.")
        return token, branch

    def enroll(self, installation_id, full_name, proof):
        selected = self.user_repository(installation_id, full_name, proof)
        repo_id = selected.get("id")
        canonical = selected.get("full_name", "")
        if (type(repo_id) is not int or not 0 < repo_id < 2**63 or not SLUG.fullmatch(canonical)
                or selected.get("private") is not False):
            raise GitHubError("Only a public sandbox repository is supported.")
        token, branch = self.access(installation_id, repo_id, canonical)
        return repo_id, canonical, branch, self.default_head(canonical, token, branch)

    def default_head(self, full_name, token, branch):
        ref = self.get("/repos/" + full_name + "/branches/" + quote(branch, safe=""), token)
        commit = ref.get("commit")
        sha = commit.get("sha") if isinstance(commit, dict) else None
        if ref.get("name") != branch or not isinstance(sha, str) or not COMMIT.fullmatch(sha):
            raise GitHubError("GitHub did not return a valid commit for the default branch.")
        return sha

    def ancestor(self, full_name, token, base, head):
        if not SLUG.fullmatch(full_name) or not COMMIT.fullmatch(base) or not COMMIT.fullmatch(head) or base == head:
            return False
        data = self.compare_commits(full_name, token, base, head)
        base_commit = data.get("base_commit")
        merge_base = data.get("merge_base_commit")
        return (data.get("status") == "ahead" and isinstance(base_commit, dict) and isinstance(merge_base, dict)
                and base_commit.get("sha") == merge_base.get("sha") == base)

    def compare_commits(self, full_name, token, base, head):
        if not SLUG.fullmatch(full_name) or not COMMIT.fullmatch(base) or not COMMIT.fullmatch(head):
            raise GitHubError("GitHub did not provide two valid commit references.")
        return self.get(f"/repos/{full_name}/compare/{base}...{head}?per_page=1", token)

    def pull(self, full_name, token, number):
        return self.get(f"/repos/{full_name}/pulls/{number}", token)

    def archive(self, full_name, token, sha, destination):
        if not SLUG.fullmatch(full_name) or not COMMIT.fullmatch(sha):
            raise GitHubError("Invalid repository snapshot.")
        try:
            response = self.request("GET", "/repos/" + full_name + "/tarball/" + sha, token, allowed=(302,))
            url = response.headers.get("location", "")
            parts = urlsplit(url)
            if (parts.scheme != "https" or parts.netloc.lower() != "codeload.github.com"
                    or parts.query or parts.fragment or parts.path.lower() not in {
                        f"/{full_name}/legacy.tar.gz/{sha}".lower(), f"/{full_name}/tar.gz/{sha}".lower()
                    }):
                raise GitHubError("GitHub returned an invalid archive location.")
            duration = time.monotonic() + 16
            with self.client.stream("GET", url, headers={"Accept-Encoding": "identity"}) as stream:
                self.check(stream, (200,))
                length = stream.headers.get("content-length", "")
                if length and (not length.isdecimal() or len(length) > 9 or int(length) > MAX_ARCHIVE_BYTES):
                    raise GitHubError("The repository archive exceeds the sandbox limit.")
                with destination.open("xb") as target:
                    total = 0
                    for chunk in stream.iter_raw(chunk_size=65_536):
                        total += len(chunk)
                        if total > MAX_ARCHIVE_BYTES:
                            raise GitHubError("The repository archive exceeds the sandbox limit.")
                        if time.monotonic() > duration:
                            raise GitHubError("The repository archive download timed out.", transient=True)
                        target.write(chunk)
                    if total == 0:
                        raise GitHubError("GitHub returned an empty archive.")
        except (httpx.HTTPError, httpx.StreamError) as error:
            raise GitHubError("Could not download the repository archive.", transient=True) from error
