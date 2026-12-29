"""Worker Lambda: fetches PR diff via GitHub App token, runs LLM review, upserts comment."""

from __future__ import annotations

import os
from typing import Any

from backend.github_app import fetch_pr_diff, get_installation_token
from scripts.diff_utils import filter_and_truncate_diff
from scripts.review_pr import (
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


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    repo = str(event.get("repo") or "").strip()
    pr_number = int(event.get("pr_number") or 0)
    installation_id = int(event.get("installation_id") or 0)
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

    if not (app_id and private_key and api_key):
        print("[ai-pr-review-worker] Missing required credentials; skipping safely.")
        return {"status": "skipped", "reason": "missing_credentials"}

    secrets_to_redact = [api_key, private_key]
    token = ""
    try:
        token = get_installation_token(app_id, private_key, installation_id)
        secrets_to_redact.append(token)

        raw_diff = fetch_pr_diff(repo, pr_number, token)
        diff_result = filter_and_truncate_diff(raw_diff, max_chars=max_diff_chars)

        if not diff_result.included_files:
            return {"status": "skipped", "reason": "no_reviewable_files"}
        if all(_is_doc_only_path(p) for p in diff_result.included_files):
            print(f"[ai-pr-review-worker] Pure docs PR skipped: {repo}#{pr_number}")
            return {"status": "skipped", "reason": "docs_only"}

        review_data, metrics = call_llm(
            diff_result,
            base_url=base_url,
            api_key=api_key,
            model=model,
            language=language,
            max_tokens=max_output_tokens,
            timeout_s=timeout_s,
        )
        markdown = render_markdown(review_data, metrics, diff_result, language=language)
        sync_status = upsert_pr_comment(repo, pr_number, markdown, token)
        print(f"[ai-pr-review-worker] Done {repo}#{pr_number}: {sync_status}")
        return {"status": "ok", "repo": repo, "pr_number": pr_number, "comment": sync_status}
    except Exception as exc:
        safe_msg = sanitize_text(str(exc), secrets_to_redact)
        print(f"[ai-pr-review-worker] Failed safely for {repo}#{pr_number}: {type(exc).__name__}: {safe_msg}")
        return {"status": "error", "reason": type(exc).__name__}
