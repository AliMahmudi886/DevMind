import json
import logging
import time
from uuid import uuid4

from sqlalchemy import text

from . import github_binding as gb
from .advisory_cache import UNAVAILABLE, stage_index
from .db import engine, one, tenant
from .github_provider import GitHubError
from .github_reconcile import reconcile
from .models import Report
from .sandbox_ops import heartbeat, maintenance
from .settings import MAX_OUTPUT, PROFILE, REPO, SPOOL, WORKSPACE

LOG = logging.getLogger("devmind.worker")
POLL_SECONDS = 0.25
WAIT_SECONDS = 25

def claim():
    fence = uuid4()
    with engine.begin() as conn:
        job = one(conn, "SELECT * FROM devmind.claim_job(:fence)", fence=fence)
    return ({**job, "fence": fence} if job else None)

def binding_active(conn, job, lock=False):
    if lock:
        row = one(conn, "SELECT devmind.lock_binding(:repository, :access_epoch) AS active", **job)
        return row["active"]
    return one(conn, """
        SELECT 1 FROM devmind.repositories
        WHERE workspace_id = :workspace_id AND name = :repository AND access_epoch = :access_epoch AND active
    """, **job) is not None

def analyze_snapshot(job, github=None, repo=None, token=None):
    key = job["fence"].hex
    pending = SPOOL / "requests" / (key + ".json")
    temporary = pending.with_suffix(".tmp")
    archive = pending.with_name(key + ".tar.gz")
    download = archive.with_suffix(".tmp")
    index_path = pending.with_name(key + ".advisory.json")
    result = SPOOL / "results" / pending.name
    try:
        request = {"revision": job["revision"], "analyzerRevision": job["analysis_revision"]}
        if github:
            github.archive(repo["github_full_name"], token, job["expected_snapshot"], download)
            download.replace(archive)
            request.update(sha=job["expected_snapshot"], repositoryId=str(repo["github_id"]))
            revision = job["advisory_revision"]
            if revision != UNAVAILABLE:
                try:
                    stage_index(revision, index_path)
                except (OSError, ValueError) as error:
                    raise GitHubError("The pinned npm advisory index is unavailable or invalid.") from error
                request["indexRevision"] = revision
        temporary.write_text(json.dumps(request), encoding="utf-8")
        temporary.replace(pending)
        deadline = time.monotonic() + WAIT_SECONDS
        next_binding_check = 0
        while time.monotonic() < deadline:
            if github and time.monotonic() >= next_binding_check:
                with tenant(job["workspace_id"]) as conn:
                    if not binding_active(conn, job):
                        raise GitHubError("The repository connection was revoked.", revoked=True)
                next_binding_check = time.monotonic() + 1
            if result.is_file():
                with result.open("rb") as stream:
                    raw = stream.read(MAX_OUTPUT + 1)
                if len(raw) > MAX_OUTPUT:
                    raise ValueError("Result exceeded bound")
                report = Report.model_validate_json(raw)
                if (report.snapshot != job["expected_snapshot"] or report.analyzer != job["analysis_revision"]
                        or github and (not report.sourceDigest or report.advisory != job["advisory_revision"])):
                    raise ValueError("Report does not match the admitted snapshot")
                return report
            time.sleep(POLL_SECONDS)
        raise TimeoutError("Analyzer did not respond")
    finally:
        for path in (temporary, pending, result, archive, download, index_path):
            try:
                path.unlink(missing_ok=True)
            except PermissionError:
                # The isolated parser may still be closing the file on Windows.
                continue

