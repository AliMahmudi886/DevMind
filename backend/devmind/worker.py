import json
import logging
import time
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import text

from .db import engine, one, tenant
from .models import Report
from .settings import MAX_OUTPUT, PROFILE, REPO, SPOOL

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

def analyze_fixture(job):
    token = job["fence"].hex
    pending = SPOOL / "requests" / (token + ".json")
    temporary = pending.with_suffix(".tmp")
    result = SPOOL / "results" / pending.name
    try:
        temporary.write_text(json.dumps({"revision": job["revision"]}), encoding="utf-8")
        temporary.replace(pending)
        deadline = time.monotonic() + WAIT_SECONDS
        while time.monotonic() < deadline:
            if result.is_file():
                with result.open("rb") as stream:
                    raw = stream.read(MAX_OUTPUT + 1)
                if len(raw) > MAX_OUTPUT:
                    raise ValueError("Result exceeded bound")
                report = Report.model_validate_json(raw)
                if report.snapshot != job["expected_snapshot"]:
                    raise ValueError("Report does not match the admitted snapshot")
                return report
            time.sleep(POLL_SECONDS)
        raise TimeoutError("Analyzer did not respond")
    finally:
        temporary.unlink(missing_ok=True)
        pending.unlink(missing_ok=True)
        result.unlink(missing_ok=True)

def finish(job, report=None, canceled=False):
    with tenant(job["workspace_id"]) as conn:
        allowed = binding_active(conn, job, lock=True)
        status = "canceled" if canceled or not allowed else (
            report.status if report else "queued" if job["attempts"] < 3 else "failed"
        )
        still_owned = one(conn, """
            UPDATE devmind.jobs
            SET status = :status, finished_at = CASE WHEN :status = 'queued' THEN NULL ELSE now() END,
                lease_until = NULL, fence = NULL, error = :error
            WHERE id = :id AND workspace_id = :workspace_id AND repository = :repository
              AND fence = :fence AND status = 'running' AND lease_until > now()
            RETURNING id
        """, **job, status=status,
            error="The fixture analyzer failed. Try the scan again." if status == "failed" else None)
        if still_owned and status in {"complete", "partial"}:
            conn.execute(text("""
                INSERT INTO devmind.scan_results(workspace_id, repository, job_id, snapshot, report)
                VALUES (:workspace_id, :repository, :id, :snapshot, CAST(:report AS jsonb))
            """), {**job, "snapshot": report.snapshot, "report": report.model_dump_json()})

def clean_spool():
    cutoff = time.time() - 150
    for directory in ("requests", "results"):
        for file in (SPOOL / directory).iterdir():
            try:
                if file.is_file() and file.stat().st_mtime < cutoff:
                    file.unlink(missing_ok=True)
            except FileNotFoundError:
                continue

def process_job(job):
    with tenant(job["workspace_id"]) as conn:
        accepted = one(conn, """
            SELECT expected_snapshot FROM devmind.jobs
            WHERE workspace_id = :workspace_id AND id = :id AND profile = :profile AND fence = :fence
        """, **job, profile=PROFILE)
        active = job["repository"] == REPO and binding_active(conn, job)
    if not active or not accepted:
        finish(job, canceled=True)
        return
    job = {**job, **accepted}
    try:
        report = analyze_fixture(job)
    except (TimeoutError, OSError, ValueError, ValidationError):
        LOG.warning("Fixture analyzer attempt %d failed", job["attempts"])
        finish(job)
    else:
        finish(job, report)

def main():
    logging.basicConfig(level=logging.INFO)
    while True:
        try:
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
