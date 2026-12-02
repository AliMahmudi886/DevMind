from hashlib import sha256
import hmac
import json
import os
import re
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from sqlalchemy import text

from . import github_binding as gb
from .db import one, tenant

router = APIRouter()
MAX_BODY = 2 * 1024 * 1024
SIGNATURE = re.compile(r"sha256=[a-f0-9]{64}")

def positive_id(value):
    return value if type(value) is int and 0 < value < 2**63 else None

def identity(value):
    return positive_id(value.get("id")) if isinstance(value, dict) else None

def classify(event, payload, repo):
    if identity(payload.get("installation")) != repo["github_installation"]:
        return None
    if event == "push":
        ref = payload.get("ref")
        after = payload.get("after")
        if (identity(payload.get("repository")) == repo["github_id"] and isinstance(ref, str)
                and ref.startswith("refs/heads/") and isinstance(after, str) and re.fullmatch(r"[a-f0-9]{40}", after)
                and after != "0" * 40 and payload.get("deleted") is False):
            return "push"
    if event == "installation" and payload.get("action") in ("deleted", "suspend"):
        return "access"
    if event == "installation_repositories" and payload.get("action") == "removed":
        removed = payload.get("repositories_removed")
        if isinstance(removed, list) and any(identity(entry) == repo["github_id"] for entry in removed):
            return "access"
    return None

def intake(delivery, event, payload, digest):
    with tenant(gb.GITHUB_WORKSPACE) as conn:
        repo = gb.binding(conn, lock=True)
        kind = classify(event, payload, repo) if repo else None
        if not kind:
            return {"status": "ignored"}
        inserted = one(conn, """
            INSERT INTO devmind.github_deliveries(workspace_id,repository,access_epoch,delivery_id,payload_digest,event_kind)
            VALUES (:workspace,:name,:access_epoch,:delivery,:digest,:kind)
            ON CONFLICT DO NOTHING RETURNING seq
        """, **repo, workspace=gb.GITHUB_WORKSPACE, delivery=delivery, digest=digest, kind=kind)
        if not inserted:
            return {"status": "duplicate"}
        if kind == "access":
            conn.execute(text("""
                UPDATE devmind.repositories SET last_verified_at = NULL
                WHERE workspace_id=:workspace AND name=:name AND access_epoch=:access_epoch
            """), {**repo, "workspace": gb.GITHUB_WORKSPACE})
        return {"status": "accepted"}

@router.post("/github/webhook", status_code=202)
async def receive(request: Request):
    secret = os.environ.get("DEVMIND_GITHUB_WEBHOOK_SECRET", "")
    if len(secret) < 32:
        raise HTTPException(503, "GitHub webhook intake is disabled.")
    signature = request.headers.get("x-hub-signature-256", "")
    if not SIGNATURE.fullmatch(signature):
        raise HTTPException(401, "Invalid webhook signature.")
    try:
        delivery = UUID(request.headers.get("x-github-delivery", ""))
    except ValueError as error:
        raise HTTPException(400, "Invalid GitHub delivery ID.") from error
    event = request.headers.get("x-github-event", "")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BODY:
            raise HTTPException(413, "Webhook payload exceeded the limit.")
        body.extend(chunk)
    mac = "sha256=" + hmac.new(secret.encode(), body, sha256).hexdigest()
    if not hmac.compare_digest(signature, mac):
        raise HTTPException(401, "Invalid webhook signature.")
    if event not in {"push", "installation", "installation_repositories"}:
        return {"status": "ignored"}
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError) as error:
        raise HTTPException(400, "Invalid webhook payload.") from error
    if not isinstance(payload, dict):
        raise HTTPException(400, "Invalid webhook payload.")
    return await run_in_threadpool(intake, delivery, event, payload, sha256(body).hexdigest())
