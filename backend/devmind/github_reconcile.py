import os

from sqlalchemy import text

from . import github_binding as gb
from .db import one, tenant
from .github_provider import GitHubError
from .github_queue import QueueUnavailable, observed_at, queue

def handled(conn, repo, through, *, access_only=False):
    if through is None:
        return
    conn.execute(text("""
        UPDATE devmind.github_deliveries SET processed_at=now()
        WHERE workspace_id=:workspace AND repository=:name AND access_epoch=:access_epoch
          AND seq<=:through AND processed_at IS NULL AND (NOT :access_only OR event_kind='access')
    """), {**repo, "workspace": gb.GITHUB_WORKSPACE, "through": through, "access_only": access_only})

def reconcile(*, periodic=False):
    if not gb.provider_config():
        return 0
    with tenant(gb.GITHUB_WORKSPACE) as conn:
        if periodic:
            # One workspace and a short deduplication window. Never drop live pending work.
            conn.execute(text("""
                DELETE FROM devmind.github_deliveries d
                WHERE d.workspace_id=:workspace AND d.received_at < now() - interval '7 days'
                  AND (d.processed_at IS NOT NULL OR NOT EXISTS (
                     SELECT 1 FROM devmind.repositories r
                     WHERE r.workspace_id=d.workspace_id AND r.name=d.repository
                       AND r.access_epoch=d.access_epoch AND r.active))
            """), {"workspace": gb.GITHUB_WORKSPACE})
        repo = gb.binding(conn)
        if not repo:
            return 0
        pending = one(conn, """
            SELECT max(seq) AS through, bool_or(event_kind='push') AS push
            FROM devmind.github_deliveries
            WHERE workspace_id=:workspace AND repository=:name AND access_epoch=:access_epoch
              AND processed_at IS NULL
        """, **repo, workspace=gb.GITHUB_WORKSPACE)
        if not periodic and pending["through"] is None:
            return 0
        checked = observed_at(conn)
    wants_scan = (periodic or pending["push"]) and os.environ.get("DEVMIND_GITHUB_AUTOMATION") == "1"
    sha = None
    head_error = None
    try:
        with gb.provider() as github:
            token, branch = github.access(repo["github_installation"], repo["github_id"], repo["github_full_name"])
            if wants_scan:
                try:
                    sha = github.default_head(repo["github_full_name"], token, branch)
                except GitHubError as error:
                    head_error = error
    except GitHubError as error:
        if error.revoked:
            with tenant(gb.GITHUB_WORKSPACE) as conn:
                gb.revoke(conn, repo)
                handled(conn, repo, pending["through"])
        return error.retry_after or 30
    with tenant(gb.GITHUB_WORKSPACE) as conn:
        current = gb.binding(conn, lock=True)
        if not current or (current["name"], current["access_epoch"]) != (repo["name"], repo["access_epoch"]):
            return 0
        handled(conn, repo, pending["through"], access_only=True)
        if not gb.refresh(conn, repo, branch):
            return 0
        if head_error:
            return head_error.retry_after or 30
        if sha:
            try:
                with conn.begin_nested():
                    queue(conn, repo, sha, branch, checked)
            except QueueUnavailable as error:
                return 60 if error.status == 429 else 5
        handled(conn, repo, pending["through"])
    return 0
