# DONE — 已完成項目

## Stage 1（MVP — 已完成並本機驗證）
- [x] 建立精簡版 [AGENTS.md](AGENTS.md)（28 行，嚴格 `< 60` 行；含禁止讀取 `.env` 硬規則與 5 階段 Gate）。
- [x] 建立 GitHub Actions workflow [.github/workflows/pr-review.yml](.github/workflows/pr-review.yml)：
  - `pull_request`（`opened`、`synchronize`）觸發、`concurrency` 取消舊 run。
  - `if:` 擋掉外部 Fork PR、`paths-ignore` 跳過純 `.md`/`.txt`/`docs/**` PR。
- [x] 實作解耦的核心引擎（`scripts/`）：
  - [scripts/diff_utils.py](scripts/diff_utils.py)：排除 lockfile / build / binary，並實作 `MAX_DIFF_CHARS` 安全截斷。
  - [scripts/prompt.py](scripts/prompt.py)：100% 靜態前綴 System Prompt（支援 Prefix Caching），已改為從 `prompts/default.md` 載入。
  - [scripts/pricing.py](scripts/pricing.py)：支援 DeepSeek Peak / Off-Peak 半價與 Cache Hit 成本估算。
  - [scripts/review_pr.py](scripts/review_pr.py)：OpenAI 相容 SDK（預設 `deepseek-flash`）、`load_dotenv()` 零依賴讀取本機 `.env`、密鑰遮罩、單一 `<!-- ai-pr-review -->` 留言原地更新、Observability 小結、`finish_reason=length` 截斷提示、`--fail-on-severity` 預留閘門。
- [x] 本機真實 DeepSeek API Dry-Run 驗證通過（[tests/fixtures/sample_vuln.diff](tests/fixtures/sample_vuln.diff)）：
  - 成功過濾 `package-lock.json`，精準抓出 6 項漏洞（硬編碼金鑰、SQLi、敏感 logging、非原子轉帳競態、未 commit/檢查 `rowcount`）。
  - 實測數據：`Input 920 (cache hit: 128)`、`Output 888`、`耗時 3.85s`、`預估成本 $0.001304 (peak)`。
- [x] 建立給其他 AI Agent 閱讀的指南 [docs/AGENT_PR_GUIDE.md](docs/AGENT_PR_GUIDE.md)。

## Stage 3 Core（已建置、驗證並部署至 AWS）
- [x] 將系統 Prompt 獨立成 [prompts/default.md](prompts/default.md)（方案 1：純文字檔版本控管）。
- [x] 建立雙 Lambda 非同步架構：
  - [backend/github_app.py](backend/github_app.py)：RS256 JWT 換取 Installation Token、抓取 PR Diff（支援 raw / escaped / base64 PEM）。
  - [backend/receiver.py](backend/receiver.py)：大小寫不敏感 Header、`X-Hub-Signature-256` HMAC 驗簽、攔截 Fork 與無關事件、`202` 非同步呼叫 Worker。
  - [backend/worker.py](backend/worker.py)：複用 `scripts/` 核心、略過純文件 PR、原地更新留言、密鑰遮罩。
- [x] 建立 [backend/template.yaml](backend/template.yaml)（AWS SAM、`ap-east-1`、`arm64`、`python3.13`、純 ZIP、Function URL、14 天 CloudWatch Logs、零 VPC/NAT/EC2/RDS）與 [.samignore](.samignore)。
- [x] 對齊根目錄 [requirements.txt](requirements.txt)（`openai`、`PyJWT`、`cryptography`）並新增人類手動部署腳本 [scripts/deploy_sam.ps1](scripts/deploy_sam.ps1)。
- [x] 通過全部單元測試（**21 / 21 OK**）、`sam validate` 與 `sam build`。
- [x] 建立 GitHub App（`Only on this account`、`All repositories`、最小權限 `Contents: Read-only` + `Pull requests: Read & write`）。
- [x] 成功部署 `ai-pr-review` stack 至 AWS `ap-east-1` 並完成 GitHub App Webhook URL 綁定。
- [x] 完成公開釋出前安全審查：補齊 `.gitignore` / `.samignore`（封鎖 `*.pem`、`*.key`、`.aws-sam/`、`.env`）。
