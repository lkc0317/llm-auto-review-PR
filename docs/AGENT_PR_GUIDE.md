# Agent Guide: Automated PR Code Review

> Concise contract for AI coding agents working in this repo or other repos that adopt this workflow. Read this before opening or updating a Pull Request.

## 1. Trigger Matrix (What happens when you push or open a PR?)

| Event / Action | Triggers Review? | Behavior |
|---|---|---|
| Open a non-draft PR (`opened`) | Yes | Runs review, posts a single comment marked `<!-- ai-pr-review -->`. |
| Push new commit to open non-draft PR (`synchronize`) | Yes | Cancels stale Actions run / deduplicates same SHA in Lambda, **updates the same comment in place**. |
| Open or push to a **Draft PR** | No (App) | Skipped at Receiver (`skipped_draft_pr`) to save tokens during WIP pushes. |
| Click **Ready for review** (`ready_for_review`) | Yes (App) | Triggers one review when the PR leaves draft state. |
| Direct push to `master` / `main` | No | Does not trigger (PR only). |
| PR from an external fork | No | Skipped completely to protect `LLM_API_KEY`. |
| PR changing **only** `**/*.md`, `**/*.txt`, or `docs/**` | No | Skipped without burning LLM tokens (`prompts/*.md` is still reviewed). |

## 2. Filtering, Security & Cost Guardrails
- **Pre-LLM Secret Scrubber**: Redacts XML tags/attrs, JSON/YAML/code credentials, PEM blocks, and cloud keys (`AKIA`/`ghp_`/`sk-`/`AIza`/`xox`) **before** any text leaves for an LLM provider.
- **Skipped automatically**: Lockfiles, build/vendor dirs, binaries, Office docs (`.pdf`/`.doc*`/`.xls*`/`.ppt*`), sensitive files (`.env*` except `.env.example`, `credentials.xml`, `secrets.*`, `*.pem`, `*.key`), and prose docs (`*.md`/`*.txt`/`docs/**`, excluded before budget counting so docs never starve code files).
- **Size-tiered chunking**: Default `MAX_DIFF_CHARS=48000`, `MAX_OUTPUT_TOKENS=6000`, up to `6` chunks (8,000 chars each, max 3 parallel workers).
- **Daily cap & idempotency (AWS App)**: DynamoDB deduplicates `repo#pr#head_sha` (7d TTL) and caps reviews at **`50 / UTC day`** (30d TTL); when exceeded, posts a fixed limit notice without calling the LLM.
- **Prefix Caching**: Static `prompts/default.md` stays invariant at the front; untrusted file context is wrapped in `<untrusted_code_context>`.
- **No silent retries**: OpenAI SDK `max_retries=0` and Lambda `MaximumRetryAttempts=0`.

## 3. Hard Security Constraints for Agents
- Never read, print, commit, or log `.env`, `*.pem`, `LLM_API_KEY`, or `GITHUB_TOKEN`.
- Never change `on: pull_request` to `pull_request_target` (secret exfiltration risk on forks).
- Never run `sam deploy` or push/merge without explicit user confirmation.
- Never leak private repo names into public `dashboard.json` (fail-closed `is_private is not False`).

## 4. How Other Agents Should Respond to a PR Review
1. Read the latest `<!-- ai-pr-review -->` comment (remember: updates edit the existing comment in place).
2. Prioritize `CRITICAL` and `HIGH` findings; verify each against the actual codebase.
3. For WIP multi-commit work, open a **Draft PR** (`gh pr create --draft`) and flip to Ready for review once finished.
4. Keep fixes minimal and run unit tests before pushing:
   ```bash
   python -m unittest discover -s tests -v
   ```
