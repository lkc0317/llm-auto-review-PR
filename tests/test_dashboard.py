"""Unit tests for FinOps dashboard aggregation, privacy redaction, and frontend rules."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

from backend.dashboard import build_dashboard_payload, publish_dashboard_json

FRONTEND_PATH = Path(__file__).resolve().parent.parent / "frontend" / "index.html"


class TestDashboard(unittest.TestCase):
    def test_build_payload_redacts_private_repo_and_computes_kpis(self) -> None:
        items = [
            {
                "date_utc": "2026-12-29",
                "created_at": 100,
                "repo": "me/public-app",
                "is_private": False,
                "pr_number": Decimal(10),
                "model": "deepseek-flash",
                "risk_level": "MEDIUM",
                "finding_count": Decimal(1),
                "redacted_secrets": Decimal(2),
                "input_tokens": Decimal(1000),
                "cached_input_tokens": Decimal(600),
                "output_tokens": Decimal(200),
                "latency_s": Decimal("4.5"),
                "cost_usd": Decimal("0.000500"),
            },
            {
                "date_utc": "2026-12-29",
                "created_at": 200,
                "repo": "me/secret-client-repo",
                "is_private": True,
                "pr_number": Decimal(42),
                "model": "deepseek-flash",
                "risk_level": "CRITICAL",
                "finding_count": Decimal(3),
                "redacted_secrets": Decimal(0),
                "input_tokens": Decimal(1000),
                "cached_input_tokens": Decimal(400),
                "output_tokens": Decimal(300),
                "latency_s": Decimal("5.5"),
                "cost_usd": Decimal("0.001000"),
            },
        ]
        now = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
        payload = build_dashboard_payload(items, daily_used=7, daily_limit=50, now_utc=now)

        self.assertEqual(payload["daily_used"], 7)
        self.assertEqual(payload["daily_limit"], 50)
        self.assertEqual(payload["summary"]["total_reviews"], 2)
        self.assertAlmostEqual(payload["summary"]["total_cost_usd"], 0.0015, places=6)
        self.assertAlmostEqual(payload["summary"]["cache_hit_rate"], 0.5, places=4)
        self.assertAlmostEqual(payload["summary"]["avg_latency_s"], 5.0, places=2)
        self.assertEqual(payload["summary"]["total_secrets_scrubbed"], 2)
        self.assertEqual(payload["risk_counts"]["CRITICAL"], 1)
        self.assertEqual(payload["risk_counts"]["MEDIUM"], 1)

        # Private repo name & PR URL must never leak into public dashboard.json
        serialized = json.dumps(payload)
        self.assertNotIn("secret-client-repo", serialized)
        private_row = payload["reviews"][0]
        self.assertEqual(private_row["repo"], "private-repo")
        self.assertIsNone(private_row["pr_number"])
        self.assertEqual(private_row["pr_url"], "")

        public_row = payload["reviews"][1]
        self.assertEqual(public_row["repo"], "me/public-app")
        self.assertEqual(public_row["pr_url"], "https://github.com/me/public-app/pull/10")

    def test_publish_dashboard_json_uploads_with_cache_control(self) -> None:
        fake_s3 = MagicMock()
        with patch("backend.dashboard.query_recent_finops_items", return_value=[]):
            ok = publish_dashboard_json(
                table=MagicMock(),
                bucket_name="my-dash-bucket",
                daily_used=2,
                daily_limit=50,
                s3_client=fake_s3,
            )
        self.assertTrue(ok)
        fake_s3.put_object.assert_called_once()
        kwargs = fake_s3.put_object.call_args.kwargs
        self.assertEqual(kwargs["Bucket"], "my-dash-bucket")
        self.assertEqual(kwargs["Key"], "dashboard.json")
        self.assertEqual(kwargs["CacheControl"], "max-age=60")

    def test_frontend_has_zero_use_effect_and_react_19_use(self) -> None:
        html = FRONTEND_PATH.read_text(encoding="utf-8")
        self.assertNotIn("useEffect", html)
        self.assertIn("react@19", html)
        self.assertIn("Suspense", html)
        self.assertIn("use(dataPromise)", html)
        self.assertIn("private-repo", html)
        self.assertIn("zh-TW", html)

    def test_missing_is_private_fails_closed_to_redacted(self) -> None:
        items = [
            {
                "date_utc": "2026-12-29",
                "created_at": 1,
                "repo": "me/legacy-record",
                "pr_number": Decimal(5),
                "risk_level": "LOW",
            }
        ]
        payload = build_dashboard_payload(items)
        self.assertEqual(payload["reviews"][0]["repo"], "private-repo")
        self.assertEqual(payload["reviews"][0]["pr_url"], "")
        self.assertNotIn("legacy-record", json.dumps(payload))


if __name__ == "__main__":
    unittest.main()
