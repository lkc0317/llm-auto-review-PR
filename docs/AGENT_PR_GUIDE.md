# Agent Guide: Automated PR Code Review

> Concise contract for AI coding agents working in this repo or other repos that adopt this workflow. Read this before opening or updating a Pull Request.

## 1. Trigger Matrix (What happens when you push or open a PR?)

| Event / Action | Triggers Review? | Behavior |
|---|---|---|
| Open a PR (`opened`) | Yes | Runs workflow, posts a single PR comment with `<!-- ai-pr-review -->`. |
| Push new commit to open PR (`synchronize`) | Yes | Cancels stale run, re-reviews updated diff, **overwrites the same comment**. |
| Direct push to `master` / `main` | No | Does not trigger (PR workflow only). |
| PR from an external fork | No | Skipped completely at workflow level (`if:` guard) to protect `LLM_API_KEY`. |
| PR changing **only** `**/*.md`, `**/*.txt`, or `docs/**` | No | Skipped completely via `paths-ignore` (zero runner / token cost). |

## 2. Filtering & Cost Guardrails
- **Skipped automatically**: Lockfiles (`package-lock.json`, `pnpm-lock.yaml`, `poetry.lock`, etc.), build/vendor dirs (`dist/`, `build/`, `node_modules/`, `__pycache__/`, etc.), and binary/asset files.
- **Diff size cap**: Default `MAX_DIFF_CHARS=12000`. Oversized diffs are truncated safely and listed in the PR comment warning banner.
- **Prefix Caching**: Static `SYSTEM_PROMPT` stays unchanged at the front; do not inject timestamps, PR numbers, or dynamic metadata into it.

## 3. Review Scope & Comment Format
- **4 Dimensions**: `logic_bug`, `concurrency_tx`, `security`, `sensitive_logging`.
- **Single-comment upsert**: Identified by hidden marker `<!-- ai-pr-review -->` (never posts duplicate spam comments).
- **Observability footer**: Every comment ends with `Model`, `Input Tokens` (including `cache hit`), `Output Tokens`, `Latency (s)`, and `Est. Cost (USD)`.
- **Language**: `REVIEW_LANGUAGE=zh-TW` (default) or `en`.

## 4. CI Exit Behavior & Security Rules
- **Stage 1 (current)**: Comment-only (`exit 0`). API errors, missing `LLM_API_KEY`, or comment-post failures never block CI.
- **Stage 2 (optional)**: Passing `--fail-on-severity CRITICAL|HIGH|MEDIUM|LOW` exits `1` when findings meet or exceed the threshold.
- **Hard security constraints for agents**:
  - Never read, print, commit, or log `.env`, `LLM_API_KEY`, or `GITHUB_TOKEN`.
  - Never change `on: pull_request` to `pull_request_target` (secret exfiltration risk on forks).
  - Never push to remote or merge a PR without explicit user confirmation.

## 5. How Other Agents Should Respond to a PR Review
1. After opening/updating a PR, read the latest `<!-- ai-pr-review -->` comment (via GitHub UI or `gh pr view <num> --comments`).
2. Prioritize `CRITICAL` and `HIGH` findings first; verify against actual code before editing (AI reviews can occasionally flag false positives or miss context outside the diff).
3. If the PR comment shows a truncation warning (`Truncated due to diff cap`), consider splitting the PR into smaller changes.
4. Keep fixes minimal and scoped to the findings; push to the same branch to trigger an automatic comment refresh.

## 6. Quick Reference: Adopting in Another Repo
- Copy `.github/workflows/pr-review.yml`, `scripts/`, and `requirements.txt` into the target repo.
- Add `LLM_API_KEY` in GitHub Repo **Settings → Secrets and variables → Actions → Secrets**.
- Optionally configure `LLM_BASE_URL`, `LLM_MODEL` (default `deepseek-flash`), `REVIEW_LANGUAGE`, and `MAX_DIFF_CHARS` under **Variables**.
- Validate locally before pushing:
  ```bash
  python -m unittest discover -s tests -v
  python scripts/review_pr.py --dry-run --mock --diff-file tests/fixtures/sample_vuln.diff
  ```
