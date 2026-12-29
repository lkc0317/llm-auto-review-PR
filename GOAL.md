# GOAL — 最終產品願景

打造一個 **企業級、低成本、廠商無關（Vendor-agnostic）的自動化 AI PR 程式碼審查平台**，同時作為可量化、可展示架構思維的履歷代表作。

## 最終形態
1. **全帳號零侵入覆蓋**：透過自建 **GitHub App（`Only on this account` + `All repositories`）** 自動覆蓋帳號下所有 Public / Private（以及未來新建的）Repo，無需在每個專案重複放 YAML 或填 API Key。
2. **免費層 AWS Serverless 架構**：
   - `Receiver Lambda`（Function URL + HMAC-SHA256 驗簽 + 非同步 Invoke）避開 GitHub Webhook 10 秒超時限制。
   - `Worker Lambda`（`arm64`、`python3.12`、純 ZIP、零 VPC/NAT、CloudWatch Logs 14 天過期）。
3. **高品質與可觀測性（FinOps + Eval）**：
   - Prefix Caching 友善的靜態 Prompt（`prompts/default.md`），壓低 Token 成本。
   - 每個 PR 留言附帶 Observability 小結（Model、Tokens、Cache Hit、耗時、預估成本 USD）。
   - 具備可量化的 Eval 基準報告（Precision / Recall / False Positive Rate）。
   - 靜態 Web Dashboard 呈現各 Repo 審查紀錄、風險分佈與累計成本。
4. **安全與可配置**：
   - 永不執行外部 PR 程式碼，嚴格過濾外部 Fork 與純文件改動，金鑰不進程式碼與日誌。
   - 支援 `.ai-review.yml` 依 Repo 切換語言與 Prompt Profile（如程式碼審查 vs `novel` 小說校對）。
