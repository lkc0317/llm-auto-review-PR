"""Deterministic unit tests for Stage 1 AI PR Code Review."""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import tempfile
import unittest

from scripts.diff_utils import filter_and_truncate_diff, is_ignored_path
from scripts.pricing import estimate_cost_usd, is_deepseek_off_peak
from scripts.review_pr import (
    COMMENT_MARKER,
    ReviewMetrics,
    load_dotenv,
    parse_json_response,
    render_markdown,
    sanitize_text,
    should_fail_ci,
)

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_vuln.diff"


class TestDiffUtils(unittest.TestCase):
    def test_ignores_lockfiles_and_artifacts(self) -> None:
        self.assertTrue(is_ignored_path("package-lock.json"))
        self.assertTrue(is_ignored_path("frontend/pnpm-lock.yaml"))
        self.assertTrue(is_ignored_path("dist/bundle.js"))
        self.assertTrue(is_ignored_path("assets/logo.png"))
        self.assertTrue(is_ignored_path("reports/summary.xlsx"))
        self.assertTrue(is_ignored_path("docs/spec.docx"))
        self.assertTrue(is_ignored_path("slides/deck.pptx"))
        self.assertTrue(is_ignored_path("manual/guide.pdf"))
        self.assertFalse(is_ignored_path("app/payment_service.py"))

    def test_filters_sample_fixture_lockfile(self) -> None:
        raw_diff = FIXTURE_PATH.read_text(encoding="utf-8")
        result = filter_and_truncate_diff(raw_diff, max_chars=12000)
        self.assertIn("package-lock.json", result.skipped_files)
        self.assertEqual(result.included_files, ["app/payment_service.py"])
        self.assertEqual(result.truncated_files, [])
        self.assertIn("PAYMENT_API_SECRET", result.content)
        self.assertNotIn("noise-lockfile-should-be-skipped", result.content)

    def test_truncates_large_diff(self) -> None:
        raw_diff = FIXTURE_PATH.read_text(encoding="utf-8")
        result = filter_and_truncate_diff(raw_diff, max_chars=500)
        self.assertIn("app/payment_service.py", result.truncated_files)
        self.assertLessEqual(result.total_chars, 500)

    def test_docs_do_not_starve_code_budget_but_prompts_kept(self) -> None:
        giant_doc = "diff --git a/DONE.md b/DONE.md\n+++ b/DONE.md\n" + ("+doc line\n" * 300)
        prompt_md = "diff --git a/prompts/default.md b/prompts/default.md\n+++ b/prompts/default.md\n+rule\n"
        code_py = "diff --git a/scripts/run_eval.py b/scripts/run_eval.py\n+++ b/scripts/run_eval.py\n+x = 1\n"
        res = filter_and_truncate_diff(giant_doc + prompt_md + code_py, max_chars=500)
        self.assertIn("DONE.md", res.skipped_files)
        self.assertIn("prompts/default.md", res.included_files)
        self.assertIn("scripts/run_eval.py", res.included_files)
        self.assertEqual(res.truncated_files, [])


class TestPricing(unittest.TestCase):
    def test_deepseek_peak_vs_off_peak(self) -> None:
        # Monday 02:00 UTC -> Peak
        peak_time = datetime(2026, 12, 28, 2, 0, tzinfo=timezone.utc)
        self.assertFalse(is_deepseek_off_peak(peak_time))

        # Monday 12:00 UTC -> Off-Peak
        off_peak_time = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
        self.assertTrue(is_deepseek_off_peak(off_peak_time))

        peak_cost, peak_note = estimate_cost_usd(
            "deepseek-flash", input_tokens=1_000_000, output_tokens=1_000_000, cached_input_tokens=0, now_utc=peak_time
        )
        off_cost, off_note = estimate_cost_usd(
            "deepseek-flash", input_tokens=1_000_000, output_tokens=1_000_000, cached_input_tokens=0, now_utc=off_peak_time
        )
        self.assertEqual(peak_note, "peak")
        self.assertEqual(off_note, "off-peak -50%")
        self.assertAlmostEqual(peak_cost, 1.50, places=6)
        self.assertAlmostEqual(off_cost, 0.75, places=6)

    def test_cache_hit_reduces_cost(self) -> None:
        peak_time = datetime(2026, 12, 28, 2, 0, tzinfo=timezone.utc)
        no_cache, _ = estimate_cost_usd("deepseek-flash", 100_000, 10_000, 0, now_utc=peak_time)
        with_cache, _ = estimate_cost_usd("deepseek-flash", 100_000, 10_000, 80_000, now_utc=peak_time)
        self.assertLess(with_cache, no_cache)

    def test_unknown_model_returns_none(self) -> None:
        cost, note = estimate_cost_usd("my-local-vllm-model", 1000, 200)
        self.assertIsNone(cost)
        self.assertIn("unknown", note)


