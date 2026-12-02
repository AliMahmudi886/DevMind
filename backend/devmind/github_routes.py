import hmac
import os
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import Field
from sqlalchemy.exc import IntegrityError

from . import github_binding as gb
from .scan_api import get_job, include_triage, member_can, require_json, write_triage
from .db import one, tenant
from .github_provider import GitHubError, SLUG
from .models import Contract, Fingerprint, TriageRequest

router = APIRouter(prefix="/github")
WORKSPACE = gb.GITHUB_WORKSPACE
ACTOR = gb.GITHUB_ACTOR
PROFILE = gb.GITHUB_PROFILE

class Connection(Contract):
    installation_id: Annotated[int, Field(gt=0, lt=2**63, strict=True)]
    repository: Annotated[str, Field(min_length=3, max_length=140)]

def ready():
    return bool(len(os.environ.get("DEVMIND_GITHUB_OWNER_KEY", "")) >= 32 and gb.provider_config())

def owner(request: Request):
    if not ready():
        raise HTTPException(503, "Configure the GitHub App and sandbox owner key to enable this workspace.")
    value = request.headers.get("authorization", "")
    kind, _, key = value.partition(" ")
    expected = os.environ["DEVMIND_GITHUB_OWNER_KEY"]
    if kind.lower() != "bearer" or len(key) > 1024 or not hmac.compare_digest(key.encode(), expected.encode()):
        raise HTTPException(401, "A valid sandbox owner key is required.")

def problem(error):
    status = 429 if error.retry_after else 503 if error.transient else 403 if error.revoked else 422
    headers = {"Retry-After": str(error.retry_after)} if error.retry_after else None
    return HTTPException(status, str(error), headers=headers)

def queue(conn, repo, sha, branch):
    one(conn, """
        UPDATE devmind.repositories SET github_head = :sha
        WHERE workspace_id = :workspace AND name = :name AND access_epoch = :access_epoch AND active
        RETURNING name
    """, **repo, workspace=WORKSPACE, sha=sha)
    known = one(conn, """
        SELECT id, status, expected_snapshot FROM devmind.jobs
        WHERE workspace_id = :workspace AND repository = :name AND access_epoch = :access_epoch
            AND expected_snapshot = :sha AND profile = :profile AND status IN ('queued','running','complete','partial')
    """, **repo, workspace=WORKSPACE, sha=sha, profile=PROFILE)
    if known:
        return {**known, "reused": True}
    usage = one(conn, """
        INSERT INTO devmind.daily_scan_usage (workspace_id, day, admitted)
        VALUES (:workspace, (now() AT TIME ZONE 'UTC')::date, 1)
        ON CONFLICT (workspace_id, day) DO UPDATE SET admitted = devmind.daily_scan_usage.admitted + 1
        WHERE devmind.daily_scan_usage.admitted < 100
        RETURNING admitted
    """, workspace=WORKSPACE)
    if not usage:
        raise HTTPException(429, "The workspace scan quota has been reached for today (UTC).")
    result = one(conn, """
        INSERT INTO devmind.jobs (id,workspace_id,repository,access_epoch,revision,profile,expected_snapshot,branch)
        VALUES (:id,:workspace,:name,:access_epoch,'github',:profile,:sha,:branch)
        ON CONFLICT DO NOTHING
        RETURNING id,status,expected_snapshot
    """, **repo, workspace=WORKSPACE, id=uuid4(), profile=PROFILE, sha=sha, branch=branch)
    if not result:
        raise HTTPException(409, "A repository scan is already queued or running.")
    return {**result, "reused": False}

@router.get("/config")
def config():
    return {"enabled": ready()}

@router.get("", dependencies=[Depends(owner)])
def overview():
    with tenant(WORKSPACE) as conn:
        member_can(conn, WORKSPACE, ACTOR, "read")
        repo = gb.binding(conn)
        if not repo:
            return {"mode": "github", "connection": "disconnected", "scan": None}
        response = {"mode": "github", "connection": "connected" if repo["fresh"] else "unverified",
                    "repository": repo["github_full_name"], "branch": repo["default_branch"], "scan": None}
        if repo["fresh"] and repo["github_head"]:
            scope = {"workspace": WORKSPACE, "repo": repo["name"], "profile": PROFILE}
            job = get_job(conn, repo["access_epoch"], head=repo["github_head"], **scope)
            response["scan"] = include_triage(conn, job, repo["access_epoch"], **scope) if job else None
            if job:
                response["branch"] = job["branch"]
        return response

