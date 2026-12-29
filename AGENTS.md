# Project Playbook (AGENTS.md)

> Keep this file under 60 lines: map, stage gates, architecture rules, and hard constraints only.

## 1. Directory Map
- `.github/workflows/pr-review.yml` : PR `opened`/`synchronize` trigger (minimal permissions, skips forks)
- `scripts/diff_utils.py`           : Git diff filtering (no lockfiles/artifacts) & length truncation
- `scripts/prompt.py`               : Static prefix System Prompt (Prefix Caching) & JSON schema
- `scripts/pricing.py`              : Token & cache-hit cost estimation (DeepSeek Peak/Off-Peak + fallback)
- `scripts/review_pr.py`            : CLI orchestrator, OpenAI-compatible SDK call, GitHub PR comment sync
- `tests/fixtures/sample_vuln.diff` : Deliberate security/concurrency bug diff for local `--dry-run`
- `tests/test_review_pr.py`         : Deterministic unit tests (filtering, truncation, rendering, pricing)

## 2. Stage Gates
1. **Discovery** -> Goal, non-goals, security boundary, and acceptance criteria locked.
2. **Design** -> Decoupled core (`scripts/`) vs trigger (Actions YAML) for future Serverless/App evolution.
3. **Implementation** -> Minimal, single-responsibility Python 3 modules (`openai` + stdlib only).
4. **Verification** -> `unittest` + `--dry-run` output verified locally before pushing a live test PR.
5. **Release** -> Explicit user confirmation before `git push`, creating PRs, or enabling CI blocking.

## 3. Hard Rules
1. **Never leak secrets**: Never log `LLM_API_KEY`, `GITHUB_TOKEN`, or raw auth headers.
2. **Never read `.env`**: Agents must never read, print, grep, or inspect `.env` or any local secret file.
3. **Safe CI defaults**: Stage 1 is comment-only (`exit 0`). Missing `LLM_API_KEY` or Fork PR skips gracefully.
4. **Prefix Caching first**: Keep System Prompt static at the front; never inject timestamps/PR IDs into it.
5. **Cost guardrails**: Always filter noise files, cap diff length (`MAX_DIFF_CHARS`), and cap `max_tokens`.
6. **No spam**: Update existing `<!-- ai-pr-review -->` PR comment instead of posting duplicates.
7. **Real evidence**: Always run unit tests and dry-run commands; never guess verification results.
