"""Single-table DynamoDB store for idempotency dedup, daily rate limiting, and FinOps logs.

Cost guardrails:
- Compact items only (< 1 KB each; never store full diffs or full comment bodies).
- Tiered TTL auto-expiration (free deletions in DynamoDB):
    * Dedup keys : 7 days
    * Daily rate : 30 days
    * FinOps log : 90 days
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import os
import time
from typing import Any

DEDUP_TTL_SECONDS = 7 * 86400
RATE_TTL_SECONDS = 30 * 86400
FINOPS_TTL_SECONDS = 90 * 86400
DEFAULT_DAILY_REVIEW_LIMIT = 50

_dynamodb_resource: Any = None


def _get_table(table_name: str) -> Any:
    global _dynamodb_resource
    if _dynamodb_resource is None:
        import boto3

        _dynamodb_resource = boto3.resource("dynamodb")
    return _dynamodb_resource.Table(table_name)


def _utc_date_str(now_utc: datetime | None = None) -> str:
    dt = now_utc or datetime.now(timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")


def _is_conditional_check_failed(exc: Exception) -> bool:
    resp = getattr(exc, "response", None)
    if isinstance(resp, dict):
        code = (resp.get("Error") or {}).get("Code")
        return code == "ConditionalCheckFailedException"
    return type(exc).__name__ == "ConditionalCheckFailedException"


def claim_review_dedup(
    repo: str,
    pr_number: int,
    head_sha: str,
    *,
    table_name: str | None = None,
    table: Any = None,
    now_ts: int | None = None,
) -> bool:
    """Atomically claim (repo, pr_number, head_sha) so webhook retries don't double-bill.

    Returns True if claimed (first time seeing this SHA), False if already processed.
    If no table is configured, returns True (no-op fallback).
    """
    if not head_sha:
        return True
    name = table_name if table_name is not None else os.environ.get("REVIEW_TABLE_NAME", "").strip()
    if table is None and not name:
        return True

    tbl = table or _get_table(name)
    now = int(now_ts if now_ts is not None else time.time())
    try:
        tbl.put_item(
            Item={
                "PK": f"DEDUP#{repo}#{pr_number}",
                "SK": f"SHA#{head_sha}",
                "repo": repo,
                "pr_number": int(pr_number),
                "head_sha": head_sha,
                "created_at": now,
                "ttl": now + DEDUP_TTL_SECONDS,
            },
            ConditionExpression="attribute_not_exists(PK)",
        )
        return True
    except Exception as exc:
        if _is_conditional_check_failed(exc):
            return False
        raise


def check_and_increment_daily_limit(
    limit: int = DEFAULT_DAILY_REVIEW_LIMIT,
    *,
    table_name: str | None = None,
    table: Any = None,
    now_utc: datetime | None = None,
    now_ts: int | None = None,
) -> tuple[bool, int]:
    """Atomically increment UTC daily review counter if strictly below `limit`.

    Returns (allowed, new_count). When disallowed, new_count equals `limit`.
    """
    name = table_name if table_name is not None else os.environ.get("REVIEW_TABLE_NAME", "").strip()
    if table is None and not name:
        return True, 0

    tbl = table or _get_table(name)
    date_str = _utc_date_str(now_utc)
    now = int(now_ts if now_ts is not None else time.time())
    safe_limit = max(0, int(limit))
    if safe_limit == 0:
        return False, 0

    try:
        resp = tbl.update_item(
            Key={"PK": f"RATE#{date_str}", "SK": "COUNTER"},
            UpdateExpression="SET #c = if_not_exists(#c, :zero) + :one, #ttl = :ttl",
            ConditionExpression="attribute_not_exists(#c) OR #c < :limit",
            ExpressionAttributeNames={"#c": "count", "#ttl": "ttl"},
            ExpressionAttributeValues={
                ":zero": 0,
                ":one": 1,
                ":limit": safe_limit,
                ":ttl": now + RATE_TTL_SECONDS,
            },
            ReturnValues="UPDATED_NEW",
        )
        new_count = int((resp.get("Attributes") or {}).get("count", 1))
        return True, new_count
    except Exception as exc:
        if _is_conditional_check_failed(exc):
            return False, safe_limit
        raise


def record_finops(
    *,
    repo: str,
    pr_number: int,
    head_sha: str,
    model: str,
    input_tokens: int,
    cached_input_tokens: int,
    output_tokens: int,
    latency_s: float,
    cost_usd: float | None,
    risk_level: str,
    finding_count: int,
    redacted_secrets: int = 0,
    is_private: bool = False,
    table_name: str | None = None,
    table: Any = None,
    now_utc: datetime | None = None,
    now_ts: int | None = None,
) -> bool:
    """Persist a compact (< 1 KB) FinOps review record with 90-day TTL."""
    name = table_name if table_name is not None else os.environ.get("REVIEW_TABLE_NAME", "").strip()
    if table is None and not name:
        return False

    tbl = table or _get_table(name)
    date_str = _utc_date_str(now_utc)
    now = int(now_ts if now_ts is not None else time.time())
    sha_short = (head_sha or "unknown")[:12]

    item: dict[str, Any] = {
        "PK": f"FINOPS#{date_str}",
        "SK": f"PR#{repo}#{pr_number}#{sha_short}",
        "date_utc": date_str,
        "repo": repo,
        "pr_number": int(pr_number),
        "head_sha": head_sha,
        "model": model,
        "input_tokens": int(input_tokens),
        "cached_input_tokens": int(cached_input_tokens),
        "output_tokens": int(output_tokens),
        "latency_s": Decimal(f"{float(latency_s):.4f}"),
        "risk_level": str(risk_level).upper(),
        "finding_count": int(finding_count),
        "redacted_secrets": int(redacted_secrets),
        "is_private": bool(is_private),
        "created_at": now,
        "ttl": now + FINOPS_TTL_SECONDS,
    }
    if cost_usd is not None:
        item["cost_usd"] = Decimal(f"{float(cost_usd):.8f}")

    tbl.put_item(Item=item)
    return True