@router.post("/connect", status_code=201, dependencies=[Depends(owner), Depends(require_json)])
def connect(payload: Connection, proof: Annotated[str | None, Header(alias="X-DevMind-GitHub-Proof")] = None):
    if not proof or not SLUG.fullmatch(payload.repository):
        raise HTTPException(422, "A repository in owner/name form and an administrator proof are required.")
    with tenant(WORKSPACE) as conn:
        member_can(conn, WORKSPACE, ACTOR, "connect")
        if gb.binding(conn):
            raise HTTPException(409, "Disconnect the selected repository before connecting another.")
    try:
        with gb.provider() as github:
            repo_id, canonical, branch, sha = github.enroll(payload.installation_id, payload.repository, proof)
        with tenant(WORKSPACE) as conn:
            member_can(conn, WORKSPACE, ACTOR, "connect")
            if gb.binding(conn, lock=True):
                raise HTTPException(409, "Disconnect the selected repository before connecting another.")
            repo = one(conn, """
                INSERT INTO devmind.repositories (workspace_id,name,github_id,github_installation,github_full_name,
                    default_branch,last_verified_at)
                VALUES (:workspace,:name,:repo_id,:installation,:canonical,:branch,now())
                ON CONFLICT (workspace_id,name) DO UPDATE SET github_installation=excluded.github_installation,
                    github_full_name=excluded.github_full_name, default_branch=excluded.default_branch,
                    active=true,last_verified_at=now(),access_epoch=devmind.repositories.access_epoch+1
                WHERE NOT devmind.repositories.active
                RETURNING name,access_epoch
            """, workspace=WORKSPACE, name=f"github:{repo_id}", repo_id=repo_id,
                       installation=payload.installation_id, canonical=canonical, branch=branch)
            if not repo:
                raise HTTPException(409, "This repository is already connected.")
            return {"repository": canonical, "branch": branch, "scan": queue(conn, repo, sha, branch)}
    except GitHubError as error:
        raise problem(error) from error
    except IntegrityError as error:
        raise HTTPException(409, "This workspace or repository already has an active connection.") from error

@router.post("/scans", status_code=202, dependencies=[Depends(owner), Depends(require_json)])
def scan(_: Contract):
    with tenant(WORKSPACE) as conn:
        member_can(conn, WORKSPACE, ACTOR, "scan")
        repo = gb.binding(conn)
        if not repo:
            raise HTTPException(404, "Connect a GitHub repository first.")
    try:
        with gb.provider() as github:
            token, branch = github.access(repo["github_installation"], repo["github_id"], repo["github_full_name"])
            sha = github.default_head(repo["github_full_name"], token, branch)
    except GitHubError as error:
        if error.revoked:
            with tenant(WORKSPACE) as conn:
                gb.revoke(conn, repo)
        raise problem(error) from error
    with tenant(WORKSPACE) as conn:
        if not gb.refresh(conn, repo, branch):
            raise HTTPException(409, "The repository connection changed. Try again.")
        return queue(conn, repo, sha, branch)

@router.post("/disconnect", dependencies=[Depends(owner), Depends(require_json)])
def disconnect(_: Contract):
    with tenant(WORKSPACE) as conn:
        member_can(conn, WORKSPACE, ACTOR, "connect")
        repo = gb.binding(conn, lock=True)
        if repo:
            gb.revoke(conn, repo)
    return {"connection": "disconnected"}

@router.put("/scans/{job_id}/findings/{fingerprint}/triage", dependencies=[Depends(owner), Depends(require_json)])
def triage(job_id: UUID, fingerprint: Fingerprint, payload: TriageRequest):
    with tenant(WORKSPACE) as conn:
        member_can(conn, WORKSPACE, ACTOR, "triage")
        repo = gb.binding(conn, lock=True)
        if not repo or not repo["fresh"]:
            raise HTTPException(403, "GitHub access could not be confirmed.")
        result = write_triage(conn, WORKSPACE, repo["name"], PROFILE, ACTOR, repo["access_epoch"],
                              job_id, fingerprint, payload)
        return {**result, "actor_id": str(ACTOR)}
