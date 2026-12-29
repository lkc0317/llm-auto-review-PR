# AI Automated PR Code Review

[![CI](https://github.com/lkc0317/llm-auto-review-PR/actions/workflows/ci.yml/badge.svg)](https://github.com/lkc0317/llm-auto-review-PR/actions/workflows/ci.yml)

**[繁體中文](#繁體中文)** | **[English](#english)**

---

# 繁體中文

> 輕量、廠商無關（Vendor-agnostic）、可近乎零月費運行的 **AI 自動 PR 程式碼審查與 FinOps 觀測平台**。  
> 同一套解耦 Python 核心同時支援 **GitHub Actions（單 Repo）** 與 **GitHub App + AWS Lambda + DynamoDB + S3/CloudFront（全帳號 Public + Private Repos）**。

- 🌐 **線上 FinOps 觀測台（Live Dashboard）**：[https://d24o3o3kb69gwr.cloudfront.net/](https://d24o3o3kb69gwr.cloudfront.net/)
- 🤖 **給其他 AI Agent / 跨專案參考**：[docs/AGENT_PR_GUIDE.md](docs/AGENT_PR_GUIDE.md)
- 📊 **Eval 基準報告（Diff-Only vs Context-Aware）**：[docs/EVAL_REPORT.md](docs/EVAL_REPORT.md)
- 🧭 **專案追蹤文件**：[GOAL.md](GOAL.md) · [DONE.md](DONE.md) · [TODO.md](TODO.md)

## 系統架構（Serverless GitHub App + FinOps Dashboard）

```mermaid
flowchart LR
    GH["GitHub (All Repos:\nPublic + Private)"] -->|"PR opened / synchronize /\nready_for_review (HMAC)"| URL["Lambda Function URL\n($0, 免 API Gateway)"]
    URL --> RX["Receiver Lambda\n(arm64, python3.13, 256MB)\n驗簽 / 擋 Fork & Draft / 秒回 202"]
    RX -->|"Async Invoke\n(MaximumRetryAttempts: 0)"| WK["Worker Lambda\n(arm64, python3.13, 512MB, 120s)\n分段 + 上下文 + 脱敏"]
    DDB["DynamoDB 單表\n(PAY_PER_REQUEST + TTL)\n去重 / 每日50次 / FinOps"] <--> WK
    SCRUB["Pre-LLM Secret Scrubber\n(XML/JSON/YAML/雲端金鑰遮罩)"] -.-> WK
    PR["prompts/default.md\n(靜態前綴 Prefix Caching)"] -.-> WK
    WK -->|"JWT 換短期 Token\n抓 Diff / Upsert 留言"| GH
    WK -->|"OpenAI 相容 SDK\n(max_retries=0)"| LLM["DeepSeek API\n(deepseek-flash)"]
    WK -->|"彙整 dashboard.json\n(Private fail-closed 脫敏)"| S3["Private S3 + CloudFront OAC\n(React 19 零 useEffect Dashboard)"]
```

## 線上實測結果（Live PR Dogfooding）

所有數據皆來自本 Repo 真實部署在 AWS `ap-east-1` 的 GitHub App（`my-ai-pr-review-bot-2026`）：

| PR | 測試類型 | 風險等級 | 審查結果 | 耗時 | Input / Cache Hit | Output | 預估成本 (USD) |
|---|---|---|---|---:|---:|---:|---:|
| [PR #1](https://github.com/lkc0317/llm-auto-review-PR/pull/1) | 刻意埋漏洞 | 🔴 CRITICAL | 命中 **5 / 5**（SQLi×2、日誌 token、競態、負數邏輯） | 9.56s | 809 / **384** | 860 | **`$0.000581`** |
| [PR #2](https://github.com/lkc0317/llm-auto-review-PR/pull/2) | 正常乾淨改動 | 🔵 LOW | **零誤報**，正確辨識低風險調整 | 3.66s | 1,567 / **384** | 126 | **`$0.000254`** |
| [PR #8](https://github.com/lkc0317/llm-auto-review-PR/pull/8) | 新功能自我審查 | 🟡 MEDIUM | 抓出 3 項真 Bug（`+++` 行號偏移、ReDoS、decorator） | 17.90s | 1,845 / **1,664 (90%)** | 2,127 | **`$0.001308`** |
| [PR #10](https://github.com/lkc0317/llm-auto-review-PR/pull/10) | 混合文件 + XML 憑證 | 🟡 MEDIUM | **🛡️ 成功線上遮罩 `xml_tag_secret`** + 命中 SQLi | 9.55s | 987 / **384** | 766 | **`$0.000551`** |
| [PR #11](https://github.com/lkc0317/llm-auto-review-PR/pull/11) | 1,386 行大 PR 分段 | 🟡 MEDIUM | **`Chunks: 2` 並行**，抓出 fail-open 脫敏與分頁遺漏 | 20.94s | 6,023 / **768** | 4,975 | **`$0.003776`** |

## 核心工程與安全亮點
- **雙 Lambda 非同步 + 防重試燒錢**：Receiver 驗簽後秒回 `202` 避開 GitHub 10s 超時；Worker 設 `MaximumRetryAttempts: 0` 與 OpenAI SDK `max_retries=0`，杜絕靜默重試拖爆超時或重複扣費。
- **DynamoDB 單表（`PAY_PER_REQUEST` + 分級 TTL）**：`DEDUP`（7d 防 Webhook 重送）、`RATE`（30d，UTC 每日上限 50 次，超限留固定提示不叫 LLM）、`FINOPS`（90d，每筆 `< 1 KB`）。
- **Draft PR 零成本工作流**：Draft PR 直接跳過審查，按 **Ready for review** 才觸發 1 次；同一則 PR 永遠原地編輯更新 `<!-- ai-pr-review -->`，絕不洗版。
- **分段 Map-Reduce + Context-Aware**：
  - ≤ 8,000 chars 單次呼叫；大 PR 按檔案邊界分批並行（預設最多 **`6` 批 / `48,000` chars**，3 併發），合併去重取 Top 8。
  - 零依賴 `context_extractor.py`：Python (`ast` 含 `@decorator`) 與 JS/TS/Java/Rust/Go/C# 抽取 Enclosing Function + 1 層同檔 Caller（上限 4,000 chars）。
- **縱深安全防線**：
  - **Pre-LLM Secret Scrubber**：送往 LLM 前自動遮罩 XML 標籤/屬性、JSON/YAML/程式碼憑證、PEM 與雲端金鑰。
  - **`<untrusted_code_context>`** Prompt Injection 隔離、Contents API 路徑穿越防護、HMAC-SHA256 驗簽、外部 Fork 攔截、永不執行 PR 程式碼。
  - 敏感檔與辦公/文件檔（`.env*`、`credentials.xml`、`*.pem`、lockfile、`.pdf/.doc*/.xls*/.ppt*`、`.md/.txt/docs/**`）在計算預算前優先略過（保留 `prompts/*.md`）。
- **靜態 FinOps Dashboard（零 `useEffect`）**：私有 S3 + CloudFront OAC 託管 `frontend/index.html`（React 19 + `htm` CDN、`use(promise)` + `<Suspense>` + 純聲明式 SVG 圖表、`zh-TW`/`EN` 切換）；`dashboard.json` 採 **fail-closed Private Repo 脫敏**（`is_private is not False`）。

## FinOps 月成本試算（個人每月 100 個 PR）

| 元件 | 規格 / 免費額度 | 預估月費 |
|---|---|---:|
| **AWS Lambda**（Receiver + Worker） | 永久免費 100 萬次 / 40 萬 GB-秒 | **$0.00** |
| **DynamoDB / S3 / CloudFront / Logs** | PAY_PER_REQUEST + TTL / 免費層 / 14d Log | **~$0.00** |
| **DeepSeek API**（`deepseek-flash`） | 單次 ~$0.00025–$0.0038 USD | **~$0.05 – $0.15** |

*(零 VPC / NAT Gateway / EC2 / RDS；建議在 AWS Billing 設定 $1 USD 預算警報。)*

## 快速開始

### 1. 本機測試與 Eval 基準
```powershell
# 單元測試（54 個測試，零外部 API 依賴）
python -m unittest discover -s tests -v

# 離線 Mock Dry-Run
python scripts/review_pr.py --dry-run --mock --diff-file tests/fixtures/sample_vuln.diff

# 真實 API Dry-Run / Eval 評測（先複製 .env.example 為 .env 填入金鑰）
pip install -r requirements.txt
python scripts/review_pr.py --dry-run --diff-file tests/fixtures/sample_vuln.diff
python scripts/run_eval.py --live --output docs/EVAL_REPORT.md
```

### 2. 部署模式 A：單 Repo GitHub Actions
1. 在目標 Repo **Settings → Secrets and variables → Actions** 新增 Secret：`LLM_API_KEY`。
2. 選填 Variables：`LLM_BASE_URL`、`LLM_MODEL`、`REVIEW_LANGUAGE`、`MAX_DIFF_CHARS`、`MAX_OUTPUT_TOKENS`。

### 3. 部署模式 B：全帳號 GitHub App + AWS Lambda + FinOps Dashboard
1. 至 `https://github.com/settings/apps/new` 建立 GitHub App（`Contents: Read-only`、`Pull requests: Read & write`；事件勾選 `Pull request`；選 `Only on this account` → 安裝至 `All repositories`；**Credentials → Key pairs** 下載 `.pem` 並置於專案資料夾外）。
2. 將 `.pem` 轉為單行 base64，填入本機 `.env`（參考 [.env.example](.env.example)）：
   ```powershell
   [Convert]::ToBase64String([IO.File]::ReadAllBytes("C:\路徑\你的私鑰.pem"))
   ```
3. 手動部署後端與前端：
   ```powershell
   sam validate --template backend/template.yaml --region ap-east-1
   powershell -ExecutionPolicy Bypass -File scripts\deploy_sam.ps1 -DryRun
   powershell -ExecutionPolicy Bypass -File scripts\deploy_sam.ps1
   powershell -ExecutionPolicy Bypass -File scripts\deploy_frontend.ps1
   ```
4. 將輸出的 `WebhookFunctionUrl` 貼回 GitHub App **General → Webhook URL** 儲存；打開 `DashboardUrl` 即可檢視觀測台。

## 環境變數一覽

| 變數 | 預設值 | 說明 |
|---|---|---|
| `LLM_API_KEY` | *(必填)* | OpenAI 相容端點 API Key |
| `LLM_BASE_URL` | `https://api.deepseek.com` | 支援 OpenAI / OpenRouter / Groq / 本地 Ollama |
| `LLM_MODEL` | `deepseek-flash` | 模型名稱（內建 DeepSeek Peak/Off-Peak 與 OpenAI 計費） |
| `REVIEW_LANGUAGE` | `zh-TW` | `zh-TW` 或 `en`（Lambda 改環境變數即刻生效，免重 build） |
| `MAX_DIFF_CHARS` | `48000` | 單次 PR diff 字元硬上限（配合 6 批分段） |
| `MAX_OUTPUT_TOKENS` | `6000` | 模型輸出 Token 上限 |
| `LLM_TIMEOUT_SECONDS` | `60` | 單次 LLM API 逾時秒數（配合 `max_retries=0` 與 Lambda `120s`） |
| `DAILY_REVIEW_LIMIT` | `50` | DynamoDB UTC 每日審查次數硬上限 |

## 目錄結構
```text
.
├── AGENTS.md / GOAL.md / DONE.md / TODO.md
├── prompts/default.md              # 靜態 System Prompt（Prefix Caching）
├── scripts/                        # 核心審查引擎（CLI / Actions / Lambda 共用）
│   ├── diff_utils.py               # 雜訊/文件/敏感檔過濾與截斷
│   ├── secret_scrubber.py          # Pre-LLM 憑證脫敏（XML/JSON/YAML/Key）
│   ├── chunk_utils.py              # 按檔案邊界分段 Map-Reduce（最多 6 批）
│   ├── context_extractor.py        # Python AST / 大括號語言函式與 Caller 抽取
│   ├── prompt.py / pricing.py / review_pr.py / run_eval.py
│   └── deploy_sam.ps1 / deploy_frontend.ps1
├── backend/                        # AWS SAM 轉接層（template.yaml, receiver, worker, db, dashboard, github_app）
├── frontend/index.html             # React 19 零 useEffect FinOps Dashboard
├── .github/workflows/              # ci.yml（54 測試）& pr-review.yml
├── tests/                          # 54 單元測試 + fixtures + eval_cases/
└── docs/                           # AGENT_PR_GUIDE.md & EVAL_REPORT.md
```

---

# English

> A lightweight, vendor-agnostic, near-zero-cost **AI Automated PR Code Review & FinOps Telemetry Platform**.  
> One decoupled Python core powers both **GitHub Actions (single repo)** and a **GitHub App + AWS Lambda + DynamoDB + S3/CloudFront stack (all public + private repos in an account)**.

- 🌐 **Live FinOps Dashboard**: [https://d24o3o3kb69gwr.cloudfront.net/](https://d24o3o3kb69gwr.cloudfront.net/)
- 🤖 **For AI coding agents**: [docs/AGENT_PR_GUIDE.md](docs/AGENT_PR_GUIDE.md)
- 📊 **Eval benchmark report (Diff-Only vs Context-Aware)**: [docs/EVAL_REPORT.md](docs/EVAL_REPORT.md)
- 🧭 **Project tracking**: [GOAL.md](GOAL.md) · [DONE.md](DONE.md) · [TODO.md](TODO.md)

## Architecture (Serverless GitHub App + FinOps Dashboard)
1. **Receiver Lambda** (`arm64`, `python3.13`, Function URL): verifies `X-Hub-Signature-256` with `hmac.compare_digest`, skips external forks and Draft PRs (triggers once on `ready_for_review`), and invokes Worker asynchronously to return HTTP `202` well under GitHub's 10s webhook timeout.
2. **Worker Lambda** (`arm64`, `python3.13`, `120s` timeout, `MaximumRetryAttempts: 0`): enforces DynamoDB idempotency (`DEDUP`) and daily quota (`50/UTC day`), filters noise/docs/sensitive files *before* budget counting, runs **Pre-LLM Secret Scrubber**, extracts bounded enclosing-function + 1-level caller context (`<= 4,000` chars, wrapped in `<untrusted_code_context>`), calls the LLM (`max_retries=0`, up to `6` parallel chunks), upserts the single `<!-- ai-pr-review -->` comment, writes compact FinOps metrics, and publishes `dashboard.json` to private S3.
3. **Static FinOps Dashboard** (`frontend/index.html` on private S3 + CloudFront OAC): built with **React 19 + `htm` via CDN**, native `use(promise)` + `<Suspense>`, declarative SVG charts, **zero `useEffect`**, `zh-TW`/`EN` toggle, and **fail-closed private-repo redaction** (`is_private is not False`).

## Live End-to-End Verification (`ap-east-1`)

| PR | Scenario | Risk | Result | Latency | Input / Cache Hit | Output | Est. Cost |
|---|---|---|---|---:|---:|---:|---:|
| [PR #1](https://github.com/lkc0317/llm-auto-review-PR/pull/1) | Deliberate vulns | 🔴 CRITICAL | Caught **5 / 5** bugs | 9.56s | 809 / **384** | 860 | `$0.000581` |
| [PR #2](https://github.com/lkc0317/llm-auto-review-PR/pull/2) | Clean feature PR | 🔵 LOW | **0 false positives** | 3.66s | 1,567 / **384** | 126 | `$0.000254` |
| [PR #8](https://github.com/lkc0317/llm-auto-review-PR/pull/8) | Self-review (dogfooding) | 🟡 MEDIUM | Caught 3 real bugs (`+++` offset, ReDoS, decorators) | 17.90s | 1,845 / **1,664 (90%)** | 2,127 | `$0.001308` |
| [PR #10](https://github.com/lkc0317/llm-auto-review-PR/pull/10) | Mixed docs + XML secret | 🟡 MEDIUM | **🛡️ Redacted `xml_tag_secret` pre-LLM** + caught SQLi | 9.55s | 987 / **384** | 766 | `$0.000551` |
| [PR #11](https://github.com/lkc0317/llm-auto-review-PR/pull/11) | Large 1,386-line PR | 🟡 MEDIUM | **`Chunks: 2`**, caught fail-open privacy bug & pagination | 20.94s | 6,023 / **768** | 4,975 | `$0.003776` |

## Key Engineering Highlights
- **Prefix Caching first**: static `prompts/default.md` achieves up to **90%** cache hit rate in live runs.
- **Security by default**: Pre-LLM credential scrubbing (XML, JSON, YAML, code, PEM, cloud keys), `<untrusted_code_context>` prompt-injection boundary, `posixpath` traversal guard, zero execution of untrusted PR code, never uses `pull_request_target`, fail-closed private repo redaction.
- **Strict FinOps & reliability**: DynamoDB `PAY_PER_REQUEST` with tiered TTL (7d dedup / 30d rate limit / 90d FinOps), `MAX_DIFF_CHARS=48000` / `6` chunks, `MAX_OUTPUT_TOKENS=6000`, `max_retries=0`, `MaximumRetryAttempts=0`, 14-day CloudWatch Logs, zero VPC / NAT / EC2 / RDS.
- **Near-zero monthly cost**: AWS Free Tier (`~$0.00/mo`) + DeepSeek tokens (`~$0.05–$0.15/mo` for 100 PRs).

## Quick Start
```powershell
# 1. Unit tests (54 tests, zero external deps)
python -m unittest discover -s tests -v

# 2. Offline mock dry-run & eval harness
python scripts/review_pr.py --dry-run --mock --diff-file tests/fixtures/sample_vuln.diff
python scripts/run_eval.py --mock

# 3. Live DeepSeek dry-run & eval (copy .env.example -> .env and set LLM_API_KEY)
pip install -r requirements.txt
python scripts/review_pr.py --dry-run --diff-file tests/fixtures/sample_vuln.diff
python scripts/run_eval.py --live --output docs/EVAL_REPORT.md

# 4. Deploy AWS SAM backend & S3/CloudFront dashboard (manual only)
sam validate --template backend/template.yaml --region ap-east-1
powershell -ExecutionPolicy Bypass -File scripts\deploy_sam.ps1 -DryRun
powershell -ExecutionPolicy Bypass -File scripts\deploy_sam.ps1
powershell -ExecutionPolicy Bypass -File scripts\deploy_frontend.ps1
```

## Roadmap
See [TODO.md](TODO.md) for the full backlog (live eval report, GitHub Checks API annotations, `.ai-review.yml` multi-profile support incl. prose/novel proofreading, native Anthropic/Gemini adapters, inline suggestions, `/review` & `/ask` commands, and 👍/👎 feedback loop).
