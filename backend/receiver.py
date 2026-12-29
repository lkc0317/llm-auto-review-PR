"""Receiver Lambda: verifies GitHub Webhook HMAC signature and invokes Worker async.

Keeps response latency well under GitHub's 10-second webhook timeout.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from typing import Any

ALLOWED_ACTIONS = frozenset({"opened", "synchronize", "ready_for_review"})
_lambda_client: Any = None


def _get_lambda_client() -> Any:
    global _lambda_client
    if _lambda_client is None:
        import boto3

        _lambda_client = boto3.client("lambda")
    return _lambda_client


def _response(status_code: int, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }


def _lower_headers(event: dict[str, Any]) -> dict[str, str]:
    raw = event.get("headers") or {}
    return {str(k).lower(): str(v) for k, v in raw.items()}


def _decode_raw_body(event: dict[str, Any]) -> bytes:
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        return base64.b64decode(body)
    return body.encode("utf-8") if isinstance(body, str) else bytes(body)


def verify_github_signature(raw_body: bytes, signature_header: str, secret: str) -> bool:
    """Validate X-Hub-Signature-256 using constant-time HMAC comparison."""
    if not secret or not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


def extract_review_job(payload: dict[str, Any], event_name: str) -> tuple[dict[str, Any] | None, str]:
    """Validate webhook event/action/fork rules and build minimal worker job payload."""
    if event_name == "ping":
        return None, "pong"
    if event_name != "pull_request":
        return None, f"ignored_event:{event_name}"

    action = str(payload.get("action") or "")
    if action not in ALLOWED_ACTIONS:
        return None, f"ignored_action:{action}"

    pr = payload.get("pull_request") or {}
    if pr.get("draft") is True:
        return None, "skipped_draft_pr"

    repo = payload.get("repository") or {}
    repo_full = str(repo.get("full_name") or "")
    pr_number = pr.get("number")
    installation = payload.get("installation") or {}
    installation_id = installation.get("id")

    # Security guardrail: ignore PRs opened from external forks
    head_repo = (pr.get("head") or {}).get("repo") or {}
    head_full = str(head_repo.get("full_name") or "")
    if head_repo.get("fork") is True or (head_full and repo_full and head_full != repo_full):
        return None, "skipped_fork_pr"

    if not (repo_full and pr_number and installation_id):
        return None, "missing_required_fields"

    job = {
        "repo": repo_full,
        "pr_number": int(pr_number),
        "installation_id": int(installation_id),
        "action": action,
        "head_sha": str((pr.get("head") or {}).get("sha") or ""),
        "is_private": bool(repo.get("private", False)),
    }
    return job, "accepted"


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    webhook_secret = os.environ.get("GITHUB_WEBHOOK_SECRET", "")
    worker_name = os.environ.get("WORKER_FUNCTION_NAME", "")

    headers = _lower_headers(event)
    raw_body = _decode_raw_body(event)
    signature = headers.get("x-hub-signature-256", "")
    if not verify_github_signature(raw_body, signature, webhook_secret):
        return _response(401, {"error": "invalid_signature"})

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _response(400, {"error": "invalid_json"})

    event_name = headers.get("x-github-event", "")
    job, reason = extract_review_job(payload, event_name)
    if job is None:
        return _response(200, {"status": "skipped", "reason": reason})

    if not worker_name:
        return _response(500, {"error": "worker_not_configured"})

    client = _get_lambda_client()
    client.invoke(
        FunctionName=worker_name,
        InvocationType="Event",
        Payload=json.dumps(job).encode("utf-8"),
    )
    return _response(202, {"status": "queued", "repo": job["repo"], "pr_number": job["pr_number"]})
