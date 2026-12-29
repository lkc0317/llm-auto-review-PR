"""Unit tests for size-tiered diff chunking and Map-Reduce review merging."""

from __future__ import annotations

import json
import sys
import types
import unittest
from unittest.mock import MagicMock, patch

from scripts.chunk_utils import merge_chunk_reviews, split_diff_into_chunks
from scripts.diff_utils import DiffResult
from scripts.review_pr import ReviewMetrics, call_llm, render_markdown


def _make_section(filename: str, body_len: int) -> str:
    body = "+" + ("x" * max(10, body_len)) + "\n"
    return f"diff --git a/{filename} b/{filename}\n--- a/{filename}\n+++ b/{filename}\n@@ -0,0 +1,1 @@\n{body}"


class TestChunking(unittest.TestCase):
    def test_small_diff_stays_single_chunk(self) -> None:
        diff = _make_section("a.py", 100) + _make_section("b.py", 100)
        chunks, dropped = split_diff_into_chunks(diff, chunk_chars=8000, max_chunks=4)
        self.assertEqual(len(chunks), 1)
        self.assertEqual(dropped, 0)

    def test_large_multi_file_diff_splits_on_file_boundaries(self) -> None:
        diff = _make_section("a.py", 400) + _make_section("b.py", 400) + _make_section("c.py", 400)
        chunks, dropped = split_diff_into_chunks(diff, chunk_chars=600, max_chunks=4)
        self.assertEqual(len(chunks), 3)
        self.assertEqual(dropped, 0)
        self.assertIn("a.py", chunks[0])
        self.assertIn("b.py", chunks[1])
        self.assertIn("c.py", chunks[2])

    def test_max_chunks_caps_count_and_reports_dropped(self) -> None:
        diff = "".join(_make_section(f"f{i}.py", 400) for i in range(6))
        chunks, dropped = split_diff_into_chunks(diff, chunk_chars=600, max_chunks=2)
        self.assertEqual(len(chunks), 2)
        self.assertEqual(dropped, 4)

    def test_merge_chunk_reviews_dedups_sorts_and_caps_at_8(self) -> None:
        dup = {"severity": "HIGH", "category": "security", "file": "a.py", "line": "10", "title": "SQLi"}
        reviews = [
            {
                "summary": "Chunk 1 summary.",
                "risk_level": "HIGH",
                "findings": [dup] + [
                    {"severity": "LOW", "category": "logic_bug", "file": f"f{i}.py", "line": "1", "title": f"L{i}"}
                    for i in range(6)
                ],
            },
            {
                "summary": "Chunk 2 summary.",
                "risk_level": "CRITICAL",
                "findings": [
                    dup,
                    {"severity": "CRITICAL", "category": "security", "file": "b.py", "line": "2", "title": "RCE"},
                    {"severity": "MEDIUM", "category": "logic_bug", "file": "c.py", "line": "3", "title": "Null"},
                ],
            },
        ]
        merged = merge_chunk_reviews(reviews, max_findings=8)
        self.assertEqual(merged["risk_level"], "CRITICAL")
        self.assertEqual(len(merged["findings"]), 8)
        self.assertEqual(merged["findings"][0]["title"], "RCE")
        self.assertEqual(merged["findings"][1]["title"], "SQLi")
        self.assertIn("Chunk 1 summary.", merged["summary"])
        self.assertIn("Chunk 2 summary.", merged["summary"])

    def test_call_llm_aggregates_metrics_across_chunks(self) -> None:
        diff_text = _make_section("a.py", 400) + _make_section("b.py", 400)
        diff_res = DiffResult(content=diff_text, included_files=["a.py", "b.py"])

        fake_resp = MagicMock()
        fake_resp.choices = [
            MagicMock(
                finish_reason="stop",
                message=MagicMock(
                    content=json.dumps(
                        {
                            "summary": "ok",
                            "risk_level": "MEDIUM",
                            "findings": [
                                {"severity": "MEDIUM", "category": "logic_bug", "file": "a.py", "line": "1", "title": "T"}
                            ],
                        }
                    )
                ),
            )
        ]
        fake_resp.usage = MagicMock(prompt_tokens=500, completion_tokens=100, prompt_cache_hit_tokens=200)

        fake_client = MagicMock()
        fake_client.chat.completions.create.return_value = fake_resp
        fake_openai = types.SimpleNamespace(OpenAI=MagicMock(return_value=fake_client))

        with patch.dict(sys.modules, {"openai": fake_openai}):
            merged, metrics = call_llm(
                diff_res,
                base_url="https://api.deepseek.com",
                api_key="test-key",
                model="deepseek-flash",
                language="zh-TW",
                max_tokens=6000,
                timeout_s=30,
                chunk_chars=600,
                max_chunks=4,
            )

        self.assertEqual(fake_client.chat.completions.create.call_count, 2)
        self.assertEqual(metrics.chunks, 2)
        self.assertEqual(metrics.input_tokens, 1000)
        self.assertEqual(metrics.cached_input_tokens, 400)
        self.assertEqual(metrics.output_tokens, 200)
        self.assertEqual(len(merged["findings"]), 1)  # deduplicated

        md = render_markdown(merged, metrics, diff_res, language="zh-TW")
        self.assertIn("`Chunks`: 2", md)


if __name__ == "__main__":
    unittest.main()
