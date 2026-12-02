import hmac
import os
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Request
from pydantic import Field
from sqlalchemy.exc import IntegrityError

from . import github_binding as gb
from .scan_api import get_job, include_triage, member_can, require_json, write_triage
from .db import one, tenant
from .github_provider import GitHubError, SLUG
from .github_comparison import baseline_rows, deltas
from .github_pr import annotate, inspect_pull
from .github_queue import QueueUnavailable, observed_at, queue
from .models import Contract, Fingerprint, TriageRequest

router = APIRouter(prefix="/github")
WORKSPACE = gb.GITHUB_WORKSPACE
ACTOR = gb.GITHUB_ACTOR
PROFILE = gb.GITHUB_PROFILE

class SnapshotPair(Contract):
    baseline: Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
    head: Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]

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

@router.get("/config")
def config():
    config = {"enabled": ready()}
    if os.environ.get("DEVMIND_GITHUB_PR_CONTEXT") == "1":
        config["pull_requests"] = config["enabled"]
    return config

@router.get("", dependencies=[Depends(owner)])
def overview():
    with tenant(WORKSPACE) as conn:
        member_can(conn, WORKSPACE, ACTOR, "read")
        repo = gb.binding(conn)
        if not repo:
            return {"mode": "github", "connection": "disconnected", "scan": None}
        response = {"mode": "github", "connection": "connected" if repo["fresh"] else "unverified",
                    "repository": repo["github_full_name"], "branch": repo["default_branch"],
                    "connection_epoch": repo["access_epoch"], "scan": None}
        if repo["fresh"] and repo["github_head"]:
            scope = {"workspace": WORKSPACE, "repo": repo["name"], "profile": PROFILE}
            job = get_job(conn, repo["access_epoch"], head=repo["github_head"], advisory=repo["github_advisory_revision"],
                          analysis=repo["github_analysis_revision"], **scope)
            response["scan"] = include_triage(conn, job, repo["access_epoch"], **scope) if job else None
            if job:
                response["branch"] = job["branch"]
                response["baselines"] = [{"sha": row["sha"], "finished_at": row["finished_at"]}
                                         for row in baseline_rows(conn, repo, job)]
        return response

@router.post("/connect", status_code=201, dependencies=[Depends(owner), Depends(require_json)])
def connect(payload: Connection, proof: Annotated[str | None, Header(alias="X-DevMind-GitHub-Proof")] = None):
    if not proof or not SLUG.fullmatch(payload.repository):
        raise HTTPException(422, "A repository in owner/name form and an administrator proof are required.")
    with tenant(WORKSPACE) as conn:
        member_can(conn, WORKSPACE, ACTOR, "connect")
        checked = observed_at(conn)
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
            return {"repository": canonical, "branch": branch, "scan": queue(conn, repo, sha, branch, checked)}
    except GitHubError as error:
        raise problem(error) from error
    except QueueUnavailable as error:
        raise HTTPException(error.status, str(error)) from error
    except IntegrityError as error:
        raise HTTPException(409, "This workspace or repository already has an active connection.") from error

@router.post("/scans", status_code=202, dependencies=[Depends(owner), Depends(require_json)])
def scan(_: Contract):
    with tenant(WORKSPACE) as conn:
        member_can(conn, WORKSPACE, ACTOR, "scan")
        repo = gb.binding(conn)
        checked = observed_at(conn)
        if not repo:
            raise HTTPException(404, "Connect a GitHub repository first.")
    try:
        with gb.provider() as github:
            token, branch = github.access(repo["github_installation"], repo["github_id"], repo["github_full_name"])
    except GitHubError as error:
        if error.revoked:
            with tenant(WORKSPACE) as conn:
                gb.revoke(conn, repo)
        raise problem(error) from error
    try:
        with gb.provider() as github:
            sha = github.default_head(repo["github_full_name"], token, branch)
    except GitHubError as error:
        raise problem(error) from error
    try:
        with tenant(WORKSPACE) as conn:
            if not gb.refresh(conn, repo, branch):
                raise HTTPException(409, "The repository connection changed or access needs rechecking.")
            return queue(conn, repo, sha, branch, checked)
    except QueueUnavailable as error:
        raise HTTPException(error.status, str(error)) from error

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

