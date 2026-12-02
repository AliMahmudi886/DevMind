import os
import re
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

from sqlalchemy import text

from .db import one
from .github_provider import GitHub, GitHubError

GITHUB_WORKSPACE = UUID("ae22ccfb-403b-493f-a35a-e8309bb475f0")
GITHUB_ACTOR = UUID("46adf2c5-be5d-4ed1-b94c-a96ad7adb2f2")
GITHUB_PROFILE = "github-public-v1"

def provider_config():
    app_id = os.environ.get("DEVMIND_GITHUB_APP_ID", "")
    path = os.environ.get("DEVMIND_GITHUB_KEY_FILE", "")
    if not re.fullmatch(r"[1-9][0-9]{0,18}", app_id) or not path or not Path(path).is_file():
        return None
    return app_id, Path(path)

@contextmanager
def provider():
    config = provider_config()
    if not config:
        raise GitHubError("The GitHub App has not been configured.", transient=True)
    github = GitHub(*config)
    try:
        yield github
    finally:
        github.close()

def binding(conn, *, lock=False):
    return one(conn, """
        SELECT name, access_epoch, github_id, github_installation, github_full_name, default_branch, github_head,
               last_verified_at > now() - interval '90 seconds' AS fresh
        FROM devmind.repositories
        WHERE workspace_id = :workspace AND github_id IS NOT NULL AND active
    """ + (" FOR UPDATE" if lock else ""), workspace=GITHUB_WORKSPACE)

def refresh(conn, repo, branch):
    return one(conn, """
        UPDATE devmind.repositories SET last_verified_at = now(), default_branch = :branch
        WHERE workspace_id = :workspace AND name = :name AND access_epoch = :access_epoch AND active
          AND NOT EXISTS (SELECT 1 FROM devmind.github_deliveries d
             WHERE d.workspace_id=:workspace AND d.repository=:name AND d.access_epoch=:access_epoch
               AND d.event_kind='access' AND d.processed_at IS NULL)
        RETURNING name
    """, **repo, workspace=GITHUB_WORKSPACE, branch=branch) is not None

def revoke(conn, repo):
    revoked = one(conn, """
        UPDATE devmind.repositories SET active = false, access_epoch = access_epoch + 1, last_verified_at = NULL, github_head = NULL, github_head_checked_at = NULL
        WHERE workspace_id = :workspace AND name = :name AND access_epoch = :access_epoch AND active
          AND NOT EXISTS (SELECT 1 FROM devmind.github_deliveries d
             WHERE d.workspace_id=:workspace AND d.repository=:name AND d.access_epoch=:access_epoch
               AND d.event_kind='access' AND d.processed_at IS NULL)
        RETURNING name
    """, **repo, workspace=GITHUB_WORKSPACE)
    if revoked:
        conn.execute(text("""
            UPDATE devmind.jobs SET status = 'canceled', fence = NULL, lease_until = NULL,
                finished_at = now(), error = 'Repository access was disconnected.'
            WHERE workspace_id = :workspace AND repository = :name AND access_epoch = :access_epoch
                AND status IN ('queued', 'running')
        """), {**repo, "workspace": GITHUB_WORKSPACE})
    return revoked is not None
