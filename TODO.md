# TODO — 待辦任務與 Enhancements Backlog

## 當前立即待辦（公開釋出與端到端驗證）
- [ ] **【安全必做】** 將根目錄的 `*.private-key.pem` 移出專案資料夾（避免誤加進 Git）。
- [ ] 初始化 Git 並推上 Public GitHub Repo（`git status` 確認無 `.env`、`*.pem`、`.aws-sam/`）。
- [ ] 在此 Repo（或測試 Repo）開第一個真實 PR，驗證 GitHub App 自動留言、Webhook `202` 與 push 新 commit 原地更新。
- [ ] 在 AWS Billing 確認/設定 **$1 USD 預算警報**。

## Enhancements Backlog（後續履歷強化項目）
- [ ] **Eval 基準測試集**：準備 10–15 份已知漏洞 + 乾淨程式碼對照 diff，寫評估腳本量化 Precision / Recall / False Positive Rate。
- [ ] **DynamoDB 冪等去重 & FinOps 成本紀錄**：以 `repo#pr#head_sha` 做 `attribute_not_exists` 去重（防 GitHub 重試燒錢），記錄每次 tokens / cache hit / latency / cost_usd / risk_level。
- [ ] **靜態前端 Dashboard**：仿 `fc proclub scout` 模式（S3 + CloudFront + Tailwind/Chart.js）視覺化各 Repo 審查紀錄、成本與風險趨勢。
- [ ] **Hybrid 靜態掃描**：進 LLM 前先用確定性正則規則（如 `sk_live_`、`AKIA...`、`ghp_...`）零成本攔截硬編碼密鑰。
- [ ] **`.ai-review.yml` 多場景 Profile**：支援依 Repo 切換語言、`ignore_paths`、`fail_on_severity`，以及 `prompts/novel.md` 小說校對模式。
- [ ] **Inline 逐行留言 & Suggested Changes**：在 PR Files changed 對應行數直接貼 `` ```suggestion ``。
- [ ] **互動指令（`/review`、`/ask`、`/describe`）**：訂閱 `issue_comment` 事件，參考 `PR-Agent` 指令路由設計。
- [ ] **Stage 2 Quality Gate 選項**：驗證準確率後，視需要對重要 Repo 啟用 `--fail-on-severity CRITICAL`。
