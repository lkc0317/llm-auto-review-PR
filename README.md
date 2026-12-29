# AI Automated PR Code Review

> 輕量、廠商無關（Vendor-agnostic）、可零伺服器月費運行的 **AI 自動 PR 程式碼審查系統**。  
> 同一套解耦 Python 核心同時支援 **GitHub Actions（單 Repo）** 與 **GitHub App + AWS Lambda 雙函式非同步架構（全帳號 Public + Private Repos）**。

> 🤖 **給其他 AI Agent / 跨專案參考**：請先閱讀 [docs/AGENT_PR_GUIDE.md](docs/AGENT_PR_GUIDE.md)。

---

## 系統架構（Serverless GitHub App 模式）

```mermaid
flowchart LR
    GH["GitHub (All Repos)"] -->|"PR opened / synchronize\n(HMAC-SHA256 Webhook)"| URL["Lambda Function URL\n($0, 免 API Gateway)"]
    URL --> RX["Receiver Lambda\n(arm64, python3.13)\n驗簽 / 擋 Fork / 秒回 202"]
    RX -->|"Async Invoke\n(解 10s Webhook 超時)"| WK["Worker Lambda\n(arm64, python3.13)\n複用 scripts/ 核心"]
    PR["prompts/default.md\n(靜態前綴 Prefix Caching)"] -.-> WK
    WK -->|"JWT 換短期 Token\n抓 Diff / Upsert 留言"| GH
    WK -->|"OpenAI 相容 SDK"| LLM["DeepSeek API\n(deepseek-flash)"]
```

## 核心工程亮點
- **安全護欄（Security-first）**：
  - GitHub App 僅接收純文字 Diff，**永遠不執行 PR 內的外部程式碼**；Receiver 使用 `hmac.compare_digest` 驗證 `X-Hub-Signature-256`，並直接攔截外部 Fork PR。
  - GitHub Actions 模式採用標準 `pull_request`（嚴禁 `pull_request_target`）與最小權限。
  - 所有錯誤輸出皆經過 `sanitize_text()` 自動遮罩金鑰，絕不外洩憑證。
- **成本控制與 Prefix Caching**：
  - 獨立靜態提示詞 [prompts/default.md](prompts/default.md) 置於 System Message 最前端，最大化 DeepSeek / OpenAI 自動 Prefix Caching 命中率。
  - 自動略過 Lockfile（`package-lock.json`、`poetry.lock` 等）、建置產物、二進位檔與純文件 PR（`.md`/`.txt`/`docs/**`），並設 `MAX_DIFF_CHARS` 與 `MAX_OUTPUT_TOKENS` 上限。
  - AWS 免費層紅線：`arm64` 純 ZIP、無 VPC / NAT / EC2 / RDS、CloudWatch Logs 14 天自動過期（個人使用 AWS 帳單趨近 `$0`）。
- **防洗版與可觀測性（Observability）**：
  - 以隱藏標記 `<!-- ai-pr-review -->` 原地更新同一則 PR 留言。
  - 底部自動附上 `Model`、`Input Tokens`（含 `cache hit`）、`Output Tokens`、`耗時 (s)` 與 `預估成本 (USD)`（支援 DeepSeek Peak / Off-Peak 半價估算）。

## 本機實測結果（`tests/fixtures/sample_vuln.diff`）
針對內含硬編碼金鑰、SQL Injection、敏感資訊寫入 Log 與非原子轉帳競態條件的測試 Diff（含 `package-lock.json` 雜訊）：
- **過濾**：成功略過 `package-lock.json`
- **偵測**：命中全部 **6 項**高/中風險問題（含額外抓出未 `commit` / 未檢查 `rowcount`）
- **效能與成本**（`deepseek-flash`，Peak 時段）：`Input: 920 (cache hit: 128)` | `Output: 888` | `耗時: 3.85s` | `預估成本: $0.001304 USD`

---

