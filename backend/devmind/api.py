from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, HTTPException, Request
from sqlalchemy import text

from .db import one, tenant
from .models import Fingerprint, ScanRequest, TriageRequest
from .settings import ACTOR, PROFILE, REPO, SNAPSHOTS, WORKSPACE

app = FastAPI(title="DevMind local demo", docs_url=None, redoc_url=None, openapi_url=None)
PERMISSIONS = {
    "owner": {"read", "scan", "triage", "connect"},
    "member": {"read", "scan", "triage"},
    "viewer": {"read"},
}

def require_json(request: Request):
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(415, "Send JSON for this action.")

def authorize(conn, workspace, actor, action):
    role = one(conn, """
        SELECT role FROM devmind.memberships WHERE workspace_id = :workspace AND actor_id = :actor
    """, workspace=workspace, actor=actor)
    if not role or action not in PERMISSIONS[role["role"]]:
        raise HTTPException(403, "This action is unavailable for your workspace role.")
    repo = one(conn, """
        SELECT access_epoch FROM devmind.repositories
        WHERE workspace_id = :workspace AND name = :repo AND active
    """, workspace=workspace, repo=REPO)
    if not repo:
        raise HTTPException(404, "Repository unavailable.")
    return repo["access_epoch"]

def get_job(conn, epoch, job_id=None):
    return one(conn, """
        SELECT j.id, j.revision, j.status, j.attempts, j.error, j.created_at, j.finished_at, j.expected_snapshot, r.report
        FROM devmind.jobs j
        LEFT JOIN devmind.scan_results r
            ON (r.workspace_id, r.repository, r.job_id) = (j.workspace_id, j.repository, j.id)
        WHERE j.workspace_id = :workspace AND j.repository = :repo AND j.access_epoch = :epoch
          AND j.profile = :profile AND (CAST(:job_id AS uuid) IS NULL OR j.id = :job_id)
        ORDER BY j.created_at DESC, j.id DESC LIMIT 1
    """, workspace=WORKSPACE, repo=REPO, epoch=epoch, profile=PROFILE, job_id=job_id)

def get_comparison(conn, job, epoch):
    report = job["report"]
    if not report or job["revision"] != "remediated":
        return {"available": False, "reason": "Run the remediated revision against an earlier baseline."}
    baseline = one(conn, """
        SELECT r.report FROM devmind.jobs j
        JOIN devmind.scan_results r
            ON (r.workspace_id, r.repository, r.job_id) = (j.workspace_id, j.repository, j.id)
        WHERE j.workspace_id = :workspace AND j.repository = :repo AND j.access_epoch = :epoch
          AND j.profile = :profile AND j.revision = 'baseline' AND j.status = 'complete'
          AND j.created_at < :created_at
        ORDER BY j.created_at DESC, j.id DESC LIMIT 1
    """, workspace=WORKSPACE, repo=REPO, epoch=epoch, profile=PROFILE, created_at=job["created_at"])
    if not baseline:
        return {"available": False, "reason": "No earlier complete baseline scan is available."}
    previous = baseline["report"]
    if any(previous[key] != report[key] for key in ("analyzer", "compiler", "advisory")):
        return {"available": False, "reason": "The analyzer or advisory versions differ from the baseline."}
    old = {finding["fingerprint"]: finding for finding in previous["findings"]}
    new = {finding["fingerprint"]: finding for finding in report["findings"]}
    missing = [{"title": old[key]["title"], "path": old[key]["path"]} for key in sorted(old.keys() - new.keys())]
    is_complete = report["status"] == "complete"
    return {
        "available": True, "baseline": previous["snapshot"], "current": report["snapshot"],
        "new": len(new.keys() - old.keys()), "recurring": len(new.keys() & old.keys()),
        "resolved": missing if is_complete else [],
        "unverified": [] if is_complete else missing,
    }

