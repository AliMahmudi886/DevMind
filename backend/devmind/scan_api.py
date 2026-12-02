from fastapi import HTTPException, Request
from sqlalchemy import text

from .db import one
from .settings import PROFILE, REPO, WORKSPACE

PERMISSIONS = {
    "owner": {"read", "scan", "triage", "connect"},
    "member": {"read", "scan", "triage"},
    "viewer": {"read"},
}

def require_json(request: Request):
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(415, "Send JSON for this action.")

def member_can(conn, workspace, actor, action):
    role = one(conn, """
        SELECT role FROM devmind.memberships WHERE workspace_id = :workspace AND actor_id = :actor
    """, workspace=workspace, actor=actor)
    if not role or action not in PERMISSIONS[role["role"]]:
        raise HTTPException(403, "This action is unavailable for your workspace role.")

def get_job(conn, epoch, job_id=None, *, workspace=WORKSPACE, repo=REPO, profile=PROFILE, head=None, advisory=None, analysis=None):
    return one(conn, """
        SELECT j.id, j.revision, j.status, j.attempts, j.error, j.created_at, j.finished_at, j.expected_snapshot, j.branch, j.advisory_revision, j.analysis_revision, r.report
        FROM devmind.jobs j
        LEFT JOIN devmind.scan_results r
            ON (r.workspace_id, r.repository, r.job_id) = (j.workspace_id, j.repository, j.id)
        WHERE j.workspace_id = :workspace AND j.repository = :repo AND j.access_epoch = :epoch
          AND j.profile = :profile AND (CAST(:job_id AS uuid) IS NULL OR j.id = :job_id)
          AND (CAST(:head AS text) IS NULL OR j.expected_snapshot = :head)
          AND (CAST(:advisory AS text) IS NULL OR j.advisory_revision = :advisory)
          AND (CAST(:analysis AS text) IS NULL OR j.analysis_revision = :analysis)
        ORDER BY j.created_at DESC, j.id DESC LIMIT 1
    """, workspace=workspace, repo=repo, epoch=epoch, profile=profile, job_id=job_id, head=head, advisory=advisory, analysis=analysis)

def include_triage(conn, job, epoch, *, workspace=WORKSPACE, repo=REPO, profile=PROFILE):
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
    """), {"workspace": workspace, "repo": repo, "epoch": epoch, "profile": profile}).mappings()
    states = {row["fingerprint"]: dict(row) for row in triage}
    result = dict(job)
    result["report"] = {**job["report"], "findings": [
        {**finding, "triage": states.get(finding["fingerprint"], {"state": "open"})}
        for finding in job["report"]["findings"]
    ]}
    return result

def write_triage(conn, workspace, repo, profile, actor, epoch, job_id, fingerprint, payload):
    reason = (payload.reason or "").strip() if payload.state == "dismissed" else ""
    if payload.state == "dismissed" and not reason:
        raise HTTPException(422, "A dismissal reason is required.")
    job = get_job(conn, epoch, job_id, workspace=workspace, repo=repo, profile=profile)
    if not job or not job["report"] or not any(
        finding["fingerprint"] == fingerprint for finding in job["report"]["findings"]
    ):
        raise HTTPException(404, "Finding unavailable for this scan.")
    row = one(conn, """
        INSERT INTO devmind.triage_events(workspace_id, repository, job_id, fingerprint, actor_id, state, reason)
        VALUES (:workspace, :repo, :job_id, :fingerprint, :actor, :state, :reason)
        RETURNING state, reason, occurred_at, actor_id
    """, workspace=workspace, repo=repo, job_id=job_id, fingerprint=fingerprint,
              actor=actor, state=payload.state, reason=reason or None)
    return dict(row)
