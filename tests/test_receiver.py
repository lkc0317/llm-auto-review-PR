"""Unit tests for Receiver Lambda signature verification and event filtering."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import unittest
from unittest.mock import MagicMock, patch

from backend.github_app import normalize_private_key
from backend.receiver import extract_review_job, handler, verify_github_signature


def _sign(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


class TestReceiver(unittest.TestCase):
    def setUp(self) -> None:
        self._secret = "test-webhook-secret"
        os.environ["GITHUB_WEBHOOK_SECRET"] = self._secret
        os.environ["WORKER_FUNCTION_NAME"] = "ai-pr-review-worker"

    def tearDown(self) -> None:
        os.environ.pop("GITHUB_WEBHOOK_SECRET", None)
        os.environ.pop("WORKER_FUNCTION_NAME", None)

    def test_verify_signature_valid_and_invalid(self) -> None:
        body = b'{"action":"opened"}'
        self.assertTrue(verify_github_signature(body, _sign(body, self._secret), self._secret))
        self.assertFalse(verify_github_signature(body, "sha256=deadbeef", self._secret))
        self.assertFalse(verify_github_signature(body, "", self._secret))

    def test_extract_job_skips_fork_and_irrelevant_actions(self) -> None:
        base_payload = {
            "action": "opened",
            "repository": {"full_name": "me/demo"},
            "installation": {"id": 99},
            "pull_request": {
                "number": 7,
                "head": {"sha": "abc123", "repo": {"full_name": "stranger/demo", "fork": True}},
            },
        }
        job, reason = extract_review_job(base_payload, "pull_request")
        self.assertIsNone(job)
        self.assertEqual(reason, "skipped_fork_pr")

        base_payload["action"] = "closed"
        base_payload["pull_request"]["head"]["repo"] = {"full_name": "me/demo", "fork": False}
        job, reason = extract_review_job(base_payload, "pull_request")
        self.assertIsNone(job)
        self.assertEqual(reason, "ignored_action:closed")

        # Draft PR should be skipped to save tokens during repeated pushes
        base_payload["action"] = "synchronize"
        base_payload["pull_request"]["draft"] = True
        job, reason = extract_review_job(base_payload, "pull_request")
        self.assertIsNone(job)
        self.assertEqual(reason, "skipped_draft_pr")

        # Clicking "Ready for review" triggers review once
        base_payload["action"] = "ready_for_review"
        base_payload["pull_request"]["draft"] = False
        job, reason = extract_review_job(base_payload, "pull_request")
        self.assertIsNotNone(job)
        self.assertEqual(reason, "accepted")

    def test_handler_mixed_case_headers_and_async_invoke(self) -> None:
        payload = {
            "action": "synchronize",
            "repository": {"full_name": "me/demo"},
            "installation": {"id": 42},
            "pull_request": {
                "number": 12,
                "head": {"sha": "deadbeef", "repo": {"full_name": "me/demo", "fork": False}},
            },
        }
        raw = json.dumps(payload).encode("utf-8")
        event = {
            "headers": {
                "X-Hub-Signature-256": _sign(raw, self._secret),
                "X-GitHub-Event": "pull_request",
            },
            "body": base64.b64encode(raw).decode("utf-8"),
            "isBase64Encoded": True,
        }
        fake_lambda = MagicMock()
        with patch("backend.receiver._get_lambda_client", return_value=fake_lambda):
            resp = handler(event, None)

        self.assertEqual(resp["statusCode"], 202)
        fake_lambda.invoke.assert_called_once()
        kwargs = fake_lambda.invoke.call_args.kwargs
        self.assertEqual(kwargs["InvocationType"], "Event")
        self.assertEqual(kwargs["FunctionName"], "ai-pr-review-worker")

    def test_handler_rejects_bad_signature(self) -> None:
        event = {
            "headers": {"x-hub-signature-256": "sha256=wrong", "x-github-event": "pull_request"},
            "body": "{}",
            "isBase64Encoded": False,
        }
        resp = handler(event, None)
        self.assertEqual(resp["statusCode"], 401)

    def test_handler_ping_returns_200(self) -> None:
        raw = b'{"zen":"keep it simple"}'
        event = {
            "headers": {"X-Hub-Signature-256": _sign(raw, self._secret), "X-GitHub-Event": "ping"},
            "body": raw.decode("utf-8"),
        }
        resp = handler(event, None)
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(json.loads(resp["body"])["reason"], "pong")

    def test_normalize_private_key_base64(self) -> None:
        sample = "-----BEGIN RSA PRIVATE KEY-----\nabc\n-----END RSA PRIVATE KEY-----"
        b64 = base64.b64encode(sample.encode("utf-8")).decode("utf-8")
        self.assertEqual(normalize_private_key(b64), sample)


if __name__ == "__main__":
    unittest.main()