@router.post("/comparison", dependencies=[Depends(owner), Depends(require_json)])
def comparison(payload: SnapshotPair):
    with tenant(WORKSPACE) as conn:
        member_can(conn, WORKSPACE, ACTOR, "read")
        repo = gb.binding(conn)
        if not repo or not repo["fresh"] or repo["github_head"] != payload.head:
            return {"available": False, "reason": "The selected snapshot or GitHub connection changed."}
        current = get_job(conn, repo["access_epoch"], workspace=WORKSPACE, repo=repo["name"], profile=PROFILE,
                          head=payload.head, advisory=repo["github_advisory_revision"],
                          analysis=repo["github_analysis_revision"])
        candidates = baseline_rows(conn, repo, current, payload.baseline)
        if not candidates or not current:
            return {"available": False, "reason": "No matching baseline was scanned on this branch."}
        previous = candidates[0]["report"]
    try:
        with gb.provider() as github:
            token, branch = github.access(repo["github_installation"], repo["github_id"], repo["github_full_name"])
            if branch != current["branch"] or not github.ancestor(repo["github_full_name"], token, payload.baseline, payload.head):
                return {"available": False, "reason": "GitHub could not confirm the baseline as an ancestor on the current default branch."}
    except GitHubError as error:
        return {"available": False, "reason": "GitHub ancestry could not be verified.", "retry_after": error.retry_after}
    with tenant(WORKSPACE) as conn:
        fresh = gb.binding(conn, lock=True)
        if not fresh or not fresh["fresh"] or (fresh["name"], fresh["access_epoch"], fresh["github_head"], fresh["github_advisory_revision"], fresh["github_analysis_revision"]) != (
            repo["name"], repo["access_epoch"], payload.head, repo["github_advisory_revision"], repo["github_analysis_revision"]
        ):
            return {"available": False, "reason": "The selected snapshot or GitHub connection changed."}
        return deltas(previous, current["report"])

@router.get("/pulls/{number}", dependencies=[Depends(owner)])
def pull_request(number: Annotated[int, Path(gt=0, le=2_147_483_647)]):
    if os.environ.get("DEVMIND_GITHUB_PR_CONTEXT") != "1":
        raise HTTPException(503, "Pull request context is disabled for this DevMind instance.")
    with tenant(WORKSPACE) as conn:
        member_can(conn, WORKSPACE, ACTOR, "read")
        repo = gb.binding(conn)
        if not repo or not repo["fresh"]:
            raise HTTPException(403, "GitHub access could not be confirmed.")
    try:
        with gb.provider() as github:
            token, _ = github.access(repo["github_installation"], repo["github_id"], repo["github_full_name"],
                                     pull_requests=True)
            result = inspect_pull(github, repo, token, number)
    except GitHubError as error:
        raise problem(error) from error
    with tenant(WORKSPACE) as conn:
        fresh = gb.binding(conn, lock=True)
        if not fresh or not fresh["fresh"] or (fresh["name"], fresh["access_epoch"]) != (repo["name"], repo["access_epoch"]):
            raise HTTPException(409, "The GitHub repository connection changed.")
        if result["merge_base"] and (result["files"] or not result["issues"]):
            scope = {"workspace": WORKSPACE, "repo": repo["name"], "profile": PROFILE}
            current = get_job(conn, repo["access_epoch"], head=result["head"], **scope)
            previous = get_job(conn, repo["access_epoch"], head=result["merge_base"],
                               advisory=current["advisory_revision"] if current else None,
                               analysis=current["analysis_revision"] if current else None, **scope)
            annotate(result, previous["report"] if previous else None, current["report"] if current else None)
    return result
