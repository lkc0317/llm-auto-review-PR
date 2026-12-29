# TODO — 待辦任務與 Enhancements Backlog

## 當前立即待辦（公開釋出與端到端驗證）
- [x] 將根目錄的 `*.private-key.pem` 移出專案資料夾。
- [x] 初始化 Git 並推上 Public GitHub Repo（確認無 `.env`、`*.pem`、`.aws-sam/`）。
- [x] 開啟 PR #1 驗證 GitHub App 自動留言與 AWS Lambda 串接（成功抓出 5 項漏洞，`$0.000581`）。
- [ ] 在 AWS Billing 確認/設定 **$1 USD 預算警報**。

## Enhancements Backlog（後續履歷強化項目）
- [x] **常見辦公文件過濾**：`diff_utils.py` 排除 `.doc/.docx/.xls/.xlsx/.xlsm/.ppt/.pptx/.odt/.ods/.odp/.rtf`（與 `.pdf`）。
- [ ] **多模型 / 多供應商 API 支援（Multi-Provider LLM）**：現已支援所有 OpenAI 相容端點（`LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL`）；後續補上原生非 OpenAI 相容供應商（如 Anthropic Claude、Google Gemini）、擴充 `pricing.py` 計費表與模型 fallback / 按 Repo 切換模型。
- [ ] **Eval 基準測試集**：準備 10–15 份已知漏洞 + 乾淨程式碼對照 diff，寫評估腳本量化 Precision / Recall / False Positive Rate。
- [ ] **DynamoDB 冪等去重 & FinOps 成本紀錄**：以 `repo#pr#head_sha` 做 `attribute_not_exists` 去重（防 GitHub 重試燒錢），記錄每次 tokens / cache hit / latency / cost_usd / risk_level。
- [ ] **靜態前端 Dashboard**：仿 `fc proclub scout` 模式（S3 + CloudFront + Tailwind/Chart.js）視覺化各 Repo 審查紀錄、成本與風險趨勢。
- [ ] **Hybrid 靜態掃描**：進 LLM 前先用確定性正則規則（如 `sk_live_`、`AKIA...`、`ghp_...`）零成本攔截硬編碼密鑰。
- [ ] **`.ai-review.yml` 多場景 Profile**：支援依 Repo 切換語言、`ignore_paths`、`fail_on_severity`，以及 `prompts/novel.md` 小說校對模式。
- [ ] **Inline 逐行留言 & Suggested Changes**：在 PR Files changed 對應行數直接貼 `` ```suggestion ``。
- [ ] **互動指令（`/review`、`/ask`、`/describe`）**：訂閱 `issue_comment` 事件，參考 `PR-Agent` 指令路由設計。
- [ ] **Stage 2 Quality Gate 選項**：驗證準確率後，視需要對重要 Repo 啟用 `--fail-on-severity CRITICAL`。
