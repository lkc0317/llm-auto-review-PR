# DONE — 已完成項目

## Stage 1（MVP — 已完成並本機驗證）
- [x] 建立精簡版 [AGENTS.md](AGENTS.md)（28 行，嚴格 `< 60` 行；含禁止讀取 `.env` 硬規則與 5 階段 Gate）。
- [x] 建立 GitHub Actions workflow [.github/workflows/pr-review.yml](.github/workflows/pr-review.yml)（`pull_request` `opened`/`synchronize`、`concurrency` 取消舊 run、擋 Fork、`paths-ignore` 跳過純 `.md`/`.txt`/`docs/**`）。
- [x] 實作解耦的核心引擎（`scripts/`）：
  - [scripts/diff_utils.py](scripts/diff_utils.py)：排除 lockfile、build、binary、常見辦公文件（`.pdf/.doc*/.xls*/.ppt*`）與敏感檔（`.env*`、`credentials.xml`、`*.pem` 等），並實作 `MAX_DIFF_CHARS=32000` 截斷。
  - [scripts/secret_scrubber.py](scripts/secret_scrubber.py)：Pre-LLM 確定性憑證掃描與脫敏（XML 標籤/屬性、JSON/YAML/程式碼憑證、PEM 與雲端金鑰）。
  - [scripts/prompt.py](scripts/prompt.py)：100% 靜態前綴 System Prompt（從 [prompts/default.md](prompts/default.md) 載入）+ `<untrusted_code_context>` 不可信資料邊界。
  - [scripts/pricing.py](scripts/pricing.py)：DeepSeek Peak / Off-Peak 半價與 Cache Hit 成本估算。
  - [scripts/review_pr.py](scripts/review_pr.py)：OpenAI 相容 SDK（預設 `deepseek-flash`、`max_retries=0`）、`load_dotenv()` 零依賴讀取、密鑰遮罩、單一 `<!-- ai-pr-review -->` 留言原地更新、Observability 小結、`MAX_OUTPUT_TOKENS=6000`。
- [x] 建立給其他 AI Agent 閱讀的指南 [docs/AGENT_PR_GUIDE.md](docs/AGENT_PR_GUIDE.md)。

## Stage 3 Core（已建置、驗證並上線 AWS `ap-east-1`）
- [x] 雙 Lambda 非同步架構（[backend/receiver.py](backend/receiver.py)、[backend/worker.py](backend/worker.py)、[backend/github_app.py](backend/github_app.py)）與 AWS SAM [backend/template.yaml](backend/template.yaml)（`arm64`、`python3.13`、純 ZIP、Function URL、14 天 CloudWatch Logs、零 VPC/NAT/EC2/RDS）。
- [x] 獨立 CI workflow [.github/workflows/ci.yml](.github/workflows/ci.yml) + `main` 分支 Ruleset（`Restrict deletions` + `Block force pushes`）。
- [x] 升級履歷級 [README.md](README.md) 與公開釋出安全檢查（移出 `.pem`、封鎖 `.env*`/`*.pem`/`.aws-sam/`）。
- [x] PR #1（漏洞）與 PR #2（正常改動）真實線上驗證通過。

## PR-A（PR #5）— DynamoDB 冪等、日上限、FinOps 與 Draft PR 過濾
- [x] [backend/db.py](backend/db.py) 單表 DynamoDB（`PAY_PER_REQUEST`、分級 TTL、每筆 `< 1 KB`）：
  - `DEDUP#{repo}#{pr}` / `SHA#{head_sha}`（7 天 TTL）：防止 Webhook 重送重複扣費。
  - `RATE#{YYYY-MM-DD}` / `COUNTER`（30 天 TTL）：UTC 每日上限預設 **50 次**，超限更新 PR 固定提示並跳過 LLM。
  - `FINOPS#{YYYY-MM-DD}` / `PR#{repo}#{pr}#{sha}`（90 天 TTL）：記錄 model、tokens、cache hit、latency、cost、risk_level、redacted_secrets。
- [x] Draft PR 跳過審查並支援 **`ready_for_review`** 事件（省 Token 防連推洗頻）。
- [x] 調高 `MAX_OUTPUT_TOKENS=6000` 並限制最多 8 項高訊號發現，避免大 PR JSON 截斷。

## PR-B（PR #6 + PR #7）— 分級分段 Map-Reduce Review 與防重試護欄
- [x] [scripts/chunk_utils.py](scripts/chunk_utils.py)：小/中 PR（≤ 8,000 chars）單次呼叫；大 PR 按檔案邊界分批並行呼叫（上限 4 批、最多 3 併發），合併去重取 Top 8 並在 Observability 顯示 `Chunks: N`。
- [x] 修正 CI 零依賴測試 mock（`sys.modules` 注入假 `openai`）。
- [x] Worker `Timeout` 調高至 `120s`（`LLM_TIMEOUT_SECONDS=60`），並於 `review_pr.py` 關閉 SDK 靜默重試（`max_retries=0`）。

## PR-C（PR #8）— Context-Aware Review 與多輪 Dogfooding 加固
- [x] [scripts/context_extractor.py](scripts/context_extractor.py)（零依賴）：Python (`ast` 含 `@decorator`) + 大括號語言（JS/TS/Java/Rust/Go/C#）抽取 Enclosing Function + 1 層同檔 Caller（上限 4,000 chars）。
- [x] [backend/github_app.py](backend/github_app.py) 新增 `fetch_file_content`（最佳努力、`5s` timeout、`posixpath` 路徑穿越防禦、區分記錄 HTTP 錯誤狀態碼）。
- [x] 加強防 Prompt Injection（`<untrusted_code_context>` 邊界 + 系統規則聲明）與防幻覺紀律（不臆測未見函式），並將 `MAX_DIFF_CHARS` 調至 `32000` 銜接分段審查。
- [x] 修復自家 Bot 在 PR #8 抓出的 3 項真實問題：hunk 內 `+++`/`---` 行號偏移、`_BRACE_FUNC_RE` ReDoS 防護、Python `@decorator` 行歸屬（實測 Prefix Caching 命中 **90%**：`1,664 / 1,845` tokens！）。
- [x] 全數單元測試通過：**45 / 45 OK**。
