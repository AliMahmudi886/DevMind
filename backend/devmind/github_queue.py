from uuid import uuid4

from .db import one
from .github_binding import GITHUB_PROFILE as PROFILE, GITHUB_WORKSPACE as WORKSPACE

class QueueUnavailable(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status

def observed_at(conn):
    return one(conn, "SELECT clock_timestamp() AS checked")["checked"]

def queue(conn, repo, sha, branch, checked):
    updated = one(conn, """
        UPDATE devmind.repositories
        SET github_head = :sha, github_head_checked_at = :checked
        WHERE workspace_id = :workspace AND name = :name AND access_epoch = :access_epoch AND active
          AND (github_head_checked_at IS NULL OR github_head_checked_at <= :checked)
        RETURNING name
    """, **repo, workspace=WORKSPACE, sha=sha, checked=checked)
    if not updated:
        raise QueueUnavailable(409, "A newer head or connection was already verified. Try again.")
    known = one(conn, """
        SELECT id, status, expected_snapshot FROM devmind.jobs
        WHERE workspace_id = :workspace AND repository = :name AND access_epoch = :access_epoch
            AND expected_snapshot = :sha AND profile = :profile AND status IN ('queued','running','complete','partial')
    """, **repo, workspace=WORKSPACE, sha=sha, profile=PROFILE)
    if known:
        return {**known, "reused": True}
    usage = one(conn, """
        INSERT INTO devmind.daily_scan_usage (workspace_id,day,admitted)
        VALUES (:workspace, (now() AT TIME ZONE 'UTC')::date, 1)
        ON CONFLICT (workspace_id,day) DO UPDATE SET admitted = devmind.daily_scan_usage.admitted + 1
        WHERE devmind.daily_scan_usage.admitted < 100
        RETURNING admitted
    """, workspace=WORKSPACE)
    if not usage:
        raise QueueUnavailable(429, "The workspace scan quota has been reached for today (UTC).")
    result = one(conn, """
        INSERT INTO devmind.jobs (id,workspace_id,repository,access_epoch,revision,profile,expected_snapshot,branch)
        VALUES (:id,:workspace,:name,:access_epoch,'github',:profile,:sha,:branch)
        ON CONFLICT DO NOTHING
        RETURNING id,status,expected_snapshot
    """, **repo, workspace=WORKSPACE, id=uuid4(), profile=PROFILE, sha=sha, branch=branch)
    if not result:
        raise QueueUnavailable(409, "A repository scan is already queued or running.")
    return {**result, "reused": False}
