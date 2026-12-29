# GOAL — 最終產品願景

打造一個 **企業級、低成本、廠商無關（Vendor-agnostic）的自動化 AI PR 程式碼審查平台**，同時作為可量化、可展示架構思維的履歷代表作。

## 最終形態與達成狀態
1. **全帳號零侵入覆蓋** ✅：透過自建 **GitHub App（`Only on this account` + `All repositories`）** 自動覆蓋帳號下所有 Public / Private（以及未來新建的）Repo，無需在每個專案重複放 YAML 或填 API Key。
2. **免費層 AWS Serverless 架構** ✅：
   - `Receiver Lambda`（Function URL + HMAC-SHA256 驗簽 + Draft/Fork 過濾 + 非同步 Invoke）避開 GitHub Webhook 10 秒超時。
   - `Worker Lambda`（`arm64`、`python3.13`、純 ZIP、零 VPC/NAT、120s timeout、`MaximumRetryAttempts: 0`、14 天 CloudWatch Logs）。
   - `DynamoDB` 單表（`PAY_PER_REQUEST` + 分級 TTL）：冪等去重、UTC 每日 50 次上限、精簡 FinOps 紀錄。
   - `S3（私有）+ CloudFront OAC`：託管 React 19 零 `useEffect` FinOps Dashboard（Private Repo 採 fail-closed 脫敏）。
3. **高品質與可觀測性（FinOps + Eval）** 🟡：
   - ✅ Prefix Caching 靜態 Prompt（線上實測命中率達 **90%**）、分段 Map-Reduce（最多 6 批）、Context-Aware（Enclosing Function + 1 層 Caller）。
   - ✅ Eval 基準測試框架（10 份案例 + `scripts/run_eval.py`）；待本機跑 `--live` 寫入真實 DeepSeek 數據。
4. **安全與未來擴充** 🟡：
   - ✅ Pre-LLM Secret Scrubber（XML/JSON/YAML/雲端金鑰送出前自動遮罩）、`<untrusted_code_context>` Prompt Injection 隔離、永不執行外部 PR 程式碼。
   - ⏳ 未來可擴充：`.ai-review.yml` 多場景 Profile（含 `novel` 小說校對）、GitHub Checks API 原生標註、原生多供應商 LLM（Anthropic / Gemini）、`/review` & `/ask` 互動指令。
