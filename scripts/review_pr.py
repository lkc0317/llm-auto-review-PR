"""Automated PR Code Review CLI (Stage 1 MVP).

Vendor-agnostic OpenAI-compatible client with Prefix Caching layout,
diff size guardrails, single-comment upsert, and Observability summary.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import sys
import time
import urllib.error
import urllib.request

# Ensure repo root is on sys.path when invoked as `python scripts/review_pr.py`
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from concurrent.futures import ThreadPoolExecutor
from scripts.chunk_utils import (
    DEFAULT_CHUNK_CHARS,
    DEFAULT_MAX_CHUNKS,
    merge_chunk_reviews,
    split_diff_into_chunks,
)
from scripts.diff_utils import DiffResult, filter_and_truncate_diff, get_git_diff
from scripts.pricing import estimate_cost_usd
from scripts.prompt import SYSTEM_PROMPT, build_user_prompt
from scripts.secret_scrubber import scrub_secrets

COMMENT_MARKER = "<!-- ai-pr-review -->"
DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"
DEFAULT_MAX_DIFF_CHARS = 48000
DEFAULT_MAX_OUTPUT_TOKENS = 6000
DEFAULT_TIMEOUT_SECONDS = 45

SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
SEVERITY_BADGE = {
    "CRITICAL": "🔴 CRITICAL",
    "HIGH": "🟠 HIGH",
    "MEDIUM": "🟡 MEDIUM",
    "LOW": "🔵 LOW",
}
CATEGORY_LABEL = {
    "logic_bug": "Logic Bug",
    "concurrency_tx": "Concurrency / Transaction",
    "security": "Security",
    "sensitive_logging": "Sensitive Logging",
}


@dataclass
class ReviewMetrics:
    model: str
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    latency_s: float
    cost_usd: float | None
    pricing_note: str
    redacted_secrets: int = 0
    redacted_rules: tuple[str, ...] = ()
    chunks: int = 1


def load_dotenv(env_path: Path | None = None) -> None:
    """Load key=value pairs from a local .env file without overriding existing env vars."""
    path = env_path or (_REPO_ROOT / ".env")
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key or key in os.environ:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        os.environ[key] = value


def sanitize_text(text: str, secrets: list[str]) -> str:
    """Redact any secret values from error logs or output."""
    redacted = text
    for secret in secrets:
        if secret and len(secret) >= 4:
            redacted = redacted.replace(secret, "***REDACTED***")
    return redacted


def parse_json_response(raw_text: str) -> dict:
    """Parse JSON object from LLM response, stripping optional markdown code fences."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, flags=re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1)

    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError("LLM response JSON must be an object.")
    return data


def _extract_cached_tokens(usage: object) -> int:
    """Extract cached prompt tokens across OpenAI & DeepSeek response formats."""
    if usage is None:
        return 0
    # DeepSeek native field
    direct = getattr(usage, "prompt_cache_hit_tokens", None)
    if isinstance(direct, int):
        return direct
    # OpenAI standard field
    details = getattr(usage, "prompt_tokens_details", None)
    if details is not None:
        cached = getattr(details, "cached_tokens", None)
        if isinstance(cached, int):
            return cached
    return 0


def _call_single_chunk(
    client: object,
    chunk_text: str,
    *,
    model: str,
    language: str,
    max_tokens: int,
    skipped_files: list[str] | None,
    truncated_files: list[str] | None,
    extra_context: str = "",
) -> tuple[dict, int, int, int]:
    """Send one scrubbed diff chunk to the LLM and return (parsed, in, cached, out)."""
    user_prompt = build_user_prompt(
        chunk_text,
        language=language,
        skipped_files=skipped_files,
        truncated_files=truncated_files,
        extra_context=extra_context,
    )
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]

    try:
        response = client.chat.completions.create(  # type: ignore[attr-defined]
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=0.1,
            response_format={"type": "json_object"},
        )
    except Exception as exc:
        if "response_format" in str(exc).lower():
            response = client.chat.completions.create(  # type: ignore[attr-defined]
                model=model,
                messages=messages,
                max_tokens=max_tokens,
                temperature=0.1,
            )
        else:
            raise

    choice = response.choices[0]
    content = (choice.message.content or "").strip()
    finish_reason = getattr(choice, "finish_reason", None)
    try:
        parsed = parse_json_response(content)
    except json.JSONDecodeError as exc:
        if finish_reason == "length":
            raise RuntimeError(
                f"LLM output truncated at max_tokens={max_tokens} (finish_reason=length). "
                "Increase MAX_OUTPUT_TOKENS or reduce chunk size."
            ) from exc
        raise

    usage = getattr(response, "usage", None)
    input_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
    output_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
    cached_tokens = _extract_cached_tokens(usage)
    return parsed, input_tokens, cached_tokens, output_tokens