## 目錄結構
```text
.
├── AGENTS.md                       # 專案總綱與硬規則（< 60 行）
├── GOAL.md / DONE.md / TODO.md     # 願景、已完成項目與 Enhancements Backlog
├── prompts/
│   └── default.md                  # 靜態 System Prompt（修改審查規則只改這支）
├── scripts/                        # 核心審查引擎（CLI / Actions / Lambda 共用）
│   ├── diff_utils.py               # Git diff 過濾與安全截斷
│   ├── prompt.py                   # 載入靜態前綴與組裝 User Prompt
│   ├── pricing.py                  # DeepSeek Peak/Off-Peak 與 Cache Hit 計費
│   ├── review_pr.py                # OpenAI SDK 呼叫、Markdown 渲染、PR 留言同步
│   └── deploy_sam.ps1              # 本機讀取 .env 的 AWS SAM 手動部署腳本
├── backend/                        # Stage 3: AWS Lambda + GitHub App 轉接層
│   ├── template.yaml               # AWS SAM IaC（ap-east-1, arm64, 雙 Lambda）
│   ├── receiver.py                 # Webhook 驗簽、過濾、非同步呼叫 Worker
│   ├── worker.py                   # 換取 Installation Token 並呼叫核心審查
│   └── github_app.py               # RS256 JWT 與 GitHub REST API 封裝
├── .github/workflows/pr-review.yml # Stage 1: 單 Repo GitHub Actions 範本
├── tests/                          # 單元測試（21 tests）與漏洞範例 diff
└── docs/AGENT_PR_GUIDE.md          # 給 AI Agent 的 PR 行為契約
```

---

## 快速開始

### 1. 本機測試（不需推上 GitHub）
```powershell
# 單元測試（零外部 API 依賴）
python -m unittest discover -s tests -v

# 離線 Mock Dry-Run
python scripts/review_pr.py --dry-run --mock --diff-file tests/fixtures/sample_vuln.diff

# 真實 API Dry-Run（先複製 .env.example 為 .env 並填入 LLM_API_KEY）
pip install -r requirements.txt
python scripts/review_pr.py --dry-run --diff-file tests/fixtures/sample_vuln.diff
```

### 2. 部署模式 A：單 Repo GitHub Actions
1. 在目標 Repo 的 **Settings → Secrets and variables → Actions** 新增 Secret：`LLM_API_KEY`。
2. 選填 Variables：`LLM_BASE_URL`（預設 `https://api.deepseek.com`）、`LLM_MODEL`（預設 `deepseek-flash`）、`REVIEW_LANGUAGE`（`zh-TW` / `en`）。

### 3. 部署模式 B：全帳號 GitHub App + AWS Lambda（AWS SAM）
1. 建立 GitHub App（最小權限：`Contents: Read-only`、`Pull requests: Read & write`；訂閱 `Pull request`；選 `Only on this account`；安裝至 `All repositories`）。
2. 複製 `.env.example` 為 `.env`，填入 `LLM_API_KEY`、`GITHUB_APP_ID`、`GITHUB_APP_PRIVATE_KEY`（base64 PEM）、`GITHUB_WEBHOOK_SECRET`。
3. 驗證並手動部署：
   ```powershell
   sam validate --template backend/template.yaml --region ap-east-1
   powershell -ExecutionPolicy Bypass -File scripts\deploy_sam.ps1 -DryRun
   powershell -ExecutionPolicy Bypass -File scripts\deploy_sam.ps1
   ```
4. 將輸出的 `WebhookFunctionUrl` 貼回 GitHub App 的 **Webhook URL** 並儲存。

---

## 演進路線（Roadmap）
詳細待辦與強化項目見 [TODO.md](TODO.md)：
- [ ] Eval 基準測試集（量化 Precision / Recall / False Positive Rate）
- [ ] DynamoDB 冪等去重（`repo#pr#head_sha`）與 FinOps 成本紀錄
- [ ] 靜態前端 Dashboard（S3 + CloudFront + Chart.js）
- [ ] Hybrid 靜態金鑰掃描 + `.ai-review.yml` 多場景 Profile（含 `novel` 校對模式）
- [ ] PR Inline 逐行留言與 `/ask` 互動指令
