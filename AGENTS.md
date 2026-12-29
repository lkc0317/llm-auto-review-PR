# Project Playbook (AGENTS.md)

> Keep this file under 60 lines: map, stage gates, architecture rules, and hard constraints only.

## 1. Directory Map
- `.github/workflows/`     : `ci.yml` (unit tests) & `pr-review.yml` (Actions template, skips forks/docs)
- `prompts/default.md`     : Invariant System Prompt for Prefix Caching
- `scripts/`               : Core engine (`diff_utils`, `secret_scrubber`, `chunk_utils`, `context_extractor`, `prompt`, `pricing`, `review_pr`, `run_eval`, `deploy_*.ps1`)
- `backend/`               : AWS SAM dual-Lambda + DynamoDB + S3/CloudFront OAC (`receiver`, `worker`, `db`, `dashboard`, `github_app`, `template.yaml`)
- `frontend/index.html`    : React 19 + `htm` FinOps dashboard (zero `useEffect`, SVG charts, `zh-TW`/`EN`)
- `tests/`                 : 54 deterministic unit tests (zero external deps) + `eval_cases/cases.json`
- `docs/`                  : `AGENT_PR_GUIDE.md` & `EVAL_REPORT.md`

## 2. Stage Gates
1. **Discovery** -> Goal, non-goals, security boundary, and acceptance criteria locked.
2. **Design** -> Decoupled core (`scripts/`) vs triggers (Actions / AWS Lambda GitHub App).
3. **Implementation** -> Minimal, single-responsibility modules (stdlib-first).
4. **Verification** -> `unittest` (54/54) + `sam validate` + live PR smoke tests before release.
5. **Release** -> Explicit user confirmation before `git push`, merging, or `sam deploy`.

## 3. Hard Rules
1. **Never leak secrets**: Never log `LLM_API_KEY`, `GITHUB_TOKEN`, or private keys.
2. **Never read `.env`**: Agents must never read, print, grep, or inspect `.env` or `*.pem`.
3. **Safe defaults**: Actions mode is comment-only (`exit 0`); forks/drafts/docs skip cleanly.
4. **Prefix Caching first**: Keep `prompts/default.md` static; never inject timestamps/PR IDs into it.
5. **Cost & security guardrails**: Scrub secrets pre-LLM, cap diff/chunks/tokens, fail-closed private repo redaction, `max_retries=0`, `MaximumRetryAttempts=0`, 14-day CloudWatch Logs, zero VPC/NAT.
6. **No spam**: Upsert existing `<!-- ai-pr-review -->` PR comment instead of posting duplicates.
7. **Real evidence**: Always run unit tests and report exact output; never fabricate metrics.