def call_llm(
    diff_result: DiffResult,
    *,
    base_url: str,
    api_key: str,
    model: str,
    language: str,
    max_tokens: int,
    timeout_s: int,
    chunk_chars: int = DEFAULT_CHUNK_CHARS,
    max_chunks: int = DEFAULT_MAX_CHUNKS,
    extra_context: str = "",
) -> tuple[dict, ReviewMetrics]:
    """Call an OpenAI-compatible endpoint with automatic size-tiered chunking."""
    from openai import OpenAI

    client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout_s, max_retries=0)
    scrub_result = scrub_secrets(diff_result.content)
    scrubbed_context = scrub_secrets(extra_context).scrubbed_text if extra_context else ""
    chunks, _ = split_diff_into_chunks(
        scrub_result.scrubbed_text,
        chunk_chars=chunk_chars,
        max_chunks=max_chunks,
    )
    if not chunks:
        chunks = [scrub_result.scrubbed_text]

    start = time.perf_counter()
    chunk_results: list[tuple[dict, int, int, int]] = []
    if len(chunks) == 1:
        chunk_results.append(
            _call_single_chunk(
                client,
                chunks[0],
                model=model,
                language=language,
                max_tokens=max_tokens,
                skipped_files=diff_result.skipped_files,
                truncated_files=diff_result.truncated_files,
                extra_context=scrubbed_context,
            )
        )
    else:
        max_workers = min(3, len(chunks))
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [
                pool.submit(
                    _call_single_chunk,
                    client,
                    chunk,
                    model=model,
                    language=language,
                    max_tokens=max_tokens,
                    skipped_files=diff_result.skipped_files if idx == 0 else None,
                    truncated_files=diff_result.truncated_files if idx == 0 else None,
                    extra_context=scrubbed_context if idx == 0 else "",
                )
                for idx, chunk in enumerate(chunks)
            ]
            last_exc: Exception | None = None
            for fut in futures:
                try:
                    chunk_results.append(fut.result())
                except Exception as exc:
                    last_exc = exc
            if not chunk_results and last_exc is not None:
                raise last_exc

    latency_s = time.perf_counter() - start
    merged = merge_chunk_reviews([r[0] for r in chunk_results], max_findings=8)
    input_tokens = sum(r[1] for r in chunk_results)
    cached_tokens = sum(r[2] for r in chunk_results)
    output_tokens = sum(r[3] for r in chunk_results)

    cost_usd, pricing_note = estimate_cost_usd(
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_input_tokens=cached_tokens,
    )

    metrics = ReviewMetrics(
        model=model,
        input_tokens=input_tokens,
        cached_input_tokens=cached_tokens,
        output_tokens=output_tokens,
        latency_s=latency_s,
        cost_usd=cost_usd,
        pricing_note=pricing_note,
        redacted_secrets=scrub_result.total_redactions,
        redacted_rules=tuple(scrub_result.rule_names),
        chunks=len(chunk_results),
    )
    return merged, metrics


