"""Worker Lambda: fetches PR diff via GitHub App token, runs LLM review, upserts comment."""

from __future__ import annotations

import os
from typing import Any

from backend.dashboard import publish_dashboard_json
from backend.db import (
    DEFAULT_DAILY_REVIEW_LIMIT,
    _get_table,
    check_and_increment_daily_limit,
    claim_review_dedup,
    record_finops,
)
from backend.github_app import fetch_file_content, fetch_pr_diff, get_installation_token
from scripts.context_extractor import build_context_block
from scripts.diff_utils import filter_and_truncate_diff
from scripts.review_pr import (
    COMMENT_MARKER,
    DEFAULT_BASE_URL,
    DEFAULT_MAX_DIFF_CHARS,
    DEFAULT_MAX_OUTPUT_TOKENS,
    DEFAULT_MODEL,
    DEFAULT_TIMEOUT_SECONDS,
    call_llm,
    render_markdown,
    sanitize_text,
    upsert_pr_comment,
)


def _is_doc_only_path(path: str) -> bool:
    lower = path.replace("\\", "/").lower()
    return lower.endswith(".md") or lower.endswith(".txt") or lower.startswith("docs/") or "/docs/" in lower


def _render_daily_limit_message(limit: int, language: str = "zh-TW") -> str:
    if language.lower().startswith("zh"):
        return (
            f"{COMMENT_MARKER}\n"
            "## 🤖 AI Automated PR Code Review\n\n"
            f"> ⏸️ **本日 AI 自動審查已達上限（{limit} 次 / 日）**，本次 PR 未呼叫 LLM API。\n\n"
            "計數器將於 **UTC 00:00** 自動重置，請於明日再推新 commit 或手動審查。"
        )
    return (
        f"{COMMENT_MARKER}\n"
        "## 🤖 AI Automated PR Code Review\n\n"
        f"> ⏸️ **Daily AI review limit reached ({limit}/day)**. No LLM API call was made for this PR.\n\n"
        "The counter resets automatically at **UTC 00:00**. Push a new commit tomorrow or review manually."
    )


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    repo = str(event.get("repo") or "").strip()
    pr_number = int(event.get("pr_number") or 0)
    installation_id = int(event.get("installation_id") or 0)
    head_sha = str(event.get("head_sha") or "").strip()
    is_private = bool(event.get("is_private", False))
    if not (repo and pr_number and installation_id):
        return {"status": "skipped", "reason": "invalid_job_payload"}

    app_id = os.environ.get("GITHUB_APP_ID", "").strip()
    private_key = os.environ.get("GITHUB_APP_PRIVATE_KEY", "").strip()
    base_url = os.environ.get("LLM_BASE_URL", DEFAULT_BASE_URL).strip() or DEFAULT_BASE_URL
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    model = os.environ.get("LLM_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    language = os.environ.get("REVIEW_LANGUAGE", "zh-TW").strip() or "zh-TW"
    max_diff_chars = int(os.environ.get("MAX_DIFF_CHARS", DEFAULT_MAX_DIFF_CHARS))
    max_output_tokens = int(os.environ.get("MAX_OUTPUT_TOKENS", DEFAULT_MAX_OUTPUT_TOKENS))
    timeout_s = int(os.environ.get("LLM_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS))
    daily_limit = int(os.environ.get("DAILY_REVIEW_LIMIT", DEFAULT_DAILY_REVIEW_LIMIT))

    if not (app_id and private_key and api_key):
        print("[ai-pr-review-worker] Missing required credentials; skipping safely.")
        return {"status": "skipped", "reason": "missing_credentials"}

    secrets_to_redact = [api_key, private_key]
    token = ""
    try:
        # Idempotency guard: skip duplicate webhook deliveries for the same commit SHA
        if not claim_review_dedup(repo, pr_number, head_sha):
            print(f"[ai-pr-review-worker] Duplicate delivery skipped: {repo}#{pr_number}@{head_sha[:8]}")
            return {"status": "skipped", "reason": "duplicate_head_sha"}

        token = get_installation_token(app_id, private_key, installation_id)
        secrets_to_redact.append(token)

        raw_diff = fetch_pr_diff(repo, pr_number, token)
        diff_result = filter_and_truncate_diff(raw_diff, max_chars=max_diff_chars)

        if not diff_result.included_files:
            return {"status": "skipped", "reason": "no_reviewable_files"}
        if all(_is_doc_only_path(p) for p in diff_result.included_files):
            print(f"[ai-pr-review-worker] Pure docs PR skipped: {repo}#{pr_number}")
            return {"status": "skipped", "reason": "docs_only"}

        # Daily cost cap: check only after confirming the PR is reviewable code
        allowed, current_count = check_and_increment_daily_limit(limit=daily_limit)
        if not allowed:
            limit_md = _render_daily_limit_message(daily_limit, language=language)
            sync_status = upsert_pr_comment(repo, pr_number, limit_md, token)
            print(f"[ai-pr-review-worker] Daily limit ({daily_limit}) reached for {repo}#{pr_number}: {sync_status}")
            return {"status": "skipped", "reason": "daily_limit_exceeded", "comment": sync_status}

        # Best-effort enclosing function + 1-level caller context (up to 3 files, <= 4000 chars)
        file_sources: dict[str, str] = {}
        if head_sha:
            for file_path in diff_result.included_files[:3]:
                content = fetch_file_content(repo, file_path, head_sha, token)
                if content:
                    file_sources[file_path] = content
        extra_context = build_context_block(file_sources, diff_result.content, max_chars=4000)

        review_data, metrics = call_llm(
            diff_result,
            base_url=base_url,
            api_key=api_key,
            model=model,
            language=language,
            max_tokens=max_output_tokens,
            timeout_s=timeout_s,
            extra_context=extra_context,
        )
        markdown = render_markdown(review_data, metrics, diff_result, language=language)
        sync_status = upsert_pr_comment(repo, pr_number, markdown, token)

        try:
            record_finops(
                repo=repo,
                pr_number=pr_number,
                head_sha=head_sha,
                model=metrics.model,
                input_tokens=metrics.input_tokens,
                cached_input_tokens=metrics.cached_input_tokens,
                output_tokens=metrics.output_tokens,
                latency_s=metrics.latency_s,
                cost_usd=metrics.cost_usd,
                risk_level=str(review_data.get("risk_level", "LOW")),
                finding_count=len(review_data.get("findings") or []),
                redacted_secrets=metrics.redacted_secrets,
                is_private=is_private,
            )
            bucket_name = os.environ.get("DASHBOARD_BUCKET", "").strip()
            table_name = os.environ.get("REVIEW_TABLE_NAME", "").strip()
            if bucket_name and table_name:
                publish_dashboard_json(
                    table=_get_table(table_name),
                    bucket_name=bucket_name,
                    daily_used=current_count,
                    daily_limit=daily_limit,
                )
        except Exception as db_exc:
            print(f"[ai-pr-review-worker] FinOps/dashboard update failed safely: {type(db_exc).__name__}")

        print(f"[ai-pr-review-worker] Done {repo}#{pr_number} (daily {current_count}/{daily_limit}): {sync_status}")
        return {"status": "ok", "repo": repo, "pr_number": pr_number, "comment": sync_status}
    except Exception as exc:
        safe_msg = sanitize_text(str(exc), secrets_to_redact)
        print(f"[ai-pr-review-worker] Failed safely for {repo}#{pr_number}: {type(exc).__name__}: {safe_msg}")
        return {"status": "error", "reason": type(exc).__name__}
