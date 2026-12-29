"""Aggregates DynamoDB FinOps records into a compact public-safe dashboard.json for S3.

Privacy rule:
- Public repositories expose full `owner/repo` and clickable PR link.
- Private repositories (`is_private=True`) are redacted to `"private-repo"` with no URL,
  while keeping aggregate token, latency, cost, and risk metrics intact.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from typing import Any

_s3_client: Any = None


def _get_s3_client() -> Any:
    global _s3_client
    if _s3_client is None:
        import boto3

        _s3_client = boto3.client("s3")
    return _s3_client


def _to_float(val: Any, default: float = 0.0) -> float:
    if isinstance(val, Decimal):
        return float(val)
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _to_int(val: Any, default: int = 0) -> int:
    if isinstance(val, Decimal):
        return int(val)
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def build_dashboard_payload(
    items: list[dict[str, Any]],
    *,
    daily_used: int = 0,
    daily_limit: int = 50,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Transform raw FINOPS DynamoDB items into public-safe dashboard JSON."""
    dt = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    risk_counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
    daily_map: dict[str, dict[str, Any]] = {}

    total_input = 0
    total_cached = 0
    total_output = 0
    total_cost = 0.0
    total_latency = 0.0
    total_scrubbed = 0
    reviews: list[dict[str, Any]] = []

    for item in items:
        date_str = str(item.get("date_utc") or dt.strftime("%Y-%m-%d"))
        # Fail-closed privacy guard: redact unless explicitly marked public (is_private is False)
        is_private = item.get("is_private") is not False
        raw_repo = str(item.get("repo") or "unknown")
        pr_num = _to_int(item.get("pr_number"), 0)

        risk = str(item.get("risk_level") or "LOW").upper()
        if risk not in risk_counts:
            risk = "LOW"
        risk_counts[risk] += 1

        in_tok = _to_int(item.get("input_tokens"))
        cached_tok = _to_int(item.get("cached_input_tokens"))
        out_tok = _to_int(item.get("output_tokens"))
        cost = _to_float(item.get("cost_usd"))
        latency = _to_float(item.get("latency_s"))
        findings = _to_int(item.get("finding_count"))
        scrubbed = _to_int(item.get("redacted_secrets"))
        created_at = _to_int(item.get("created_at"))

        total_input += in_tok
        total_cached += cached_tok
        total_output += out_tok
        total_cost += cost
        total_latency += latency
        total_scrubbed += scrubbed

        day_bucket = daily_map.setdefault(
            date_str,
            {"date": date_str, "reviews": 0, "cost_usd": 0.0, "input_tokens": 0, "cached_tokens": 0},
        )
        day_bucket["reviews"] += 1
        day_bucket["cost_usd"] = round(day_bucket["cost_usd"] + cost, 6)
        day_bucket["input_tokens"] += in_tok
        day_bucket["cached_tokens"] += cached_tok

        reviews.append(
            {
                "date": date_str,
                "created_at": created_at,
                "repo": "private-repo" if is_private else raw_repo,
                "is_private": is_private,
                "pr_number": None if is_private else pr_num,
                "pr_url": "" if is_private else f"https://github.com/{raw_repo}/pull/{pr_num}",
                "model": str(item.get("model") or "deepseek-flash"),
                "risk_level": risk,
                "finding_count": findings,
                "redacted_secrets": scrubbed,
                "input_tokens": in_tok,
                "cached_input_tokens": cached_tok,
                "output_tokens": out_tok,
                "latency_s": round(latency, 2),
                "cost_usd": round(cost, 6),
            }
        )

    reviews.sort(key=lambda r: (r["date"], r["created_at"]), reverse=True)
    daily_series = [daily_map[k] for k in sorted(daily_map.keys())][-14:]
    total_reviews = len(reviews)
    cache_hit_rate = (total_cached / total_input) if total_input > 0 else 0.0
    avg_latency = (total_latency / total_reviews) if total_reviews > 0 else 0.0

    return {
        "generated_at": dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "daily_used": int(daily_used),
        "daily_limit": int(daily_limit),
        "summary": {
            "total_reviews": total_reviews,
            "total_cost_usd": round(total_cost, 6),
            "total_input_tokens": total_input,
            "total_cached_tokens": total_cached,
            "total_output_tokens": total_output,
            "cache_hit_rate": round(cache_hit_rate, 4),
            "avg_latency_s": round(avg_latency, 2),
            "total_secrets_scrubbed": total_scrubbed,
        },
        "risk_counts": risk_counts,
        "daily_series": daily_series,
        "reviews": reviews[:100],
    }


def query_recent_finops_items(table: Any, *, days: int = 30, now_utc: datetime | None = None) -> list[dict[str, Any]]:
    """Query the last `days` UTC partitions of FINOPS# records."""
    from boto3.dynamodb.conditions import Key

    dt = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    items: list[dict[str, Any]] = []
    for offset in range(max(1, int(days))):
        date_str = (dt - timedelta(days=offset)).strftime("%Y-%m-%d")
        kwargs: dict[str, Any] = {"KeyConditionExpression": Key("PK").eq(f"FINOPS#{date_str}")}
        while True:
            resp = table.query(**kwargs)
            items.extend(resp.get("Items") or [])
            last_key = resp.get("LastEvaluatedKey")
            if not last_key:
                break
            kwargs["ExclusiveStartKey"] = last_key
    return items


def publish_dashboard_json(
    *,
    table: Any,
    bucket_name: str,
    daily_used: int = 0,
    daily_limit: int = 50,
    s3_client: Any = None,
    object_key: str = "dashboard.json",
) -> bool:
    """Aggregate recent FinOps items and upload dashboard.json to S3 (best-effort)."""
    if not bucket_name:
        return False

    try:
        items = query_recent_finops_items(table, days=30)
        payload = build_dashboard_payload(items, daily_used=daily_used, daily_limit=daily_limit)
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        client = s3_client or _get_s3_client()
        client.put_object(
            Bucket=bucket_name,
            Key=object_key,
            Body=body,
            ContentType="application/json; charset=utf-8",
            CacheControl="max-age=60",
        )
        return True
    except Exception as exc:
        print(f"[ai-pr-review-worker] Dashboard publish skipped safely: {type(exc).__name__}")
        return False