def run_mock_review(diff_result: DiffResult, model: str, language: str) -> tuple[dict, ReviewMetrics]:
    """Return a deterministic mock review for offline dry-run verification."""
    is_zh = language.lower().startswith("zh")
    findings = [
        {
            "severity": "CRITICAL",
            "category": "security",
            "file": diff_result.included_files[0] if diff_result.included_files else "app/payment.py",
            "line": "14",
            "title": "SQL 注入風險（字串拼接查詢）" if is_zh else "SQL Injection via string interpolation",
            "description": (
                "直接將外部輸入拼接進 SQL 字串，攻擊者可構造惡意輸入讀取或竄改資料庫。"
                if is_zh
                else "User-controlled input is interpolated directly into SQL, allowing arbitrary query injection."
            ),
            "suggestion": (
                "改用參數化查詢（Parameterized Query），例如 cursor.execute('SELECT ... WHERE id = %s', (user_id,))。"
                if is_zh
                else "Use parameterized queries, e.g., cursor.execute('SELECT ... WHERE id = %s', (user_id,))."
            ),
        },
        {
            "severity": "HIGH",
            "category": "concurrency_tx",
            "file": diff_result.included_files[0] if diff_result.included_files else "app/payment.py",
            "line": "22-28",
            "title": "扣款流程缺少交易鎖定（Race Condition）" if is_zh else "Non-atomic balance deduction (Race Condition)",
            "description": (
                "先讀取餘額再執行更新，高併發請求可能導致雙重扣款或超扣。"
                if is_zh
                else "Check-then-act balance update without SELECT FOR UPDATE or atomic SQL update can cause double-spend."
            ),
            "suggestion": (
                "將檢查與扣款包在單一 DB Transaction 並使用條件更新 UPDATE accounts SET balance = balance - %s WHERE id = %s AND balance >= %s。"
                if is_zh
                else "Wrap in a DB transaction using SELECT FOR UPDATE or an atomic conditional UPDATE."
            ),
        },
    ]

    payload = {
        "summary": (
            "[Mock Mode] 偵測到高風險資安與併發交易問題，建議修正後再合併。"
            if is_zh
            else "[Mock Mode] Detected critical security and concurrency issues; please fix before merging."
        ),
        "risk_level": "CRITICAL",
        "findings": findings,
    }
    input_tokens = max(400, len(diff_result.content) // 4 + 350)
    scrub_result = scrub_secrets(diff_result.content)
    cached_tokens = 300
    output_tokens = 280
    cost_usd, pricing_note = estimate_cost_usd(
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_input_tokens=cached_tokens,
    )
    metrics = ReviewMetrics(
        model=f"{model} (mock)",
        input_tokens=input_tokens,
        cached_input_tokens=cached_tokens,
        output_tokens=output_tokens,
        latency_s=0.12,
        cost_usd=cost_usd,
        pricing_note=pricing_note,
        redacted_secrets=scrub_result.total_redactions,
        redacted_rules=tuple(scrub_result.rule_names),
    )
    return payload, metrics


def render_markdown(
    review: dict,
    metrics: ReviewMetrics,
    diff_result: DiffResult,
    language: str = "zh-TW",
) -> str:
    """Render structured review JSON + Observability summary into PR Markdown."""
    is_zh = language.lower().startswith("zh")
    risk_level = str(review.get("risk_level", "LOW")).upper()
    risk_badge = SEVERITY_BADGE.get(risk_level, risk_level)
    summary = str(review.get("summary", "")).strip()
    findings = review.get("findings") or []

    sorted_findings = sorted(
        findings,
        key=lambda f: SEVERITY_ORDER.get(str(f.get("severity", "LOW")).upper(), 99),
    )

    lines: list[str] = [
        COMMENT_MARKER,
        "## 🤖 AI Automated PR Code Review",
        "",
        f"**{'整體風險等級' if is_zh else 'Overall Risk'}**: {risk_badge}",
    ]
    if summary:
        lines.append(f"**{'摘要' if is_zh else 'Summary'}**: {summary}")

    if metrics.redacted_secrets > 0:
        lines.append("")
        rules_str = ", ".join(f"`{r}`" for r in metrics.redacted_rules) or "`secret`"
        if is_zh:
            lines.append(
                f"> 🛡️ **安全護欄已攔截並遮罩 {metrics.redacted_secrets} 處疑似憑證（未送往 LLM）**: {rules_str}"
            )
        else:
            lines.append(
                f"> 🛡️ **Secret scrubber redacted {metrics.redacted_secrets} suspected credential(s) before LLM call**: {rules_str}"
            )

    if diff_result.skipped_files or diff_result.truncated_files:
        lines.append("")
        notes = []
        if diff_result.skipped_files:
            label = "已略過非程式碼/Lock 檔案" if is_zh else "Skipped non-code/lock files"
            notes.append(f"{label} ({len(diff_result.skipped_files)}): `{', '.join(diff_result.skipped_files[:8])}`")
        if diff_result.truncated_files:
            label = "因 Diff 長度上限截斷/未完整審查" if is_zh else "Truncated due to diff cap"
            notes.append(
                f"{label} ({len(diff_result.truncated_files)}): `{', '.join(diff_result.truncated_files[:8])}`"
            )
        lines.append("> ⚠️ " + " | ".join(notes))

    lines.append("")
    if not sorted_findings:
        lines.append(
            "✅ 本次改動未發現明顯的邏輯 Bug、併發交易風險、資安漏洞或敏感日誌問題。"
            if is_zh
            else "✅ No significant logic bugs, concurrency/transaction risks, security issues, or sensitive logging found."
        )
    else:
        lines.append(f"### {'審查發現' if is_zh else 'Findings'} ({len(sorted_findings)})")
        lines.append("")
        for idx, item in enumerate(sorted_findings, start=1):
            sev = str(item.get("severity", "LOW")).upper()
            badge = SEVERITY_BADGE.get(sev, sev)
            cat_key = str(item.get("category", "logic_bug"))
            cat = CATEGORY_LABEL.get(cat_key, cat_key)
            file_path = str(item.get("file", "unknown"))
            line_no = str(item.get("line", "-"))
            title = str(item.get("title", "Issue"))
            desc = str(item.get("description", ""))
            suggestion = str(item.get("suggestion", ""))

            lines.append(f"#### {idx}. [{badge}] {title}")
            lines.append(f"- **{'位置' if is_zh else 'Location'}**: `{file_path}` (L{line_no}) | **{'分類' if is_zh else 'Category'}**: `{cat}`")
            if desc:
                lines.append(f"- **{'風險說明' if is_zh else 'Risk'}**: {desc}")
            if suggestion:
                lines.append(f"- **{'建議修正' if is_zh else 'Suggestion'}**: {suggestion}")
            lines.append("")

    # Observability footer
    input_str = (
        f"{metrics.input_tokens:,} (cache hit: {metrics.cached_input_tokens:,})"
        if metrics.cached_input_tokens > 0
        else f"{metrics.input_tokens:,}"
    )
    cost_str = (
        f"${metrics.cost_usd:.6f} ({metrics.pricing_note})"
        if metrics.cost_usd is not None
        else f"N/A ({metrics.pricing_note})"
    )
    obs_prefix = "📊 **Observability**"
    chunks_part = f" | `Chunks`: {metrics.chunks}" if metrics.chunks > 1 else ""
    lines.append("")
    lines.append("---")
    lines.append(
        f"{obs_prefix}: `Model`: `{metrics.model}` | "
        f"`Input Tokens`: {input_str} | "
        f"`Output Tokens`: {metrics.output_tokens:,} | "
        f"`{'耗時' if is_zh else 'Latency'}`: {metrics.latency_s:.2f}s | "
        f"`{'預估成本' if is_zh else 'Est. Cost'}`: {cost_str}{chunks_part}"
    )
    return "\n".join(lines)


def upsert_pr_comment(repo: str, pr_number: int, body: str, github_token: str) -> str:
    """Update existing bot comment containing COMMENT_MARKER, or create a new one."""
    api_base = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
    headers = {
        "Authorization": f"Bearer {github_token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "ai-pr-review-bot",
    }

    list_url = f"{api_base}/repos/{repo}/issues/{pr_number}/comments?per_page=100"
    req = urllib.request.Request(list_url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=20) as resp:
        comments = json.loads(resp.read().decode("utf-8"))

    existing_id = None
    for comment in comments:
        if COMMENT_MARKER in (comment.get("body") or ""):
            existing_id = comment.get("id")
            break

    payload = json.dumps({"body": body}).encode("utf-8")
    if existing_id is not None:
        patch_url = f"{api_base}/repos/{repo}/issues/comments/{existing_id}"
        patch_req = urllib.request.Request(
            patch_url,
            data=payload,
            headers={**headers, "Content-Type": "application/json"},
            method="PATCH",
        )
        with urllib.request.urlopen(patch_req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return f"updated:{data.get('html_url', existing_id)}"

    post_url = f"{api_base}/repos/{repo}/issues/{pr_number}/comments"
    post_req = urllib.request.Request(
        post_url,
        data=payload,
        headers={**headers, "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(post_req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return f"created:{data.get('html_url', 'ok')}"


def should_fail_ci(findings: list[dict], threshold: str | None) -> bool:
    """Optional Stage 2 gate: return True if any finding meets/exceeds threshold."""
    if not threshold:
        return False
    limit = SEVERITY_ORDER.get(threshold.upper())
    if limit is None:
        return False
    return any(
        SEVERITY_ORDER.get(str(item.get("severity", "LOW")).upper(), 99) <= limit
        for item in findings
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AI Automated PR Code Review CLI")
    parser.add_argument("--dry-run", action="store_true", help="Print Markdown locally instead of posting to GitHub.")
    parser.add_argument("--mock", action="store_true", help="Use deterministic mock review (no LLM API call).")
    parser.add_argument("--diff-file", type=str, default=None, help="Read unified diff from a local file.")
    parser.add_argument("--base-ref", type=str, default=os.environ.get("PR_BASE_SHA"), help="Git base commit/ref.")
    parser.add_argument("--head-ref", type=str, default=os.environ.get("PR_HEAD_SHA", "HEAD"), help="Git head commit/ref.")
    parser.add_argument(
        "--language",
        type=str,
        default=os.environ.get("REVIEW_LANGUAGE", "zh-TW"),
        help="Review output language (zh-TW or en).",
    )
    parser.add_argument(
        "--max-diff-chars",
        type=int,
        default=int(os.environ.get("MAX_DIFF_CHARS", DEFAULT_MAX_DIFF_CHARS)),
        help="Maximum diff characters sent to LLM.",
    )
    parser.add_argument(
        "--fail-on-severity",
        type=str,
        default=None,
        choices=["CRITICAL", "HIGH", "MEDIUM", "LOW"],
        help="Optional Stage 2 gate: exit 1 if findings meet or exceed severity.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    args = parse_args(argv)

    base_url = os.environ.get("LLM_BASE_URL") or DEFAULT_BASE_URL
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    model = os.environ.get("LLM_MODEL") or DEFAULT_MODEL
    max_output_tokens = int(os.environ.get("MAX_OUTPUT_TOKENS", DEFAULT_MAX_OUTPUT_TOKENS))
    timeout_s = int(os.environ.get("LLM_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS))
    github_token = os.environ.get("GITHUB_TOKEN", "").strip()
    secrets_to_redact = [api_key, github_token]

    if not args.mock and not api_key:
        print("[ai-pr-review] LLM_API_KEY is not set (e.g., fork PR or unconfigured secret). Skipping safely.")
        return 0

    if args.diff_file:
        raw_diff = Path(args.diff_file).read_text(encoding="utf-8")
    else:
        raw_diff = get_git_diff(base_ref=args.base_ref, head_ref=args.head_ref)

    diff_result = filter_and_truncate_diff(raw_diff, max_chars=args.max_diff_chars)
    if not diff_result.content:
        print("[ai-pr-review] No reviewable code changes found after filtering. Skipping.")
        return 0

    try:
        if args.mock:
            review_data, metrics = run_mock_review(diff_result, model=model, language=args.language)
        else:
            review_data, metrics = call_llm(
                diff_result,
                base_url=base_url,
                api_key=api_key,
                model=model,
                language=args.language,
                max_tokens=max_output_tokens,
                timeout_s=timeout_s,
            )
    except Exception as exc:
        safe_msg = sanitize_text(str(exc), secrets_to_redact)
        print(f"[ai-pr-review] Review failed safely without blocking CI: {type(exc).__name__}: {safe_msg}", file=sys.stderr)
        return 0

    markdown = render_markdown(review_data, metrics, diff_result, language=args.language)

    if args.dry_run:
        print(markdown)
    else:
        repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
        pr_num_str = os.environ.get("PR_NUMBER", "").strip()
        if not (repo and pr_num_str and github_token):
            print("[ai-pr-review] Missing GITHUB_REPOSITORY, PR_NUMBER, or GITHUB_TOKEN; printing output instead.")
            print(markdown)
        else:
            try:
                status = upsert_pr_comment(repo, int(pr_num_str), markdown, github_token)
                print(f"[ai-pr-review] PR comment synced ({status}).")
            except urllib.error.URLError as exc:
                safe_msg = sanitize_text(str(exc), secrets_to_redact)
                print(f"[ai-pr-review] Failed to post PR comment safely: {safe_msg}", file=sys.stderr)
                return 0

    if should_fail_ci(review_data.get("findings") or [], args.fail_on_severity):
        print(f"[ai-pr-review] Blocking CI: findings met/exceeded {args.fail_on_severity}.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
