# TODO — 待辦任務與 Enhancements Backlog

## 當前立即待辦
- [ ] 在 AWS Billing 確認/設定 **$1 USD 預算警報**。
- [ ] 確認已將最新 `main`（含 PR-A/B/C）透過 `scripts\deploy_sam.ps1` 部署至 `ap-east-1`（並確認本機 `.env` 的 `MAX_DIFF_CHARS=32000`、`MAX_OUTPUT_TOKENS=6000`）。

## 下一階段核心計畫（PR-D）
- [x] **PR-D（`feat/eval-benchmark`）Eval 基準測試集**：10 份案例（6 漏洞 + 4 乾淨易誤報對照組）+ `scripts/run_eval.py`（支援 `--mock` / `--live`）+ [docs/EVAL_REPORT.md](docs/EVAL_REPORT.md)。
- [ ] 在本機執行一次 `python scripts/run_eval.py --live --output docs/EVAL_REPORT.md` 產生真實 DeepSeek 基準數據。

## Enhancements Backlog（後續履歷強化項目）
- [x] **常見辦公文件過濾**（PR #2）：`diff_utils.py` 排除 `.doc/.docx/.xls/.xlsx/.xlsm/.ppt/.pptx/.odt/.ods/.odp/.rtf`（與 `.pdf`）。
- [x] **Pre-LLM Secret Scrubber（Hybrid 靜態掃描）**（PR #3）：送往 LLM 前自動遮罩 XML/JSON/YAML/程式碼憑證與雲端金鑰。
- [x] **DynamoDB 冪等去重 + 每日 50 次上限 + FinOps 紀錄**（PR #5 / PR-A）。
- [x] **大 PR 自動分段 Map-Reduce 審查**（PR #6 / PR-B）。
- [x] **上下文感知補全（Context-Aware Review）**（PR #8 / PR-C）。
- [ ] **PR-C 小細節收尾（Bot 在 PR #8 留下的 2 個 `LOW` 建議）**：`worker.py` 並行抓 3 個檔案（遇 403/429 短路）、`fetch_file_content` 補 `len(raw_b64)` 第二道大小檢查。
- [x] **靜態前端 Dashboard**（PR-E）：仿 `fc proclub scout` 模式（私有 S3 + CloudFront OAC + React 19 零 `useEffect` + SVG 圖表），預設繁體中文可切換英文，自動脫敏 Private Repo。
- [ ] **多模型 / 多供應商 API 支援（Multi-Provider LLM）**：補上原生非 OpenAI 相容供應商（Anthropic Claude / Google Gemini）、擴充 `pricing.py` 計費表與模型 fallback。
- [ ] **GitHub Checks API 原生整合**：把審查發現變成 PR Checks 分頁與 Files changed 行號上的原生紅/黃標註（Annotations）。
- [ ] **`.ai-review.yml` 多場景 Profile**：支援依 Repo 切換語言、`ignore_paths`、`fail_on_severity`，以及 `prompts/novel.md` 小說校對模式。
- [ ] **Inline 逐行留言 & Suggested Changes**：在 PR Files changed 對應行數直接貼 `` ```suggestion ``。
- [ ] **互動指令（`/review`、`/ask`、`/describe`）**：訂閱 `issue_comment` 事件，參考 `PR-Agent` 指令路由設計。
- [ ] **開發者回饋閉環（👍 / 👎 誤報追蹤）**：統計對 Bot 留言按讚/倒讚比例，作為迭代 `prompts/default.md` 的量化依據。
- [ ] **選擇性短重試（Transient Retry）**：僅針對 `429` / `502` / `503` 做 1 次退避重試（維持不重試 read timeout）。
- [ ] **Stage 2 Quality Gate 選項**：驗證準確率後，視需要對重要 Repo 啟用 `--fail-on-severity CRITICAL`。
