"""Unit tests for DynamoDB idempotency, daily rate limiting, and FinOps recording."""

from __future__ import annotations

from datetime import datetime, timezone
import os
import unittest
from unittest.mock import MagicMock, patch

from backend.db import (
    DEDUP_TTL_SECONDS,
    FINOPS_TTL_SECONDS,
    RATE_TTL_SECONDS,
    check_and_increment_daily_limit,
    claim_review_dedup,
    record_finops,
)
from backend.worker import _render_daily_limit_message, handler as worker_handler


class ConditionalCheckFailedException(Exception):
    pass


class _FakeTable:
    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict] = {}

    def put_item(self, Item: dict, ConditionExpression: str | None = None) -> None:
        key = (Item["PK"], Item["SK"])
        if ConditionExpression == "attribute_not_exists(PK)" and key in self.items:
            raise ConditionalCheckFailedException("duplicate key")
        self.items[key] = dict(Item)

    def update_item(
        self,
        Key: dict,
        UpdateExpression: str,
        ConditionExpression: str,
        ExpressionAttributeNames: dict,
        ExpressionAttributeValues: dict,
        ReturnValues: str,
    ) -> dict:
        key = (Key["PK"], Key["SK"])
        current = self.items.get(key, {})
        count = int(current.get("count", 0))
        limit = int(ExpressionAttributeValues[":limit"])
        if count >= limit:
            raise ConditionalCheckFailedException("limit reached")
        new_count = count + 1
        self.items[key] = {"PK": Key["PK"], "SK": Key["SK"], "count": new_count, "ttl": ExpressionAttributeValues[":ttl"]}
        return {"Attributes": {"count": new_count}}


class TestDynamoDbStore(unittest.TestCase):
    def test_claim_review_dedup_prevents_duplicates(self) -> None:
        tbl = _FakeTable()
        self.assertTrue(claim_review_dedup("me/demo", 7, "abc123", table=tbl, now_ts=1000))
        self.assertFalse(claim_review_dedup("me/demo", 7, "abc123", table=tbl, now_ts=1005))
        # Different SHA for same PR is allowed
        self.assertTrue(claim_review_dedup("me/demo", 7, "def456", table=tbl, now_ts=1010))
        stored = tbl.items[("DEDUP#me/demo#7", "SHA#abc123")]
        self.assertEqual(stored["ttl"], 1000 + DEDUP_TTL_SECONDS)

    def test_daily_limit_allows_up_to_cap_then_blocks(self) -> None:
        tbl = _FakeTable()
        now = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)
        self.assertEqual(check_and_increment_daily_limit(2, table=tbl, now_utc=now, now_ts=2000), (True, 1))
        self.assertEqual(check_and_increment_daily_limit(2, table=tbl, now_utc=now, now_ts=2001), (True, 2))
        self.assertEqual(check_and_increment_daily_limit(2, table=tbl, now_utc=now, now_ts=2002), (False, 2))
        self.assertEqual(tbl.items[("RATE#2026-12-29", "COUNTER")]["ttl"], 2001 + RATE_TTL_SECONDS)

    def test_record_finops_writes_compact_item_with_90d_ttl(self) -> None:
        tbl = _FakeTable()
        now = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)
        ok = record_finops(
            repo="me/demo",
            pr_number=2,
            head_sha="deadbeef123456",
            model="deepseek-flash",
            input_tokens=809,
            cached_input_tokens=384,
            output_tokens=126,
            latency_s=3.66,
            cost_usd=0.000254,
            risk_level="LOW",
            finding_count=0,
            redacted_secrets=1,
            table=tbl,
            now_utc=now,
            now_ts=5000,
        )
        self.assertTrue(ok)
        item = tbl.items[("FINOPS#2026-12-29", "PR#me/demo#2#deadbeef1234")]
        self.assertEqual(item["ttl"], 5000 + FINOPS_TTL_SECONDS)
        self.assertEqual(item["cached_input_tokens"], 384)
        self.assertEqual(item["redacted_secrets"], 1)
        self.assertNotIn("diff", item)

    def test_daily_limit_message_language(self) -> None:
        zh_msg = _render_daily_limit_message(50, language="zh-TW")
        self.assertIn("<!-- ai-pr-review -->", zh_msg)
        self.assertIn("50", zh_msg)
        self.assertIn("上限", zh_msg)
        en_msg = _render_daily_limit_message(50, language="en")
        self.assertIn("limit reached (50/day)", en_msg)

    def test_worker_skips_duplicate_and_posts_fixed_message_on_limit(self) -> None:
        env = {
            "GITHUB_APP_ID": "123",
            "GITHUB_APP_PRIVATE_KEY": "fake-key",
            "LLM_API_KEY": "fake-llm",
            "DAILY_REVIEW_LIMIT": "50",
            "REVIEW_LANGUAGE": "zh-TW",
        }
        event = {"repo": "me/demo", "pr_number": 5, "installation_id": 9, "head_sha": "sha111"}
        sample_diff = "diff --git a/app.py b/app.py\n+x = 1\n"

        with patch.dict(os.environ, env, clear=False):
            with patch("backend.worker.claim_review_dedup", return_value=False), patch(
                "backend.worker.call_llm"
            ) as mock_llm:
                res = worker_handler(event, None)
            self.assertEqual(res["reason"], "duplicate_head_sha")
            mock_llm.assert_not_called()

            with patch("backend.worker.claim_review_dedup", return_value=True), patch(
                "backend.worker.get_installation_token", return_value="tok"
            ), patch("backend.worker.fetch_pr_diff", return_value=sample_diff), patch(
                "backend.worker.check_and_increment_daily_limit", return_value=(False, 50)
            ), patch("backend.worker.upsert_pr_comment", return_value="created:ok") as mock_comment, patch(
                "backend.worker.call_llm"
            ) as mock_llm:
                res2 = worker_handler(event, None)
            self.assertEqual(res2["reason"], "daily_limit_exceeded")
            mock_llm.assert_not_called()
            mock_comment.assert_called_once()
            self.assertIn("已達上限（50 次 / 日）", mock_comment.call_args.args[2])


if __name__ == "__main__":
    unittest.main()
