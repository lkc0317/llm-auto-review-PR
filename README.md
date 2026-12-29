# AI Automated PR Code Review

[![CI](https://github.com/lkc0317/llm-auto-review-PR/actions/workflows/ci.yml/badge.svg)](https://github.com/lkc0317/llm-auto-review-PR/actions/workflows/ci.yml)

> 輕量、廠商無關（Vendor-agnostic）、可近乎零月費運行的 **AI 自動 PR 程式碼審查平台**。  
> 同一套解耦 Python 核心同時支援 **GitHub Actions（單 Repo）** 與 **GitHub App + AWS Lambda 雙函式非同步架構（全帳號 Public + Private Repos）**。

> 🤖 **給其他 AI Agent / 跨專案參考**：請先閱讀 [docs/AGENT_PR_GUIDE.md](docs/AGENT_PR_GUIDE.md)。  
> 📊 **Eval 基準報告（Diff-Only vs Context-Aware）**：見 [docs/EVAL_REPORT.md](docs/EVAL_REPORT.md)。

---

## 目錄
- [系統架構](#系統架構serverless-github-app-模式)
- [線上實測結果](#線上實測結果live-pr-驗證)
- [架構設計決策（ADR）](#架構設計決策adr--why-this-design)
- [安全模型](#安全模型security-architecture)
- [FinOps 成本試算](#finops-月成本試算)
- [快速開始](#快速開始)
- [環境變數與多模型切換](#環境變數與多模型切換)
- [排錯指南](#排錯指南troubleshooting)
- [目錄結構與文件](#目錄結構)
- [演進路線](#演進路線roadmap)

---

## 系統架構（Serverless GitHub App 模式）

```mermaid
flowchart LR
    GH["GitHub (All Repos:\nPublic + Private)"] -->|"PR opened / synchronize\n(HMAC-SHA256 Webhook)"| URL["Lambda Function URL\n($0, 免 API Gateway)"]
    URL --> RX["Receiver Lambda\n(arm64, python3.13, 256MB)\n驗簽 / 擋 Fork / 秒回 202"]
    RX -->|"Async Invoke\n(MaximumRetryAttempts: 0)"| WK["Worker Lambda\n(arm64, python3.13, 512MB)\n複用 scripts/ 核心"]
    SCRUB["Pre-LLM Secret Scrubber\n(XML/JSON/YAML/雲端金鑰遮罩)"] -.-> WK
    PR["prompts/default.md\n(靜態前綴 Prefix Caching)"] -.-> WK
    WK -->|"JWT 換短期 Token\n抓 Diff / Upsert 留言"| GH
    WK -->|"OpenAI 相容 SDK"| LLM["DeepSeek API\n(deepseek-flash)"]
    WK -.->|"14 天自動過期"| CW["CloudWatch Logs"]
```

---

## 線上實測結果（Live PR 驗證）

所有數據皆來自本 Repo 真實部署在 AWS `ap-east-1` 的 GitHub App（`my-ai-pr-review-bot-2026`）：

| PR | 測試類型 | 風險等級 | 審查結果 | 耗時 | Input / Cache Hit | Output | 預估成本 (USD) |
|---|---|---|---|---:|---:|---:|---:|
| [PR #1](https://github.com/lkc0317/llm-auto-review-PR/pull/1) | 刻意埋漏洞 | 🔴 CRITICAL | 命中 **5 / 5** 漏洞（2× SQLi、日誌 token、非原子競態、負數提款漏洞） | 9.56s | 809 / **384** | 860 | **`$0.000581`** (off-peak) |
| [PR #2](https://github.com/lkc0317/llm-auto-review-PR/pull/2) | 正常乾淨改動 | 🔵 LOW | **零誤報**，正確辨識低風險過濾與測試調整 | 3.66s | 1,567 / **384** | 126 | **`$0.000254`** (off-peak) |
| [PR #8](https://github.com/lkc0317/llm-auto-review-PR/pull/8) | 自家新功能 Dogfooding | 🟡 MEDIUM | 抓出 3 項真 Bug（hunk `+++` 行號偏移、ReDoS、decorator 漏抓） | 17.90s | 1,845 / **1,664 (90%)** | 2,127 | **`$0.001308`** (off-peak) |

> PR #1 耗時 **9.56s** 直接印證了「雙 Lambda 非同步架構」的必要性——單 Lambda 同步模式極易撞上 GitHub Webhook **10 秒超時限制**。

---

## 架構設計決策（ADR — Why this design?）

| 決策 | 原因與 Trade-off |
|---|---|
| **雙 Lambda 非同步（Receiver + Worker）** | GitHub Webhook 超過 10 秒會判定超時並重試。Receiver 驗簽後立刻回 `202`，再非同步呼叫 Worker 跑 AI，免費且不需要架設 SQS。 |
| **Worker `MaximumRetryAttempts: 0`** | 非同步 Lambda 預設會重試 2 次；關閉自動重試可避免單次異常導致 LLM Token 重複燃燒。 |
| **可選 `WorkerReservedConcurrency`** | 預留 `WorkerReservedConcurrency` 參數限制並發上限（預設 `0` 避免低配額帳號部署失敗；額度允許時建議設 `5` 防流量尖峰）。 |
| **靜態 System Prompt 置頂（Prefix Caching）** | 固定規則與 JSON Schema 放在 [prompts/default.md](prompts/default.md)，絕不塞時間戳或 PR 編號。實測穩定命中 `384` cache tokens（DeepSeek cache hit 費率僅約未命中的 2%）。 |
| **純 ZIP + `arm64` + 零 VPC / NAT** | 不打包重型依賴或 Docker，冷啟動快、免 ECR 與 NAT Gateway（省 ~$32/月）費用。 |
| **核心引擎與觸發層解耦** | 同一份 `scripts/` 同時支援本機 `--dry-run`、單 Repo GitHub Actions 與全帳號 AWS Lambda。 |

---

## 安全模型（Security Architecture）

| 防線 | 實作位置 | 防禦目標 |
|---|---|---|
| **Pre-LLM Secret Scrubber** | [scripts/secret_scrubber.py](scripts/secret_scrubber.py) | 送往 LLM 廠商**前**自動遮罩 XML 標籤/屬性（`<password>`、`<apiKey>`、`clientSecret=""`）、JSON/YAML/程式碼憑證、PEM 私鑰與雲端金鑰（`AKIA`/`ghp_`/`sk-`/`AIza`/`xox`）。 |
| **敏感檔案直接略過** | [scripts/diff_utils.py](scripts/diff_utils.py) | 排除 `.env`、`.env.*`（保留 `.env.example`）、`credentials.xml`、`secrets.*`、`*.pem`、`*.key`、`*.pfx`、`*.jks`、lockfile 與辦公文件（`.pdf`/`.doc*`/`.xls*`/`.ppt*`）。 |
| **Webhook HMAC-SHA256 驗簽** | [backend/receiver.py](backend/receiver.py) | 使用 `hmac.compare_digest` 常數時間比對 `X-Hub-Signature-256`，防止偽造請求盜打 URL 燒 Token。 |
| **絕不執行 PR 外部程式碼** | GitHub App 模式 | AWS Lambda 只接收純文字 diff 並執行自家部署程式；並攔截所有外部 Fork PR。 |
| **Actions 安全預設** | [.github/workflows/pr-review.yml](.github/workflows/pr-review.yml) | 使用標準 `pull_request`（嚴禁 `pull_request_target`），外部 Fork 不啟動 Runner，缺金鑰優雅跳過（`exit 0`）。 |
| **錯誤日誌金鑰遮罩** | [scripts/review_pr.py](scripts/review_pr.py) | 所有例外訊息經過 `sanitize_text()` 遮罩 `LLM_API_KEY`、`GITHUB_TOKEN` 與私鑰。 |

---

## FinOps 月成本試算

假設個人 / 小團隊每月 **100 個 PR**：

| 元件 | 規格 / 免費額度 | 預估月費 |
|---|---|---:|
| **AWS Lambda**（Receiver + Worker） | 每月永久免費 100 萬次請求 / 40 萬 GB-秒 | **$0.00** |
| **Lambda Function URL** | 免 API Gateway，內建 HTTPS | **$0.00** |
| **CloudWatch Logs** | 每月免費 5 GB（已釘死 14 天自動過期） | **$0.00** |
| **DeepSeek API**（`deepseek-flash`） | 單次 ~$0.00025–$0.0013 USD | **~$0.05 – $0.13** |
| **合計** | — | **< NT$5 / 月** |

*(提醒：請勿建立 VPC / NAT Gateway，並在 AWS Billing 設定 $1 USD 預算警報作為保險絲。)*

---

## 快速開始

### 1. 本機測試（不需推上 GitHub）
```powershell
# 單元測試（45 個測試，零外部 API 依賴）
python -m unittest discover -s tests -v

# 離線 Mock Dry-Run（檢視 Markdown、Secret Scrubber 橫幅與 Observability）
python scripts/review_pr.py --dry-run --mock --diff-file tests/fixtures/sample_vuln.diff

# 真實 API Dry-Run（先複製 .env.example 為 .env 並填入 LLM_API_KEY）
pip install -r requirements.txt
python scripts/review_pr.py --dry-run --diff-file tests/fixtures/sample_vuln.diff
```

### 2. 部署模式 A：單 Repo GitHub Actions
1. 在目標 Repo 的 **Settings → Secrets and variables → Actions** 新增 Secret：`LLM_API_KEY`。
2. 選填 Variables：`LLM_BASE_URL`、`LLM_MODEL`、`REVIEW_LANGUAGE`、`MAX_DIFF_CHARS`。

### 3. 部署模式 B：全帳號 GitHub App + AWS Lambda（AWS SAM）
1. 至 `https://github.com/settings/apps/new` 建立 GitHub App：
   - Permissions：`Contents: Read-only`、`Pull requests: Read and write`
   - Events：勾選 `Pull request`
   - Installation：`Only on this account` → 安裝至 **`All repositories`**
   - 到 **Credentials → Key pairs** 產生並下載 `.pem` 私鑰（**放在專案資料夾外**）
2. 將 `.pem` 轉為單行 base64：
   ```powershell
   [Convert]::ToBase64String([IO.File]::ReadAllBytes("C:\路徑\你的私鑰.pem"))
   ```
3. 複製 `.env.example` 為 `.env`，填入 `LLM_API_KEY`、`GITHUB_APP_ID`、`GITHUB_APP_PRIVATE_KEY`、`GITHUB_WEBHOOK_SECRET`。
4. 驗證並手動部署（**禁止自動化 `sam deploy`**）：
   ```powershell
   sam validate --template backend/template.yaml --region ap-east-1
   powershell -ExecutionPolicy Bypass -File scripts\deploy_sam.ps1 -DryRun
   powershell -ExecutionPolicy Bypass -File scripts\deploy_sam.ps1
   ```
5. 將輸出的 `WebhookFunctionUrl` 貼回 GitHub App **General → Webhook URL** 並儲存。

---

## 環境變數與多模型切換

| 變數 | 預設值 | 說明 |
|---|---|---|
| `LLM_API_KEY` | *(必填)* | OpenAI 相容端點 API Key |
| `LLM_BASE_URL` | `https://api.deepseek.com` | 切換 OpenAI / OpenRouter / Groq / Ollama 只需改此項 |
| `LLM_MODEL` | `deepseek-flash` | 模型名稱（內建 DeepSeek Peak/Off-Peak 與 OpenAI 計費估算） |
| `REVIEW_LANGUAGE` | `zh-TW` | `zh-TW` 或 `en`（AWS Lambda 直接改環境變數即刻生效，**免重 build**） |
| `MAX_DIFF_CHARS` | `32000` | 送給 LLM 的 Diff 字元硬上限（超過後由 `chunk_utils` 分段審查） |
| `MAX_OUTPUT_TOKENS` | `6000` | 模型輸出 Token 上限 |
| `LLM_TIMEOUT_SECONDS` | `60` | 單次 API 請求逾時秒數（配合 `max_retries=0` 與 Lambda `120s` 超時） |
| `DAILY_REVIEW_LIMIT` | `50` | DynamoDB UTC 每日自動審查次數硬上限 |

**切換其他 OpenAI 相容供應商範例：**
```env
# OpenAI
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini

# 本地 Ollama
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=qwen2.5-coder:14b
```

---

## 排錯指南（Troubleshooting）
- **PR 沒收到 Bot 留言**：到 GitHub App 設定頁 → **Advanced → Recent Deliveries**，確認 Webhook 狀態碼是否為 `202`（若是 `401` 表示 `GITHUB_WEBHOOK_SECRET` 與 `.env` 不一致）。
- **查看 Worker 執行日誌**：
  ```powershell
  aws logs tail /aws/lambda/ai-pr-review-worker --region ap-east-1 --since 10m
  ```
- **Windows `sam build` 找不到 Python 3.12**：`backend/template.yaml` 已對齊 `python3.13`；若未來遇到原生 C 套件不相容，可改用 `sam build --template backend/template.yaml --use-container`（仍是純 ZIP 部署）。
- **只想改 Comment 語言**：進 AWS Lambda `ai-pr-review-worker` → **Configuration → Environment variables** 修改 `REVIEW_LANGUAGE` 存檔即可，或改 `.env` 後執行 `scripts\deploy_sam.ps1 -SkipBuild`。

---

## 目錄結構與文件
```text
.
├── AGENTS.md                       # 專案總綱與硬規則（< 60 行）
├── GOAL.md / DONE.md / TODO.md     # 願景、已完成項目與 Enhancements Backlog
├── prompts/default.md              # 靜態 System Prompt（修改審查規則只改這支）
├── scripts/                        # 核心審查引擎（CLI / Actions / Lambda 共用）
│   ├── diff_utils.py               # Git diff 過濾（lock/office/sensitive）與截斷
│   ├── secret_scrubber.py          # Pre-LLM 憑證掃描與脫敏（XML/JSON/YAML/Key）
│   ├── chunk_utils.py              # 大 PR 按檔案邊界分段 Map-Reduce 與合併去重
│   ├── context_extractor.py        # Python AST / 大括號語言函式與 1 層 Caller 抽取
│   ├── prompt.py                   # 載入靜態前綴與組裝 <untrusted_code_context>
│   ├── pricing.py                  # DeepSeek Peak/Off-Peak 與 Cache Hit 計費
│   ├── review_pr.py                # OpenAI SDK 呼叫（max_retries=0）、Markdown 渲染、留言 Upsert
│   └── deploy_sam.ps1              # 本機讀取 .env 的 AWS SAM 手動部署腳本
├── backend/                        # Stage 3: AWS Lambda + GitHub App 轉接層
│   ├── template.yaml               # AWS SAM IaC（ap-east-1, arm64, 雙 Lambda + DynamoDB）
│   ├── db.py                       # DynamoDB 冪等去重、每日 50 次上限與 FinOps 紀錄
│   ├── receiver.py                 # Webhook 驗簽、擋 Fork/Draft、ready_for_review、非同步觸發
│   ├── worker.py                   # 換取 Installation Token、抓上下文、呼叫核心審查
│   └── github_app.py               # RS256 JWT、Contents API（路徑防護）與 GitHub REST 封裝
├── .github/workflows/
│   ├── ci.yml                      # CI：push/PR 自動跑全部 45 個單元測試
│   └── pr-review.yml               # Stage 1: 單 Repo GitHub Actions 範本
├── tests/                          # 單元測試（45 tests）與漏洞範例 diff
└── docs/AGENT_PR_GUIDE.md          # 給 AI Agent 的 PR 行為契約
```

## 演進路線（Roadmap）
完整待辦清單見 [TODO.md](TODO.md)：
- [ ] DynamoDB 冪等去重 + **每日呼叫上限** + FinOps 成本紀錄
- [ ] Eval 基準測試集（量化 Precision / Recall / False Positive Rate）
- [ ] 靜態前端 Dashboard（S3 + CloudFront + Chart.js）
- [ ] **GitHub Checks API** 原生行內標註（Annotations）
- [ ] **Context-Aware Review**（Enclosing Function 上下文與 Caller 追蹤）
- [ ] `.ai-review.yml` 多場景 Profile（含 `novel` 小說校對）與 👍/👎 誤報追蹤
- [ ] 原生多供應商 LLM（Anthropic / Gemini）與 `/review`、`/ask` 互動指令
