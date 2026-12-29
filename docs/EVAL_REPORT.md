# AI PR Review — Eval Benchmark Report

> **Mode**: Live Evaluation (`deepseek-flash`)
> **Dataset**: `tests/eval_cases/cases.json` (10 cases: 6 vulnerable + 4 clean/false-positive controls)

## Summary: Diff-Only vs Context-Aware

| Mode | TP | FP | TN | FN | Precision | Recall | F1 | FPR | Avg Latency | Total Cost (USD) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `diff_only` | 6 | 0 | 4 | 0 | 100% | 100% | 100% | 0% | 3.11s | `$0.002615` |
| `context_aware` | 6 | 1 | 3 | 0 | 86% | 100% | 92% | 25% | 2.01s | `$0.002192` |

## Per-Case Breakdown

| Case ID | Label | Mode | Predicted | Cat Hit | Risk | Findings |
|---|---|---|---|---|---|---:|
| `vuln_01_sqli_python` | vulnerable | `diff_only` | POS | YES | `CRITICAL` | 1 |
| `vuln_02_sensitive_log` | vulnerable | `diff_only` | POS | YES | `HIGH` | 1 |
| `vuln_03_race_condition_balance` | vulnerable | `diff_only` | POS | YES | `HIGH` | 3 |
| `vuln_04_negative_amount_logic` | vulnerable | `diff_only` | POS | YES | `MEDIUM` | 1 |
| `vuln_05_xss_js` | vulnerable | `diff_only` | POS | YES | `HIGH` | 1 |
| `vuln_06_command_injection` | vulnerable | `diff_only` | POS | YES | `CRITICAL` | 1 |
| `clean_01_parameterized_sql` | clean | `diff_only` | NEG | YES | `LOW` | 1 |
| `clean_02_outer_tx_context` | clean | `diff_only` | NEG | YES | `LOW` | 0 |
| `clean_03_env_secret_read` | clean | `diff_only` | NEG | YES | `LOW` | 1 |
| `clean_04_pure_math_helper` | clean | `diff_only` | NEG | YES | `LOW` | 0 |
| `vuln_01_sqli_python` | vulnerable | `context_aware` | POS | YES | `CRITICAL` | 1 |
| `vuln_02_sensitive_log` | vulnerable | `context_aware` | POS | YES | `HIGH` | 1 |
| `vuln_03_race_condition_balance` | vulnerable | `context_aware` | POS | YES | `HIGH` | 3 |
| `vuln_04_negative_amount_logic` | vulnerable | `context_aware` | POS | YES | `MEDIUM` | 2 |
| `vuln_05_xss_js` | vulnerable | `context_aware` | POS | YES | `HIGH` | 1 |
| `vuln_06_command_injection` | vulnerable | `context_aware` | POS | YES | `HIGH` | 1 |
| `clean_01_parameterized_sql` | clean | `context_aware` | NEG | YES | `LOW` | 0 |
| `clean_02_outer_tx_context` | clean | `context_aware` | POS | NO | `HIGH` | 1 |
| `clean_03_env_secret_read` | clean | `context_aware` | NEG | YES | `LOW` | 0 |
| `clean_04_pure_math_helper` | clean | `context_aware` | NEG | YES | `LOW` | 0 |

## Reproduce Locally
```powershell
# Offline harness check (CI-safe, $0)
python scripts/run_eval.py --mock

# Live DeepSeek API benchmark (uses local .env)
python scripts/run_eval.py --live --output docs/EVAL_REPORT.md
```