class TestReviewCore(unittest.TestCase):
    def test_sanitize_text_redacts_secrets(self) -> None:
        msg = "Auth failed for key sk-secret-123456 with token ghp_987654"
        redacted = sanitize_text(msg, ["sk-secret-123456", "ghp_987654"])
        self.assertNotIn("sk-secret-123456", redacted)
        self.assertNotIn("ghp_987654", redacted)
        self.assertIn("***REDACTED***", redacted)

    def test_parse_json_with_fences(self) -> None:
        raw = '```json\n{"summary": "ok", "risk_level": "LOW", "findings": []}\n```'
        parsed = parse_json_response(raw)
        self.assertEqual(parsed["risk_level"], "LOW")

    def test_render_markdown_contains_marker_and_observability(self) -> None:
        raw_diff = FIXTURE_PATH.read_text(encoding="utf-8")
        diff_res = filter_and_truncate_diff(raw_diff)
        review = {
            "summary": "發現 SQL 注入風險。",
            "risk_level": "CRITICAL",
            "findings": [
                {
                    "severity": "CRITICAL",
                    "category": "security",
                    "file": "app/payment_service.py",
                    "line": "10",
                    "title": "SQL Injection",
                    "description": "String interpolation in SQL query.",
                    "suggestion": "Use parameterized query.",
                }
            ],
        }
        metrics = ReviewMetrics(
            model="deepseek-flash",
            input_tokens=1200,
            cached_input_tokens=800,
            output_tokens=250,
            latency_s=1.45,
            cost_usd=0.000215,
            pricing_note="off-peak -50%",
        )
        md = render_markdown(review, metrics, diff_res, language="zh-TW")
        self.assertTrue(md.startswith(COMMENT_MARKER))
        self.assertIn("Observability", md)
        self.assertIn("deepseek-flash", md)
        self.assertIn("cache hit: 800", md)
        self.assertIn("package-lock.json", md)

    def test_load_dotenv_does_not_override_existing_env(self) -> None:
        key_new = "_TEST_AI_REVIEW_DOTENV_NEW"
        key_existing = "_TEST_AI_REVIEW_DOTENV_EXISTING"
        os.environ.pop(key_new, None)
        os.environ[key_existing] = "from-os"
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False, suffix=".env") as tmp:
                tmp.write(f'# comment line\n{key_new}="loaded-value"\n{key_existing}=from-file\n')
                tmp_path = Path(tmp.name)
            try:
                load_dotenv(tmp_path)
                self.assertEqual(os.environ.get(key_new), "loaded-value")
                self.assertEqual(os.environ.get(key_existing), "from-os")
            finally:
                tmp_path.unlink(missing_ok=True)
        finally:
            os.environ.pop(key_new, None)
            os.environ.pop(key_existing, None)

    def test_should_fail_ci_gate(self) -> None:
        findings = [{"severity": "HIGH"}]
        self.assertFalse(should_fail_ci(findings, None))
        self.assertFalse(should_fail_ci(findings, "CRITICAL"))
        self.assertTrue(should_fail_ci(findings, "HIGH"))
        self.assertTrue(should_fail_ci(findings, "MEDIUM"))


if __name__ == "__main__":
    unittest.main()
