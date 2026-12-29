# DONE — 已完成項目

## Stage 1（MVP — 已完成並本機驗證）
- [x] 建立精簡版 [AGENTS.md](AGENTS.md)（嚴格 `< 60` 行；含禁止讀取 `.env` 硬規則與 5 階段 Gate）。
- [x] 建立 GitHub Actions workflow [.github/workflows/pr-review.yml](.github/workflows/pr-review.yml)（`pull_request` `opened`/`synchronize`、`concurrency` 取消舊 run、擋 Fork、`paths-ignore` 跳過純 `.md`/`.txt`/`docs/**`）。
- [x] 實作解耦的核心引擎（`scripts/`）：
  - [scripts/diff_utils.py](scripts/diff_utils.py)：排除 lockfile、build、binary、常見辦公文件（`.pdf/.doc*/.xls*/.ppt*`）與敏感檔（`.env*`、`credentials.xml`、`*.pem` 等），並在計算預算前先排除文件檔（保留 `prompts/*.md`）。
  - [scripts/secret_scrubber.py](scripts/secret_scrubber.py)：Pre-LLM 確定性憑證掃描與脫敏（XML 標籤/屬性、JSON/YAML/程式碼憑證、PEM 與雲端金鑰）。
  - [scripts/prompt.py](scripts/prompt.py)：100% 靜態前綴 System Prompt（載入 [prompts/default.md](prompts/default.md)）+ `<untrusted_code_context>` 不可信資料邊界。
  - [scripts/pricing.py](scripts/pricing.py)：DeepSeek Peak / Off-Peak 半價與 Cache Hit 成本估算。
  - [scripts/review_pr.py](scripts/review_pr.py)：OpenAI 相容 SDK（預設 `deepseek-flash`、`max_retries=0`）、`load_dotenv()` 零依賴讀取、密鑰遮罩、單一 `<!-- ai-pr-review -->` 留言原地更新、Observability 小結、`MAX_DIFF_CHARS=48000`、`MAX_OUTPUT_TOKENS=6000`。
- [x] 建立給其他 AI Agent 閱讀的指南 [docs/AGENT_PR_GUIDE.md](docs/AGENT_PR_GUIDE.md)。

## Stage 3 Core（已建置、驗證並上線 AWS `ap-east-1`）
- [x] 雙 Lambda 非同步架構（[backend/receiver.py](backend/receiver.py)、[backend/worker.py](backend/worker.py)、[backend/github_app.py](backend/github_app.py)）與 AWS SAM [backend/template.yaml](backend/template.yaml)（`arm64`、`python3.13`、純 ZIP、Function URL、14 天 CloudWatch Logs、零 VPC/NAT/EC2/RDS）。
- [x] 獨立 CI workflow [.github/workflows/ci.yml](.github/workflows/ci.yml) + `main` 分支 Ruleset（`Restrict deletions` + `Block force pushes`）。
- [x] PR #1（漏洞 5/5）、PR #2（正常零誤報）、PR #10（混合文件 + XML 憑證 `xml_tag_secret` 線上遮罩 + SQLi）真實端到端驗證通過。

## PR-A（PR #5）— DynamoDB 冪等、日上限、FinOps 與 Draft PR 過濾
- [x] [backend/db.py](backend/db.py) 單表 DynamoDB（`PAY_PER_REQUEST`、分級 TTL、每筆 `< 1 KB`）：去重（7d）、UTC 每日 50 次上限（30d，超限留固定提示不叫 LLM）、FinOps 紀錄（90d）。
- [x] Draft PR 跳過審查並支援 **`ready_for_review`** 事件（省 Token 防連推洗頻）。
- [x] 調高 `MAX_OUTPUT_TOKENS=6000` 並限制最多 8 項高訊號發現，避免大 PR JSON 截斷。

## PR-B（PR #6 + PR #7）— 分級分段 Map-Reduce Review 與防重試護欄
- [x] [scripts/chunk_utils.py](scripts/chunk_utils.py)：小/中 PR（≤ 8,000 chars）單次呼叫；大 PR 按檔案邊界分批並行呼叫（上限 **`6` 批**、最多 3 併發），合併去重取 Top 8 並在 Observability 顯示 `Chunks: N`。
- [x] 修正 CI 零依賴測試 mock、Worker `Timeout: 120s`、`LLM_TIMEOUT_SECONDS=60` 與 `max_retries=0`。

## PR-C（PR #8）— Context-Aware Review 與多輪 Dogfooding 加固
- [x] [scripts/context_extractor.py](scripts/context_extractor.py)（零依賴）：Python (`ast` 含 `@decorator`) + 大括號語言（JS/TS/Java/Rust/Go/C#）抽取 Enclosing Function + 1 層同檔 Caller（上限 4,000 chars）。
- [x] [backend/github_app.py](backend/github_app.py) 新增 `fetch_file_content`（`5s` timeout、`posixpath` 路徑穿越防禦、記錄 HTTP 錯誤狀態碼）。
- [x] 加強 `<untrusted_code_context>` 防 Prompt Injection 與防幻覺紀律；修復 hunk `+++`/`---` 行號偏移、ReDoS 正則與 `@decorator` 歸屬（PR #8 實測 **90% Cache Hit**：`1,664 / 1,845`）。

## PR-D（PR #9）— Eval 基準測試框架與文件預算修正
- [x] [tests/eval_cases/cases.json](tests/eval_cases/cases.json)（10 份案例：6 漏洞 + 4 乾淨易誤報對照組）+ [scripts/run_eval.py](scripts/run_eval.py)（`--mock` / `--live`）+ [docs/EVAL_REPORT.md](docs/EVAL_REPORT.md)。
- [x] 修復文件檔吃光 `MAX_DIFF_CHARS` 擠掉程式碼的問題（`is_doc_path` 前移至 `diff_utils.py`，保留 `prompts/*.md`）。

## PR-E（PR #11）— FinOps 靜態 Dashboard（S3 + CloudFront OAC + React 19 零 `useEffect`）
- [x] [backend/dashboard.py](backend/dashboard.py)：彙整近 30 天 DynamoDB `FINOPS#` 輸出 `dashboard.json`（含 **fail-closed Private Repo 脫敏**、`LastEvaluatedKey` 分頁迴圈、best-effort `try/except`）。
- [x] [backend/template.yaml](backend/template.yaml)：私有 `DashboardBucket`、`DashboardOAC`（含 `${AWS::StackName}` 防同帳號衝突）、`DashboardDistribution`（HTTPS、`PriceClass_200`）與最小權限 IAM。
- [x] [frontend/index.html](frontend/index.html)：**React 19 + `htm` CDN**、原生 **`use(promise)` + `<Suspense>`**（**零 `useEffect`**）、純 SVG 趨勢圖、預設繁中可切換英文、本機自動降級真實 PR 數據。
- [x] [scripts/deploy_frontend.ps1](scripts/deploy_frontend.ps1) 獨立前端部署腳本。
- [x] 全數單元測試通過：**54 / 54 OK**（`sam validate` 通過）。