def finish(job, report=None, canceled=False, *, terminal=False, retry_after=1, error=None):
    with tenant(job["workspace_id"]) as conn:
        allowed = binding_active(conn, job, lock=True)
        status = "canceled" if canceled or not allowed else (
            report.status if report else "queued" if not terminal and job["attempts"] < 3 else "failed"
        )
        still_owned = one(conn, """
            UPDATE devmind.jobs
            SET status = :status, finished_at = CASE WHEN :status = 'queued' THEN NULL ELSE now() END,
                lease_until = NULL, fence = NULL, error = :error,
                available_at = now() + (:retry_after * interval '1 second')
            WHERE id = :id AND workspace_id = :workspace_id AND repository = :repository
              AND fence = :fence AND status = 'running' AND lease_until > now()
            RETURNING id
        """, **job, status=status, retry_after=retry_after,
            error=(error or "The analyzer could not read this source snapshot.") if status == "failed" else None)
        if still_owned and status in {"complete", "partial"}:
            conn.execute(text("""
                INSERT INTO devmind.scan_results(workspace_id, repository, job_id, snapshot, report)
                VALUES (:workspace_id, :repository, :id, :snapshot, CAST(:report AS jsonb))
            """), {**job, "snapshot": report.snapshot, "report": report.model_dump_json(exclude_none=False)})

def clean_spool():
    cutoff = time.time() - 150
    for directory in ("requests", "results"):
        for file in (SPOOL / directory).iterdir():
            try:
                if file.is_file() and file.stat().st_mtime < cutoff:
                    file.unlink(missing_ok=True)
            except (FileNotFoundError, PermissionError):
                continue

def check_access(repo):
    with gb.provider() as github:
        _, branch = github.access(repo["github_installation"], repo["github_id"], repo["github_full_name"])
    with tenant(gb.GITHUB_WORKSPACE) as conn:
        return gb.refresh(conn, repo, branch)

def process_job(job):
    remote = job["revision"] == "github"
    workspace = gb.GITHUB_WORKSPACE if remote else WORKSPACE
    profile = gb.GITHUB_PROFILE if remote else PROFILE
    with tenant(job["workspace_id"]) as conn:
        accepted = one(conn, """
            SELECT expected_snapshot, advisory_revision, analysis_revision FROM devmind.jobs
            WHERE workspace_id = :workspace_id AND id = :id AND profile = :profile AND fence = :fence
        """, **job, profile=profile)
        active = job["workspace_id"] == workspace and binding_active(conn, job)
        repo = gb.binding(conn) if remote and active else None
    if not active or not accepted or (remote and (not repo or
            (repo["name"], repo["access_epoch"]) != (job["repository"], job["access_epoch"]))) or (
            not remote and job["repository"] != REPO):
        finish(job, canceled=True)
        return
    job = {**job, **accepted}
    try:
        if remote:
            with gb.provider() as github:
                token, branch = github.access(repo["github_installation"], repo["github_id"], repo["github_full_name"])
                with tenant(workspace) as conn:
                    refreshed = gb.refresh(conn, repo, branch)
                if not refreshed:
                    finish(job, canceled=True)
                    return
                report = analyze_snapshot(job, github, repo, token)
            if not check_access(repo):
                finish(job, canceled=True)
                return
        else:
            report = analyze_snapshot(job)
    except GitHubError as error:
        if error.revoked:
            with tenant(workspace) as conn:
                gb.revoke(conn, repo)
        finish(job, canceled=error.revoked, terminal=not error.transient, retry_after=max(2, error.retry_after),
               error=str(error))
    except (TimeoutError, OSError, ValueError):
        LOG.warning("Analyzer attempt %d failed", job["attempts"])
        finish(job)
    else:
        finish(job, report)

def main():
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    mailbox_at = periodic_at = heartbeat_at = maintenance_at = 0
    while True:
        try:
            now = time.monotonic()
            if now >= heartbeat_at:
                heartbeat_at = now + 10
                heartbeat()
            if now >= maintenance_at:
                maintenance_at = now + 300
                maintenance()
            if now >= mailbox_at:
                periodic = now >= periodic_at
                delay = reconcile(periodic=periodic)
                mailbox_at = time.monotonic() + max(5, delay)
                if periodic:
                    periodic_at = time.monotonic() + 30
            clean_spool()
            job = claim()
            if job:
                process_job(job)
                continue
        except Exception as error:
            LOG.error("Worker loop error (%s)", type(error).__name__)
            time.sleep(2)
        time.sleep(POLL_SECONDS * 2)

if __name__ == "__main__":
    main()
