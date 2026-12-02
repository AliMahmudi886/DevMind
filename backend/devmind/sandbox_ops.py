import hmac
import os
import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import text

from .db import one, tenant
from .github_binding import GITHUB_WORKSPACE
from .settings import SPOOL

router = APIRouter()

def operator(request: Request):
    key = os.environ.get("DEVMIND_OPERATOR_KEY", "")
    if len(key) < 32:
        raise HTTPException(503, "Sandbox operator status is disabled.")
    scheme, _, credentials = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or len(credentials) > 1024 or not hmac.compare_digest(
        key.encode(), credentials.encode()
    ):
        raise HTTPException(401, "A valid sandbox operator key is required.")

@router.get("/ops/status", dependencies=[Depends(operator)])
def status(response: Response):
    response.headers["Cache-Control"] = "no-store"
    with tenant(GITHUB_WORKSPACE) as conn:
        counts = one(conn, """
            SELECT count(*) FILTER(WHERE status='queued') AS queued,
                   count(*) FILTER(WHERE status='running') AS running,
                   count(*) FILTER(WHERE status='running' AND lease_until <= now()) AS expired_leases,
                   count(*) FILTER(WHERE status='failed' AND finished_at > now()-interval '24 hours') AS failed_24h,
                   floor(extract(epoch FROM (now() - min(created_at) FILTER(WHERE status='queued'))))::int AS oldest_queued_seconds
            FROM devmind.jobs WHERE workspace_id=:workspace
        """, workspace=GITHUB_WORKSPACE)
        mailbox = one(conn, """
            SELECT count(*) AS pending_deliveries
            FROM devmind.github_deliveries d JOIN devmind.repositories r
              ON (r.workspace_id,r.name,r.access_epoch)=(d.workspace_id,d.repository,d.access_epoch)
            WHERE d.workspace_id=:workspace AND r.active AND d.processed_at IS NULL
        """, workspace=GITHUB_WORKSPACE)
        recent = one(conn, """
            SELECT max(occurred_at) FILTER(WHERE action='purged') AS last_purge_at,
                   count(*) FILTER(WHERE action='revoked' AND occurred_at > now()-interval '24 hours') AS revocations_24h
            FROM devmind.sandbox_audit WHERE workspace_id=:workspace
        """, workspace=GITHUB_WORKSPACE)
        worker = one(conn, """
            SELECT floor(extract(epoch FROM now()-seen_at))::int AS age_seconds,parser_age_seconds
            FROM devmind.sandbox_worker WHERE workspace_id=:workspace
        """, workspace=GITHUB_WORKSPACE)
    worker_age = worker["age_seconds"] if worker else None
    parser_age = (worker["parser_age_seconds"] + worker_age if worker and worker["parser_age_seconds"] is not None
                  else None)
    worker_fresh = worker_age is not None and 0 <= worker_age <= 180
    return {**counts, **mailbox, **recent, "worker_age_seconds": worker_age, "parser_age_seconds": parser_age,
            "worker": "healthy" if worker_fresh else "unknown" if worker_age is None else "stale",
            "parser": "healthy" if worker_fresh and parser_age is not None and parser_age <= 35 else "unverified"}

def heartbeat(spool: Path = SPOOL):
    try:
        timestamp = (spool / "results" / ".parser-heartbeat").stat().st_mtime
        age = max(0, min(86400, int(time.time() - timestamp)))
    except OSError:
        age = None
    with tenant(GITHUB_WORKSPACE) as conn:
        conn.execute(text("""
            INSERT INTO devmind.sandbox_worker(workspace_id,seen_at,parser_age_seconds)
            VALUES (:workspace,now(),:age)
            ON CONFLICT (workspace_id) DO UPDATE SET seen_at=excluded.seen_at,parser_age_seconds=excluded.parser_age_seconds
        """), {"workspace": GITHUB_WORKSPACE, "age": age})

def maintenance():
    with tenant(GITHUB_WORKSPACE) as conn:
        return one(conn, "SELECT devmind.purge_sandbox() AS count")["count"]
