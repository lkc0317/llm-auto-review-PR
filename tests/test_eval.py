"""Unit tests for the offline evaluation benchmark harness."""

from __future__ import annotations

import unittest

from scripts.run_eval import load_eval_cases, render_report, run_evaluation, score_case, summarize_scores


class TestEvalHarness(unittest.TestCase):
    def test_cases_file_has_6_vuln_and_4_clean(self) -> None:
        cases = load_eval_cases()
        self.assertEqual(len(cases), 10)
        vuln = [c for c in cases if c["label"] == "vulnerable"]
        clean = [c for c in cases if c["label"] == "clean"]
        self.assertEqual(len(vuln), 6)
        self.assertEqual(len(clean), 4)

    def test_mock_evaluation_shows_context_reduces_fp(self) -> None:
        cases = load_eval_cases()
        summaries = run_evaluation(cases, live=False)
        by_mode = {s.mode: s for s in summaries}
        self.assertIn("diff_only", by_mode)
        self.assertIn("context_aware", by_mode)
        self.assertEqual(by_mode["diff_only"].recall, 1.0)
        self.assertEqual(by_mode["diff_only"].fp, 1)
        self.assertEqual(by_mode["context_aware"].fp, 0)
        self.assertEqual(by_mode["context_aware"].fpr, 0.0)

        report = render_report(summaries, is_mock=True, model="deepseek-flash")
        self.assertIn("Mock Harness Check", report)
        self.assertIn("diff_only", report)
        self.assertIn("context_aware", report)

    def test_score_case_checks_category_and_severity(self) -> None:
        case = {
            "id": "t1",
            "label": "vulnerable",
            "expected_categories": ["security"],
            "min_severity": "HIGH",
        }
        wrong_cat = {"risk_level": "HIGH", "findings": [{"severity": "HIGH", "category": "logic_bug"}]}
        sc = score_case(case, wrong_cat, mode="diff_only", latency_s=1.0, cost_usd=0.001)
        self.assertTrue(sc.predicted_positive)
        self.assertFalse(sc.category_hit)
        summary = summarize_scores("diff_only", [sc])
        self.assertEqual(summary.fn, 1)
        self.assertEqual(summary.tp, 0)


if __name__ == "__main__":
    unittest.main()
