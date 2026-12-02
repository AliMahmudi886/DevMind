from contextlib import contextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from devmind.api import app
from devmind import db, github_binding as gb
from devmind.github_comparison import deltas
from devmind.github_provider import GitHubError
from devmind.github_reconcile import reconcile

BASE, HEAD = "b" * 40, "c" * 40
NAME = "octocat/automation-sandbox"
OWNER = "synthetic-owner-key-" + "0" * 40
SECRET = "synthetic-delivery-key-" + "0" * 40
WORKSPACE = gb.GITHUB_WORKSPACE
REPO_ID = 687373

class Provider:
    head = BASE
    revoked = False
    lineage = True

    def enroll(self, *_):
        return REPO_ID, NAME, "main", BASE

    def access(self, *_):
        if self.revoked:
            raise GitHubError("Access revoked.", revoked=True)
        return "synthetic_token", "main"

    def default_head(self, *_):
        return self.head

    def ancestor(self, name, token, base, head):
        assert (name, token, base, head) == (NAME, "synthetic_token", BASE, HEAD)
        return self.lineage

@pytest.fixture
def integration(monkeypatch):
    fake = Provider()
    monkeypatch.setenv("DEVMIND_GITHUB_OWNER_KEY", OWNER)
    monkeypatch.setenv("DEVMIND_GITHUB_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("DEVMIND_GITHUB_AUTOMATION", "1")
    monkeypatch.setattr(gb, "provider_config", lambda: ("42", Path("unused")))

    @contextmanager
    def provider():
        yield fake

    monkeypatch.setattr(gb, "provider", provider)
    auth = {"Authorization": f"Bearer {OWNER}"}
    url = make_url(os.environ["DATABASE_URL"]).set(username="devmind_worker", password="demo-worker")
    worker_db = create_engine(url)
    client = TestClient(app)
    try:
        enrollment = client.post("/github/connect", json={"repository": NAME, "installation_id": 41},
            headers={**auth, "X-DevMind-GitHub-Proof": "synthetic"})
        assert enrollment.status_code == 201, enrollment.text
        yield client, auth, fake, worker_db, enrollment.json()["scan"]["id"]
    finally:
        client.post("/github/disconnect", json={}, headers=auth)
        worker_db.dispose()

def signature(body, event="push", delivery=None):
    mac = hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    return {"x-hub-signature-256": f"sha256={mac}", "x-github-event": event,
            "x-github-delivery": str(delivery or uuid4())}

def push(after, repo=REPO_ID, ref="refs/heads/main"):
    return json.dumps({"installation": {"id": 41}, "repository": {"id": repo},
                       "after": after, "ref": ref, "deleted": False}).encode()

def worker_tick(monkeypatch, worker_db, *, periodic=False):
    with monkeypatch.context() as context:
        context.setattr(db, "engine", worker_db)
        return reconcile(periodic=periodic)

def mark_report(monkeypatch, worker_db, job_id, sha, findings):
    body = {"snapshot": sha, "analyzer": "ast", "compiler": "test", "advisory": "unavailable",
            "status": "partial", "findings": findings}
    with monkeypatch.context() as context:
        context.setattr(db, "engine", worker_db)
        with db.tenant(WORKSPACE) as conn:
            conn.execute(text("""
                UPDATE devmind.jobs SET status='partial',finished_at=now(),fence=NULL,lease_until=NULL
                WHERE id=:job
            """), {"job": job_id})
            conn.execute(text("""
                INSERT INTO devmind.scan_results(workspace_id,repository,job_id,snapshot,report)
                SELECT workspace_id,repository,id,:snapshot,CAST(:report AS jsonb) FROM devmind.jobs WHERE id=:job
            """), {"job": job_id, "snapshot": sha, "report": json.dumps(body)})

def test_signed_delivery_dedup_out_of_order_recovery_and_revocation(integration, monkeypatch):
    client, auth, fake, worker_db, _ = integration
    endpoint = "/github/webhook"
    body = push("e" * 40)
    identity = signature(body)
    assert client.post(endpoint, content=body + b"\n", headers=identity).status_code == 401
    oversize = b"0" * (2 * 1024 * 1024 + 1)
    assert client.post(endpoint, content=oversize, headers=signature(oversize)).status_code == 413
    outsider = push(HEAD, repo=1)
    assert client.post(endpoint, content=outsider, headers=signature(outsider)).json()["status"] == "ignored"
    assert client.post(endpoint, content=body, headers=identity).json()["status"] == "accepted"
    assert client.post(endpoint, content=body, headers=identity).json()["status"] == "duplicate"
    assert client.post(endpoint, content=body, headers=signature(body)).json()["status"] == "duplicate"
    assert worker_tick(monkeypatch, worker_db) == 0
    assert client.get("/github", headers=auth).json()["scan"]["expected_snapshot"] == BASE
    with db.tenant(WORKSPACE) as conn:
        assert conn.execute(text("""
            SELECT count(*) FROM devmind.github_deliveries d JOIN devmind.repositories r
              ON (r.workspace_id,r.name,r.access_epoch)=(d.workspace_id,d.repository,d.access_epoch)
            WHERE r.active AND d.event_kind='push' AND d.processed_at IS NOT NULL
        """)).scalar_one() == 1

    # A removal hides evidence before the worker gets another provider read. The
    # provider still decides whether the notification reflects current access.
    removal = b'{"installation":{"id":41},"action":"removed","repositories_removed":[{"id":687373}]}'
    assert client.post(endpoint, content=removal, headers=signature(removal, "installation_repositories")).json()["status"] == "accepted"
    assert client.get("/github", headers=auth).json()["connection"] == "unverified"
    assert worker_tick(monkeypatch, worker_db) == 0
    assert client.get("/github", headers=auth).json()["connection"] == "connected"
    fake.revoked = True
    removal = removal.replace(b'"removed"', b'"removed", "sequence": 2')
    assert client.post(endpoint, content=removal, headers=signature(removal, "installation_repositories")).json()["status"] == "accepted"
    worker_tick(monkeypatch, worker_db, periodic=True)
    assert client.get("/github", headers=auth).json()["connection"] == "disconnected"

def test_automatic_poll_and_comparison_never_resolve_from_partial(integration, monkeypatch):
    client, auth, fake, worker_db, job_id = integration
    item = {"fingerprint": "a" * 64, "title": "Large function", "path": "src/large.ts"}
    mark_report(monkeypatch, worker_db, job_id, BASE, [item])
    fake.head = HEAD
    assert worker_tick(monkeypatch, worker_db, periodic=True) == 0
    overview = client.get("/github", headers=auth).json()
    assert overview["scan"]["expected_snapshot"] == HEAD
    mark_report(monkeypatch, worker_db, overview["scan"]["id"], HEAD, [])
    overview = client.get("/github", headers=auth).json()
    assert [row["sha"] for row in overview["baselines"]] == [BASE]

    pair = {"baseline": BASE, "head": HEAD}
    fake.lineage = False
    rejected = client.post("/github/comparison", headers=auth, json=pair).json()
    assert not rejected["available"]
    fake.lineage = True
    comparison = client.post("/github/comparison", headers=auth, json=pair).json()
    assert comparison["available"] and comparison["resolved"] == []
    assert comparison["unverified"] == [{"title": "Large function", "path": "src/large.ts"}]

def test_comparison_versions_and_complete_snapshot_resolution():
    base = {"snapshot": BASE, "analyzer": "a", "compiler": "b", "advisory": "c", "status": "complete",
            "findings": [{"fingerprint": "gone", "title": "Gone", "path": "gone.ts"}]}
    head = {**base, "snapshot": HEAD, "findings": []}
    assert deltas(base, head)["resolved"] == [{"title": "Gone", "path": "gone.ts"}]
    assert not deltas(base, {**head, "compiler": "changed"})["available"]

def test_pr_endpoint_gates_permission_and_uses_selected_public_repo(integration, monkeypatch):
    client, auth, fake, _, _ = integration
    endpoint = "/github/pulls/42"
    monkeypatch.delenv("DEVMIND_GITHUB_PR_CONTEXT", raising=False)
    assert client.get(endpoint, headers=auth).status_code == 503
    monkeypatch.setenv("DEVMIND_GITHUB_PR_CONTEXT", "1")
    assert client.get("/github/config").json()["pull_requests"] is True
    assert client.get(endpoint).status_code == 401
    assert client.get("/github/pulls/0", headers=auth).status_code == 422

    def pr_access(installation, repo_id, name, *, pull_requests):
        assert (installation, repo_id, name, pull_requests) == (41, REPO_ID, NAME, True)
        return "pr_token", "main"

    def pr(name, token, number):
        assert (name, token, number) == (NAME, "pr_token", 42)
        return {"number": 42, "title": "Synthetic PR", "changed_files": 1,
                "base": {"repo": {"id": REPO_ID}, "sha": BASE, "ref": "main"},
                "head": {"repo": {"id": REPO_ID}, "sha": HEAD, "ref": "feature"}}

    def diff(name, token, base, head):
        assert (name, token, base, head) == (NAME, "pr_token", BASE, HEAD)
        return {"status": "ahead", "base_commit": {"sha": BASE}, "merge_base_commit": {"sha": BASE},
                "files": [{"filename": "src/example.ts", "status": "added"}]}

    monkeypatch.setattr(fake, "access", pr_access)
    monkeypatch.setattr(fake, "pull", pr, raising=False)
    monkeypatch.setattr(fake, "compare_commits", diff, raising=False)
    result = client.get(endpoint, headers=auth)
    assert result.status_code == 200 and result.json()["files"][0]["head_status"] == "unscanned"
    assert result.json()["comparison"]["available"] is False
    assert client.get("/github", headers=auth).json()["scan"]["expected_snapshot"] == BASE

def test_operator_status_and_retention_remove_revoked_data(integration, monkeypatch, tmp_path):
    from devmind.sandbox_ops import heartbeat, maintenance
    from sqlalchemy.exc import DBAPIError

    client, auth, _, worker_db, job_id = integration
    endpoint = "/ops/status"
    actor = "synthetic-operator-" + "7"*40
    item = {"fingerprint": "a" * 64, "title": "Synthetic secret phrase", "path": "src/hidden.ts"}
    mark_report(monkeypatch, worker_db, job_id, BASE, [item])
    triage_endpoint = f"/github/scans/{job_id}/findings/{item['fingerprint']}/triage"
    assert client.put(triage_endpoint, json={"state":"dismissed","reason":"private test notes"}, headers=auth).status_code == 200
    monkeypatch.delenv("DEVMIND_OPERATOR_KEY", raising=False)
    assert client.get(endpoint).status_code == 503
    monkeypatch.setenv("DEVMIND_OPERATOR_KEY", actor)
    assert client.get(endpoint, headers=auth).status_code == 401
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / ".parser-heartbeat").write_text("ready")
    with monkeypatch.context() as context:
        context.setattr(db, "engine", worker_db)
        heartbeat(tmp_path)
    metrics = client.get(endpoint, headers={"Authorization": f"Bearer {actor}"})
    assert metrics.json()["parser"] == metrics.json()["worker"] == "healthy"
    assert metrics.headers["cache-control"] == "no-store"
    assert "private test notes" not in metrics.text and "src/hidden.ts" not in metrics.text
    with pytest.raises(DBAPIError):
        with db.tenant(WORKSPACE) as conn:
            conn.execute(text("SELECT devmind.purge_sandbox()"))

    assert client.post("/github/disconnect", json={}, headers=auth).status_code == 200
    with monkeypatch.context() as context:
        context.setattr(db, "engine", worker_db)
        maintenance()
    with db.tenant(WORKSPACE) as conn:
        assert conn.execute(text("SELECT count(*) FROM devmind.scan_results WHERE job_id=:job"),
                            {"job": job_id}).scalar_one() == 1

    admin_url = make_url(os.environ["DATABASE_URL"]).set(username="devmind_admin", password="demo-admin")
    admin = create_engine(admin_url)
    try:
        with admin.begin() as conn:
            conn.execute(text("""
                UPDATE devmind.repositories SET revoked_at=now()-interval '25 hours'
                WHERE workspace_id=:workspace AND github_id=:repo AND NOT active
            """), {"workspace": WORKSPACE, "repo": REPO_ID})
    finally:
        admin.dispose()
    with monkeypatch.context() as context:
        context.setattr(db, "engine", worker_db)
        assert maintenance() >= 2
        assert maintenance() == 0
    with db.tenant(WORKSPACE) as conn:
        for table in ("triage_events", "scan_results", "jobs"):
            assert conn.execute(text(f"SELECT count(*) FROM devmind.{table} WHERE repository=:repo"),
                                {"repo": f"github:{REPO_ID}"}).scalar_one() == 0
        row = conn.execute(text("""
            SELECT active,github_full_name,github_installation FROM devmind.repositories WHERE github_id=:repo
        """), {"repo": REPO_ID}).one()
        assert tuple(row) == (False, None, None)
        actions = conn.execute(text("SELECT action FROM devmind.sandbox_audit")).scalars().all()
        assert {'connected','scan_queued','scan_partial','triage_dismissed','revoked','purged'} <= set(actions)