def include_triage(conn, job, epoch):
    if not job["report"]:
        return dict(job)
    triage = conn.execute(text("""
        SELECT DISTINCT ON (e.fingerprint) e.fingerprint, e.state, e.reason, e.occurred_at, e.actor_id
        FROM devmind.triage_events e
        JOIN devmind.jobs j
            ON (e.workspace_id, e.repository, e.job_id) = (j.workspace_id, j.repository, j.id)
        WHERE e.workspace_id = :workspace AND e.repository = :repo AND j.access_epoch = :epoch
          AND j.profile = :profile
        ORDER BY e.fingerprint, e.event_id DESC
    """), {"workspace": WORKSPACE, "repo": REPO, "epoch": epoch, "profile": PROFILE}).mappings()
    states = {row["fingerprint"]: dict(row) for row in triage}
    result = dict(job)
    result["report"] = {**job["report"], "findings": [
        {**finding, "triage": states.get(finding["fingerprint"], {"state": "open"})}
        for finding in job["report"]["findings"]
    ]}
    return result

@app.get("/health")
def health():
    with tenant(WORKSPACE) as conn:
        return {"status": "ok", "mode": "fixture",
                "ready": bool(authorize(conn, WORKSPACE, ACTOR, "read"))}

@app.get("/demo")
def overview():
    with tenant(WORKSPACE) as conn:
        epoch = authorize(conn, WORKSPACE, ACTOR, "read")
        job = get_job(conn, epoch)
        return {
            "repository": REPO, "branch": "main", "mode": "fixture",
            "scan": include_triage(conn, job, epoch) if job else None,
            "comparison": get_comparison(conn, job, epoch) if job else None,
        }

@app.post("/demo/scans", status_code=202, dependencies=[Depends(require_json)])
def start_scan(payload: ScanRequest):
    with tenant(WORKSPACE) as conn:
        epoch = authorize(conn, WORKSPACE, ACTOR, "scan")
        usage = one(conn, """
            INSERT INTO devmind.daily_scan_usage(workspace_id, day, admitted)
            VALUES (:workspace, (now() AT TIME ZONE 'UTC')::date, 1)
            ON CONFLICT (workspace_id, day) DO UPDATE
            SET admitted = devmind.daily_scan_usage.admitted + 1
            WHERE devmind.daily_scan_usage.admitted < 100
            RETURNING admitted
        """, workspace=WORKSPACE)
        if not usage:
            raise HTTPException(429, "The demo scan limit has been reached for today (UTC).")
        job = one(conn, """
            INSERT INTO devmind.jobs(id, workspace_id, repository, access_epoch, revision, profile, expected_snapshot)
            VALUES (:id, :workspace, :repo, :epoch, :revision, :profile, :snapshot)
            ON CONFLICT (workspace_id, repository) WHERE status IN ('queued', 'running') DO NOTHING
            RETURNING id, revision, status
        """, id=uuid4(), workspace=WORKSPACE, repo=REPO, epoch=epoch, revision=payload.revision,
                  profile=PROFILE, snapshot=SNAPSHOTS[payload.revision])
        if not job:
            raise HTTPException(409, "A scan is already queued or running.")
        return dict(job)

@app.put("/demo/scans/{job_id}/findings/{fingerprint}/triage", dependencies=[Depends(require_json)])
def update_triage(job_id: UUID, fingerprint: Fingerprint, payload: TriageRequest):
    reason = (payload.reason or "").strip() if payload.state == "dismissed" else ""
    if payload.state == "dismissed" and not reason:
        raise HTTPException(422, "A dismissal reason is required.")
    with tenant(WORKSPACE) as conn:
        epoch = authorize(conn, WORKSPACE, ACTOR, "triage")
        job = get_job(conn, epoch, job_id)
        if not job or not job["report"] or not any(
            finding["fingerprint"] == fingerprint for finding in job["report"]["findings"]
        ):
            raise HTTPException(404, "Finding unavailable for this scan.")
        row = one(conn, """
            INSERT INTO devmind.triage_events(workspace_id, repository, job_id, fingerprint, actor_id, state, reason)
            VALUES (:workspace, :repo, :job_id, :fingerprint, :actor, :state, :reason)
            RETURNING state, reason, occurred_at, actor_id
        """, workspace=WORKSPACE, repo=REPO, job_id=job_id, fingerprint=fingerprint,
                  actor=ACTOR, state=payload.state, reason=reason or None)
        return dict(row)
