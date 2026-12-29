# TODO — 待辦任務與 Enhancements Backlog

## 當前立即待辦（收尾）
- [x] 將根目錄的 `*.private-key.pem` 移出專案資料夾。
- [x] 初始化 Git 並推上 Public GitHub Repo（確認無 `.env`、`*.pem`、`.aws-sam/`）。
- [x] 開啟 PR #1（漏洞）與 PR #2（正常改動）驗證 GitHub App 自動留言與 AWS Lambda 串接。
- [x] 啟用 `main` 分支 Ruleset（`Restrict deletions` + `Block force pushes`）。
- [x] 新增獨立 CI workflow（`.github/workflows/ci.yml`）自動執行單元測試。
- [x] 在 `backend/template.yaml` 加入 Worker 韌性護欄（`MaximumRetryAttempts: 0` 防重試燒錢 + 可選 `WorkerReservedConcurrency`）。
- [ ] 手動重新部署 AWS Lambda（`scripts\deploy_sam.ps1`）以同步 Secret Scrubber、辦公文件過濾與排版修正。
- [ ] 在 AWS Billing 確認/設定 **$1 USD 預算警報**。

## Enhancements Backlog（後續履歷強化項目）
- [x] **常見辦公文件過濾**：`diff_utils.py` 排除 `.doc/.docx/.xls/.xlsx/.xlsm/.ppt/.pptx/.odt/.ods/.odp/.rtf`（與 `.pdf`）。
- [x] **Pre-LLM Secret Scrubber（Hybrid 靜態掃描）**：送往 LLM 前自動遮罩 XML 標籤/屬性、JSON/YAML/程式碼憑證與常見雲端金鑰（`AKIA`/`ghp_`/`sk-`/PEM），並排除敏感檔名（`.env*`、`credentials.xml`、`*.pem` 等）。
- [ ] **DynamoDB 冪等去重 + 每日呼叫上限 + FinOps 紀錄**：以 `repo#pr#head_sha` 做 `attribute_not_exists` 去重、實作每日 LLM 呼叫次數/預算上限（Atomic Counter），並記錄每次 tokens / cache hit / latency / cost_usd / risk_level。
- [ ] **Eval 基準測試集**：準備 10–15 份已知漏洞 + 乾淨程式碼對照 diff，寫評估腳本量化 Precision / Recall / False Positive Rate。
- [ ] **靜態前端 Dashboard**：仿 `fc proclub scout` 模式（S3 + CloudFront + Tailwind/Chart.js）視覺化各 Repo 審查紀錄、成本與風險趨勢。
- [ ] **多模型 / 多供應商 API 支援（Multi-Provider LLM）**：現已支援所有 OpenAI 相容端點（`LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL`）；後續補上原生非 OpenAI 相容供應商（如 Anthropic Claude、Google Gemini）、擴充 `pricing.py` 計費表與模型 fallback / 按 Repo 切換模型。
- [ ] **GitHub Checks API 原生整合**：把審查發現變成 PR Checks 分頁與 Files changed 行號上的原生紅/黃標註（Annotations）。
- [x] **上下文感知補全（Context-Aware Review）**：`scripts/context_extractor.py` 支援 Python (`ast`) + 通用大括號語言（JS/TS/Java/Rust/Go/C#）抽取 Enclosing Function + 1 層同檔 Caller（上限 4,000 chars，送出前同樣經過 Secret Scrubber）。
- [x] **大 PR 自動分段 Map-Reduce 審查（Chunked Review）**：一般 PR 維持單次呼叫；大 PR 按檔案邊界自動分批並行呼叫（受惠於 Prefix Caching），合併去重並取 Top 8 嚴重發現。
- [ ] **`.ai-review.yml` 多場景 Profile**：支援依 Repo 切換語言、`ignore_paths`、`fail_on_severity`，以及 `prompts/novel.md` 小說校對模式。
- [ ] **Inline 逐行留言 & Suggested Changes**：在 PR Files changed 對應行數直接貼 `` ```suggestion ``。
- [ ] **互動指令（`/review`、`/ask`、`/describe`）**：訂閱 `issue_comment` 事件，參考 `PR-Agent` 指令路由設計。
- [ ] **開發者回饋閉環（👍 / 👎 誤報追蹤）**：統計對 Bot 留言按讚/倒讚比例，作為迭代 `prompts/default.md` 的量化依據。
- [ ] **Stage 2 Quality Gate 選項**：驗證準確率後，視需要對重要 Repo 啟用 `--fail-on-severity CRITICAL`。
