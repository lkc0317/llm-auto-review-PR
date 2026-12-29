"""Free-tier and security guardrail tests for backend/template.yaml."""

from __future__ import annotations

from pathlib import Path
import unittest

TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "backend" / "template.yaml"


class TestSamTemplate(unittest.TestCase):
    def setUp(self) -> None:
        self.content = TEMPLATE_PATH.read_text(encoding="utf-8")

    def test_no_paid_infrastructure_resources(self) -> None:
        for forbidden in (
            "AWS::EC2::VPC",
            "AWS::EC2::NatGateway",
            "AWS::EC2::Instance",
            "AWS::RDS::DBInstance",
            "VpcConfig:",
        ):
            self.assertNotIn(forbidden, self.content)

    def test_arm64_and_14_day_log_retention(self) -> None:
        self.assertIn("Architectures: [arm64]", self.content)
        self.assertEqual(self.content.count("RetentionInDays: 14"), 2)

    def test_secrets_are_no_echo(self) -> None:
        self.assertGreaterEqual(self.content.count("NoEcho: true"), 4)

    def test_function_url_and_async_invoke_policy(self) -> None:
        self.assertIn("FunctionUrlConfig:", self.content)
        self.assertIn("lambda:InvokeFunction", self.content)

    def test_dynamodb_free_tier_and_ttl(self) -> None:
        self.assertIn("AWS::DynamoDB::Table", self.content)
        self.assertIn("BillingMode: PAY_PER_REQUEST", self.content)
        self.assertIn("AttributeName: ttl", self.content)
        self.assertIn("DailyReviewLimit:", self.content)
        self.assertIn("dynamodb:UpdateItem", self.content)


if __name__ == "__main__":
    unittest.main()
