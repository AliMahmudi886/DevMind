from contextlib import contextmanager
import base64
import json
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import text

from devmind.api import app
from devmind import github_binding as gb
from devmind.db import tenant
from devmind.github_provider import GitHub, GitHubError, PERMISSIONS, PR_PERMISSIONS

SHA = "a" * 40
NAME = "octocat/example"
OWNER_SECRET = "test-local-owner-" + "0" * 40

def test_github_app_pins_permissions_installation_repository_and_archive(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = tmp_path / "synthetic.pem"
    pem.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                      serialization.NoEncryption()))
    archive = b"bounded synthetic archive stream"
    seen = []
    private = False
    installed_permissions = PERMISSIONS
    minted_permissions = PERMISSIONS

    def send(request):
        path = request.url.path
        seen.append((request.method, request.url.host, path))
        auth = request.headers.get("authorization")
        if request.url.host == "codeload.github.com":
            assert auth is None
            return httpx.Response(200, stream=httpx.ByteStream(archive))
        if path.startswith("/app/"):
            _, _, jwt = auth.partition(" ")
            header, claims, signature = jwt.split(".")
            decode = lambda value: base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
            key.public_key().verify(decode(signature), (header + "." + claims).encode(), padding.PKCS1v15(),
                                    hashes.SHA256())
            assert json.loads(decode(claims))["iss"] == "42"
        if path == "/app/installations/17":
            return httpx.Response(200, json={"id": 17, "app_id": 42, "permissions": installed_permissions,
                "repository_selection": "selected", "suspended_at": None, "target_type": "User"})
        if path == "/app/installations/17/access_tokens":
            assert json.loads(request.content) == {"permissions": minted_permissions, "repository_ids": [99]}
            return httpx.Response(201, json={"token": "ghs_synthetic_token", "permissions": minted_permissions})
        info = {"id": 99, "full_name": NAME, "private": private, "visibility": "private" if private else "public",
                "default_branch": "release/main"}
        if path == "/user/installations/17/repositories":
            assert auth == "Bearer ghu_synthetic_admin"
            return httpx.Response(200, json={"repositories": [{**info, "permissions": {"admin": True}}]})
        assert auth == "Bearer ghs_synthetic_token"
        if path == "/installation/repositories":
            return httpx.Response(200, json={"total_count": 1, "repositories": [info]})
        if path == "/repos/" + NAME:
            return httpx.Response(200, json=info)
        if path == f"/repos/{NAME}/branches/release/main":
            assert b"release%2Fmain" in request.url.raw_path
            return httpx.Response(200, json={"name": "release/main", "commit": {"sha": SHA}})
        if path == f"/repos/{NAME}/tarball/{SHA}":
            return httpx.Response(302, headers={"Location": f"https://codeload.github.com/{NAME}/legacy.tar.gz/{SHA}"})
        raise AssertionError(path)

    with httpx.Client(transport=httpx.MockTransport(send)) as client:
        github = GitHub("42", pem, client)
        assert github.enroll(17, NAME, "ghu_synthetic_admin") == (99, NAME, "release/main", SHA)
        path = tmp_path / "sample.tar.gz"
        github.archive(NAME, "ghs_synthetic_token", SHA, path)
        assert path.read_bytes() == archive
        with pytest.raises(GitHubError, match="Approve Pull requests"):
            github.access(17, 99, NAME, pull_requests=True)
        installed_permissions = PR_PERMISSIONS
        assert github.access(17, 99, NAME)[1] == "release/main"
        minted_permissions = PR_PERMISSIONS
        assert github.access(17, 99, NAME, pull_requests=True)[1] == "release/main"
        private = True
        installed_permissions = minted_permissions = PERMISSIONS
        with pytest.raises(GitHubError, match="public"):
            github.enroll(17, NAME, "ghu_synthetic_admin")
        with pytest.raises(GitHubError, match="public"):
            github.access(17, 99, NAME)

