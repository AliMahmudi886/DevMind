import os
import time
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from devmind.api import app, authorize, get_comparison
from devmind.db import one, tenant
from devmind.settings import ACTOR, OTHER_WORKSPACE, PROFILE, REPO, SNAPSHOTS, WORKSPACE


client = TestClient(app)


def test_tenant_context_is_transaction_local_and_viewer_cannot_mutate():
    db = create_engine(os.environ["DATABASE_URL"], pool_size=1, max_overflow=0)
    with db.begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM devmind.repositories")).scalar_one() == 0
        conn.execute(text("SELECT set_config('devmind.workspace_id', :workspace, true)"),
                     {"workspace": str(WORKSPACE)})
        rows = conn.execute(text("SELECT workspace_id FROM devmind.repositories")).scalars().all()
        assert rows == [WORKSPACE]
    with db.begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM devmind.repositories")).scalar_one() == 0
        assert conn.execute(text("SELECT pg_backend_pid()")).scalar_one() > 0
    with tenant(OTHER_WORKSPACE) as conn:
        assert authorize(conn, OTHER_WORKSPACE, ACTOR, "read") == 1
        for action in ("scan", "triage", "connect"):
            with pytest.raises(HTTPException) as ex:
                authorize(conn, OTHER_WORKSPACE, ACTOR, action)
            assert ex.value.status_code == 403
    db.dispose()


def test_api_database_role_rejects_cross_tenant_insert_and_dispatch():
    with pytest.raises(DBAPIError) as rejected:
        with tenant(WORKSPACE) as conn:
            conn.execute(text("""
                INSERT INTO devmind.jobs(id, workspace_id, repository, access_epoch, revision, profile, expected_snapshot)
                VALUES (:id, :other, :repo, 1, 'baseline', :profile, :snapshot)
            """), {"id": uuid4(), "other": OTHER_WORKSPACE, "repo": REPO, "profile": PROFILE,
                    "snapshot": SNAPSHOTS["baseline"]})
    assert rejected.value.orig.sqlstate == "42501"
    with pytest.raises(DBAPIError) as denied:
        with tenant(WORKSPACE) as conn:
            one(conn, "SELECT * FROM devmind.claim_job(:fence)", fence=uuid4())
    assert denied.value.orig.sqlstate == "42501"


def test_api_rejects_invalid_revision_extra_scope_and_invalid_dismissal():
    assert client.post("/demo/scans", json={"revision": "../"}).status_code == 422
    assert client.post("/demo/scans", json={"revision": "baseline", "workspace": str(OTHER_WORKSPACE)}).status_code == 422
    assert client.post("/demo/scans", content='{"revision":"baseline"}').status_code == 415
    url = f"/demo/scans/{uuid4()}/findings/{'0' * 64}/triage"
    assert client.put(url, json={"state": "dismissed", "reason": "  "}).status_code == 422
    assert client.put(url, json={"state": "acknowledged"}).status_code == 404


def wait_for_scan(scan_id):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        data = client.get("/demo").json()
        scan = data["scan"]
        if scan and scan["id"] == scan_id:
            if scan["status"] in {"complete", "partial"}:
                return data
            if scan["status"] in {"failed", "canceled"}:
                pytest.fail(f"Terminal scan {scan['status']}: {scan['error']}")
        time.sleep(0.25)
    pytest.fail("The worker did not publish the fixture scan.")


def test_real_worker_publishes_baseline_partial_comparison_and_remediation():
    queued = client.post("/demo/scans", json={"revision": "baseline"})
    assert queued.status_code == 202
    baseline = wait_for_scan(queued.json()["id"])["scan"]
    assert baseline["analysis_revision"] == baseline["report"]["analyzer"] == "devmind-ast/1.1.0"
    assert baseline["report"]["coverage"]["workspaceLinks"] == 0
    findings = baseline["report"]["findings"]
    assert len(findings) == 3
    assert baseline["report"]["coverage"]["parsed"] == 3
    assert baseline["report"]["snapshot"] == baseline["expected_snapshot"] == SNAPSHOTS["baseline"]

    fingerprint = findings[0]["fingerprint"]
    path = f"/demo/scans/{baseline['id']}/findings/{fingerprint}/triage"
    response = client.put(path, json={"state": "dismissed", "reason": "Fixture reviewed."})
    assert response.status_code == 200
    assert response.json()["actor_id"] == str(ACTOR)
    assert response.json()["occurred_at"]
    assert client.get("/demo").json()["scan"]["report"]["findings"][0]["triage"]["reason"] == "Fixture reviewed."
    assert client.put(path, json={"state": "open"}).status_code == 200

    queued = client.post("/demo/scans", json={"revision": "remediated"})
    assert queued.status_code == 202
    next_scan = wait_for_scan(queued.json()["id"])
    assert next_scan["scan"]["report"]["findings"] == []
    assert len(next_scan["comparison"]["resolved"]) == 3
    assert next_scan["comparison"]["unverified"] == []
    assert next_scan["comparison"]["baseline"] == baseline["report"]["snapshot"]

    partial = {**next_scan["scan"], "report": {**next_scan["scan"]["report"], "status": "partial"}}
    with tenant(WORKSPACE) as conn:
        comparison = get_comparison(conn, partial, 1)
    assert comparison["resolved"] == []
    assert len(comparison["unverified"]) == 3
