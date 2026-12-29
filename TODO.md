# TODO — 待辦任務與 Enhancements Backlog

## 當前立即待辦
- [ ] 在 AWS Billing 確認/設定 **$1 USD 預算警報**。
- [ ] 若本機 `.env` 的 `MAX_DIFF_CHARS` 仍為舊值，更新為 **`48000`**（`MAX_OUTPUT_TOKENS=6000`）。
- [ ] 合併並部署最新 `main`（含 PR-E）：
  ```powershell
  git checkout main
  git pull origin main
  powershell -ExecutionPolicy Bypass -File scripts\deploy_sam.ps1
  powershell -ExecutionPolicy Bypass -File scripts\deploy_frontend.ps1
  ```
- [ ] 在本機執行真實 DeepSeek Eval 基準評測並提交報告：
  ```powershell
  python scripts/run_eval.py --live --output docs/EVAL_REPORT.md
  ```

## Enhancements Backlog（後續履歷強化項目）
- [x] **常見辦公文件過濾**（PR #2）
- [x] **Pre-LLM Secret Scrubber**（PR #3）
- [x] **DynamoDB 冪等去重 + 每日 50 次上限 + FinOps 紀錄 + Draft PR 過濾**（PR #5 / PR-A）
- [x] **大 PR 自動分段 Map-Reduce 審查（最多 6 批）**（PR #6 / PR-B）
- [x] **Context-Aware Review（Enclosing Function + 1 層 Caller）**（PR #8 / PR-C）
- [x] **Eval 基準測試集與 `run_eval.py` 框架**（PR #9 / PR-D）
- [x] **靜態 FinOps Dashboard（S3 + CloudFront OAC + React 19 零 `useEffect`）**（PR #11 / PR-E）
- [ ] **細節加固（Bot 在 PR #8 / #11 留下的 `LOW` / `MEDIUM` 建議）**：
  - `worker.py` 並行抓取 3 個上下文檔案（遇 `403`/`429` 短路）。
  - `github_app.py` `fetch_file_content` 解碼前補 `len(raw_b64)` 第二道大小上限檢查。
  - `receiver.py` 改為 `(repo or {}).get("private") is True` 防護 `repository: null`。
  - `template.yaml` `DashboardBucket` 補明確 `BucketEncryption` (AES256) 與 `VersioningConfiguration`。
  - `diff_utils.py` 將 `truncated_files` 拆分為 `partially_truncated`（有審前半）與 `omitted_files`（完全未審查）。
- [ ] **多模型 / 多供應商 API 支援（Multi-Provider LLM）**：補上原生非 OpenAI 相容供應商（Anthropic Claude / Google Gemini）、擴充 `pricing.py` 計費表與模型 fallback。
- [ ] **GitHub Checks API 原生整合**：把審查發現變成 PR Checks 分頁與 Files changed 行號上的原生紅/黃標註（Annotations）。
- [ ] **`.ai-review.yml` 多場景 Profile**：支援依 Repo 切換語言、`ignore_paths`、`fail_on_severity`，以及 `prompts/novel.md` 小說校對模式。
- [ ] **Inline 逐行留言 & Suggested Changes**：在 PR Files changed 對應行數直接貼 `` ```suggestion ``。
- [ ] **互動指令（`/review`、`/ask`、`/describe`）**：訂閱 `issue_comment` 事件，參考 `PR-Agent` 指令路由設計。
- [ ] **開發者回饋閉環（👍 / 👎 誤報追蹤）**：統計對 Bot 留言按讚/倒讚比例，作為迭代 `prompts/default.md` 的量化依據。
- [ ] **選擇性短重試（Transient Retry）**：僅針對 `429` / `502` / `503` 做 1 次退避重試（維持不重試 read timeout）。
- [ ] **Stage 2 Quality Gate 選項**：驗證準確率後，視需要對重要 Repo 啟用 `--fail-on-severity CRITICAL`。