def test_redirect_allowlist_and_rate_limit(tmp_path):
    redirect = "https://example.test/" + SHA

    def send(request):
        if request.method == "GET" and "/tarball/" in request.url.path:
            return httpx.Response(302, headers={"Location": redirect})
        return httpx.Response(403, headers={"Retry-After": "19"})

    with httpx.Client(transport=httpx.MockTransport(send)) as client:
        github = GitHub("42", Path("unused"), client)
        with pytest.raises(GitHubError, match="invalid archive location"):
            github.archive(NAME, "synthetic", SHA, tmp_path / "never-created")
        redirect = f"https://codeload.github.com/{NAME}/legacy.tar.gz/{SHA}?token=synthetic"
        with pytest.raises(GitHubError, match="invalid archive location"):
            github.archive(NAME, "synthetic", SHA, tmp_path / "never-created")
        with pytest.raises(GitHubError) as limited:
            github.request("GET", "/installation/repositories", "synthetic")
        assert limited.value.transient and limited.value.retry_after == 19

def test_owner_connection_queue_idempotency_stale_and_revocation(monkeypatch):
    client = TestClient(app)
    assert client.get("/github/config").json() == {"enabled": False}
    assert client.get("/github").status_code == 503
    monkeypatch.setenv("DEVMIND_GITHUB_OWNER_KEY", OWNER_SECRET)
    monkeypatch.setattr(gb, "provider_config", lambda: ("42", Path("unused")))
    auth = {"Authorization": f"Bearer {OWNER_SECRET}"}
    assert client.get("/github").status_code == 401
    assert client.get("/github", headers=auth).json()["connection"] == "disconnected"

    class Provider:
        revoked = False

        def enroll(self, installation, name, proof):
            assert (installation, name, proof) == (17, NAME, "synthetic_admin")
            return 98765, NAME, "main", SHA

        def access(self, installation, repo_id, name):
            assert (installation, repo_id, name) == (17, 98765, NAME)
            if self.revoked:
                raise GitHubError("The installed repository was removed.", revoked=True)
            return "synthetic_installation", "main"

        def default_head(self, name, token, branch):
            assert (name, token, branch) == (NAME, "synthetic_installation", "main")
            return SHA

    fake = Provider()

    @contextmanager
    def provider():
        yield fake

    monkeypatch.setattr(gb, "provider", provider)
    try:
        enrollment = {"installation_id": 17, "repository": NAME}
        assert client.post("/github/connect", json=enrollment, headers=auth).status_code == 422
        result = client.post("/github/connect", json=enrollment,
                             headers={**auth, "X-DevMind-GitHub-Proof": "synthetic_admin"})
        assert result.status_code == 201
        created = result.json()["scan"]
        assert created["expected_snapshot"] == SHA and not created["reused"]
        assert client.get("/demo").json()["repository"] != NAME
        assert client.get("/github", headers=auth).json()["repository"] == NAME

        same = client.post("/github/scans", json={}, headers=auth)
        assert same.status_code == 202
        assert same.json()["id"] == created["id"] and same.json()["reused"]
        assert client.post("/github/scans", json={"sha": "0"*40}, headers=auth).status_code == 422

        with tenant(gb.GITHUB_WORKSPACE) as conn:
            conn.execute(text("""
                UPDATE devmind.repositories SET last_verified_at = now() - interval '100 seconds'
                WHERE workspace_id = :workspace AND github_id = 98765
            """), {"workspace": gb.GITHUB_WORKSPACE})
        overview = client.get("/github", headers=auth).json()
        assert overview["connection"] == "unverified" and overview["scan"] is None

        fake.revoked = True
        assert client.post("/github/scans", json={}, headers=auth).status_code == 403
        assert client.get("/github", headers=auth).json()["connection"] == "disconnected"
        with tenant(gb.GITHUB_WORKSPACE) as conn:
            found = conn.execute(text("SELECT status FROM devmind.jobs WHERE id = :id"), {"id": created["id"]}).scalar_one()
        assert found == "canceled"
    finally:
        client.post("/github/disconnect", json={}, headers=auth)
