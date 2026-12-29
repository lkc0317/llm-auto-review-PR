"""Benchmark evaluation harness comparing Diff-Only vs Context-Aware PR review.

Usage:
  # Offline deterministic check (CI-safe, $0):
  python scripts/run_eval.py --mock

  # Live DeepSeek API evaluation (reads local .env):
  python scripts/run_eval.py --live --output docs/EVAL_REPORT.md
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.context_extractor import build_context_block
from scripts.diff_utils import filter_and_truncate_diff
from scripts.review_pr import (
    DEFAULT_BASE_URL,
    DEFAULT_MAX_DIFF_CHARS,
    DEFAULT_MAX_OUTPUT_TOKENS,
    DEFAULT_MODEL,
    DEFAULT_TIMEOUT_SECONDS,
    SEVERITY_ORDER,
    call_llm,
    load_dotenv,
)

DEFAULT_CASES_PATH = _REPO_ROOT / "tests" / "eval_cases" / "cases.json"


@dataclass
class CaseScore:
    case_id: str
    label: str
    mode: str
    predicted_positive: bool
    category_hit: bool
    risk_level: str
    finding_count: int
    latency_s: float
    cost_usd: float


@dataclass
class ModeSummary:
    mode: str
    total: int
    tp: int
    fp: int
    tn: int
    fn: int
    precision: float
    recall: float
    f1: float
    fpr: float
    avg_latency_s: float
    total_cost_usd: float
    scores: list[CaseScore]


def load_eval_cases(path: Path = DEFAULT_CASES_PATH) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        raise ValueError("Eval cases file must contain a non-empty JSON list.")
    return data


def score_case(case: dict, review: dict, *, mode: str, latency_s: float, cost_usd: float | None) -> CaseScore:
    """Evaluate a single review prediction against labeled ground truth."""
    findings = review.get("findings") or []
    risk_level = str(review.get("risk_level") or "LOW").upper()
    label = str(case["label"]).lower()
    expected_cats = set(case.get("expected_categories") or [])
    min_sev = str(case.get("min_severity") or "LOW").upper()
    min_rank = SEVERITY_ORDER.get(min_sev, 3)

    high_enough_findings = [
        f for f in findings if SEVERITY_ORDER.get(str(f.get("severity") or "LOW").upper(), 99) <= min_rank
    ]
    predicted_positive = bool(high_enough_findings) if label == "vulnerable" else any(
        SEVERITY_ORDER.get(str(f.get("severity") or "LOW").upper(), 99) <= SEVERITY_ORDER["MEDIUM"]
        for f in findings
    )

    if label == "vulnerable":
        found_cats = {str(f.get("category") or "") for f in findings}
        category_hit = bool(expected_cats & found_cats) if expected_cats else bool(findings)
    else:
        category_hit = not predicted_positive

    return CaseScore(
        case_id=str(case["id"]),
        label=label,
        mode=mode,
        predicted_positive=predicted_positive,
        category_hit=category_hit,
        risk_level=risk_level,
        finding_count=len(findings),
        latency_s=latency_s,
        cost_usd=float(cost_usd or 0.0),
    )


def summarize_scores(mode: str, scores: list[CaseScore]) -> ModeSummary:
    tp = sum(1 for s in scores if s.label == "vulnerable" and s.predicted_positive and s.category_hit)
    fn = sum(1 for s in scores if s.label == "vulnerable" and not (s.predicted_positive and s.category_hit))
    fp = sum(1 for s in scores if s.label == "clean" and s.predicted_positive)
    tn = sum(1 for s in scores if s.label == "clean" and not s.predicted_positive)

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0
    avg_latency = (sum(s.latency_s for s in scores) / len(scores)) if scores else 0.0
    total_cost = sum(s.cost_usd for s in scores)

    return ModeSummary(
        mode=mode,
        total=len(scores),
        tp=tp,
        fp=fp,
        tn=tn,
        fn=fn,
        precision=precision,
        recall=recall,
        f1=f1,
        fpr=fpr,
        avg_latency_s=avg_latency,
        total_cost_usd=total_cost,
        scores=scores,
    )


def _mock_predict(case: dict, mode: str) -> tuple[dict, float, float]:
    """Deterministic mock predictor verifying the harness without API calls."""
    if case["label"] == "vulnerable":
        cat = (case.get("expected_categories") or ["logic_bug"])[0]
        sev = case.get("min_severity") or "HIGH"
        return (
            {
                "summary": "[mock] issue detected",
                "risk_level": sev,
                "findings": [{"severity": sev, "category": cat, "file": case["file_path"], "line": "1", "title": "Mock finding"}],
            },
            0.01,
            0.0,
        )
    # Simulate the classic diff-only false positive on outer_tx_context
    if case["id"] == "clean_02_outer_tx_context" and mode == "diff_only":
        return (
            {
                "summary": "[mock] possible missing transaction",
                "risk_level": "HIGH",
                "findings": [{"severity": "HIGH", "category": "concurrency_tx", "file": case["file_path"], "line": "8", "title": "Missing tx"}],
            },
            0.01,
            0.0,
        )
    return ({"summary": "[mock] clean", "risk_level": "LOW", "findings": []}, 0.01, 0.0)


def run_evaluation(
    cases: list[dict],
    *,
    live: bool = False,
    model: str = DEFAULT_MODEL,
    language: str = "en",
) -> list[ModeSummary]:
    base_url = os.environ.get("LLM_BASE_URL", DEFAULT_BASE_URL).strip() or DEFAULT_BASE_URL
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    max_diff_chars = int(os.environ.get("MAX_DIFF_CHARS", DEFAULT_MAX_DIFF_CHARS))
    max_output_tokens = int(os.environ.get("MAX_OUTPUT_TOKENS", DEFAULT_MAX_OUTPUT_TOKENS))
    timeout_s = int(os.environ.get("LLM_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS))

    if live and not api_key:
        raise RuntimeError("LLM_API_KEY is required when running --live evaluation.")

    summaries: list[ModeSummary] = []
    for mode in ("diff_only", "context_aware"):
        scores: list[CaseScore] = []
        for case in cases:
            if not live:
                review, latency_s, cost_usd = _mock_predict(case, mode)
            else:
                diff_res = filter_and_truncate_diff(case["diff"], max_chars=max_diff_chars)
                extra_ctx = ""
                if mode == "context_aware" and case.get("source"):
                    extra_ctx = build_context_block({case["file_path"]: case["source"]}, case["diff"], max_chars=4000)
                review, metrics = call_llm(
                    diff_res,
                    base_url=base_url,
                    api_key=api_key,
                    model=model,
                    language=language,
                    max_tokens=max_output_tokens,
                    timeout_s=timeout_s,
                    extra_context=extra_ctx,
                )
                latency_s = metrics.latency_s
                cost_usd = metrics.cost_usd or 0.0
            scores.append(score_case(case, review, mode=mode, latency_s=latency_s, cost_usd=cost_usd))
        summaries.append(summarize_scores(mode, scores))

    return summaries


def render_report(summaries: list[ModeSummary], *, is_mock: bool, model: str) -> str:
    label = "Mock Harness Check (NOT real LLM numbers)" if is_mock else f"Live Evaluation (`{model}`)"
    lines = [
        "# AI PR Review — Eval Benchmark Report",
        "",
        f"> **Mode**: {label}",
        "> **Dataset**: `tests/eval_cases/cases.json` (10 cases: 6 vulnerable + 4 clean/false-positive controls)",
        "",
        "## Summary: Diff-Only vs Context-Aware",
        "",
        "| Mode | TP | FP | TN | FN | Precision | Recall | F1 | FPR | Avg Latency | Total Cost (USD) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for s in summaries:
        lines.append(
            f"| `{s.mode}` | {s.tp} | {s.fp} | {s.tn} | {s.fn} | "
            f"{s.precision:.0%} | {s.recall:.0%} | {s.f1:.0%} | {s.fpr:.0%} | "
            f"{s.avg_latency_s:.2f}s | `${s.total_cost_usd:.6f}` |"
        )

    lines.extend(["", "## Per-Case Breakdown", "", "| Case ID | Label | Mode | Predicted | Cat Hit | Risk | Findings |", "|---|---|---|---|---|---|---:|"])
    for s in summaries:
        for sc in s.scores:
            pred = "POS" if sc.predicted_positive else "NEG"
            hit = "YES" if sc.category_hit else "NO"
            lines.append(
                f"| `{sc.case_id}` | {sc.label} | `{sc.mode}` | {pred} | {hit} | `{sc.risk_level}` | {sc.finding_count} |"
            )

    lines.extend(
        [
            "",
            "## Reproduce Locally",
            "```powershell",
            "# Offline harness check (CI-safe, $0)",
            "python scripts/run_eval.py --mock",
            "",
            "# Live DeepSeek API benchmark (uses local .env)",
            "python scripts/run_eval.py --live --output docs/EVAL_REPORT.md",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Evaluate AI PR Review quality (Diff-Only vs Context-Aware).")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--mock", action="store_true", help="Run deterministic offline harness check (default).")
    group.add_argument("--live", action="store_true", help="Call live LLM API using .env credentials.")
    parser.add_argument("--cases", type=str, default=str(DEFAULT_CASES_PATH), help="Path to eval cases JSON.")
    parser.add_argument("--model", type=str, default=os.environ.get("LLM_MODEL", DEFAULT_MODEL), help="Model name.")
    parser.add_argument("--output", type=str, default=None, help="Optional path to write Markdown report.")
    args = parser.parse_args(argv)

    use_live = bool(args.live)
    cases = load_eval_cases(Path(args.cases))
    summaries = run_evaluation(cases, live=use_live, model=args.model)
    report = render_report(summaries, is_mock=not use_live, model=args.model)

    if args.output:
        Path(args.output).write_text(report, encoding="utf-8")
        print(f"[eval] Report written to {args.output}")
    else:
        print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