def test_quota_exhaustion_preserves_displayed_head(integration):
    client, auth, fake, _, _ = integration
    counter = text("""
        SELECT admitted FROM devmind.daily_scan_usage
        WHERE workspace_id=:workspace AND day=(now() AT TIME ZONE 'UTC')::date
    """)
    setter = text("""
        UPDATE devmind.daily_scan_usage SET admitted=:count
        WHERE workspace_id=:workspace AND day=(now() AT TIME ZONE 'UTC')::date
    """)
    with db.tenant(WORKSPACE) as conn:
        original = conn.execute(counter, {"workspace": WORKSPACE}).scalar_one()
        conn.execute(setter, {"workspace": WORKSPACE, "count": 100})
    try:
        fake.head = HEAD
        assert client.post("/github/scans", json={}, headers=auth).status_code == 429
        assert client.get("/github", headers=auth).json()["scan"]["expected_snapshot"] == BASE
    finally:
        with db.tenant(WORKSPACE) as conn:
            conn.execute(setter, {"workspace": WORKSPACE, "count": original})

def test_same_sha_is_rescanned_only_after_advisory_index_changes(integration, monkeypatch):
    from devmind import github_queue

    client, auth, _, worker_db, job_id = integration
    mark_report(monkeypatch, worker_db, job_id, BASE, [])
    revision = "osv-npm-v1-" + "1"*64
    monkeypatch.setattr(github_queue, "freshly_selected", lambda: revision)
    response = client.post("/github/scans", json={}, headers=auth)
    assert response.status_code == 202
    queued = response.json()
    assert queued["id"] != job_id and not queued["reused"]
    overview = client.get("/github", headers=auth).json()
    assert overview["scan"]["advisory_revision"] == revision
    assert client.post("/github/scans", json={}, headers=auth).json()["reused"]

def test_same_sha_preserves_the_selected_analyzer_revision(integration, monkeypatch):
    from devmind import github_queue

    client, auth, _, worker_db, current_id = integration
    endpoint = "/github/scans"
    mark_report(monkeypatch, worker_db, current_id, BASE, [])
    with monkeypatch.context() as context:
        context.setattr(github_queue, "ANALYZER_REVISION", "devmind-ast/1.0.0")
        response = client.post(endpoint, json={}, headers=auth)
        assert response.status_code == 202
        legacy = response.json()
        assert legacy["id"] != current_id and not legacy["reused"]
        assert client.get("/github", headers=auth).json()["scan"]["analysis_revision"] == "devmind-ast/1.0.0"
        mark_report(monkeypatch, worker_db, legacy["id"], BASE, [])
    current = client.post(endpoint, json={}, headers=auth).json()
    assert current["reused"] and current["id"] == current_id
    selected = client.get("/github", headers=auth).json()["scan"]
    assert selected["id"] == current_id and selected["analysis_revision"] == "devmind-ast/1.1.0"
