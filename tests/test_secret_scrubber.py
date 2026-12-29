"""Unit tests for pre-LLM secret scrubbing and sensitive file filtering."""

from __future__ import annotations

import unittest

from scripts.diff_utils import is_ignored_path
from scripts.secret_scrubber import REDACTED_PLACEHOLDER, scrub_secrets


class TestSecretScrubber(unittest.TestCase):
    def test_scrubs_xml_tags_and_attributes(self) -> None:
        diff = """
+  <connection>
+    <username>admin</username>
+    <password>SuperSecretP@ss123</password>
+    <apiKey>xml-api-key-value-99999</apiKey>
+    <auth clientSecret="my-xml-attr-secret-value" />
+  </connection>
"""
        res = scrub_secrets(diff)
        self.assertGreaterEqual(res.total_redactions, 3)
        self.assertNotIn("SuperSecretP@ss123", res.scrubbed_text)
        self.assertNotIn("xml-api-key-value-99999", res.scrubbed_text)
        self.assertNotIn("my-xml-attr-secret-value", res.scrubbed_text)
        self.assertIn("<username>admin</username>", res.scrubbed_text)
        self.assertIn(REDACTED_PLACEHOLDER, res.scrubbed_text)

    def test_scrubs_known_cloud_and_api_keys(self) -> None:
        fake_aws = "AKIA" + "1234567890ABCDEF"
        fake_gh = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3"
        fake_sk = "sk-" + "proj1234567890abcdef"
        fake_pem = "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA\n-----END RSA PRIVATE KEY-----"
        diff = f"+aws={fake_aws}\n+gh={fake_gh}\n+sk={fake_sk}\n+{fake_pem}\n"

        res = scrub_secrets(diff)
        self.assertNotIn(fake_aws, res.scrubbed_text)
        self.assertNotIn(fake_gh, res.scrubbed_text)
        self.assertNotIn(fake_sk, res.scrubbed_text)
        self.assertNotIn("MIIEowIBAAKCAQEA", res.scrubbed_text)
        self.assertIn("aws_access_key", res.rule_names)
        self.assertIn("github_token", res.rule_names)
        self.assertIn("private_key_block", res.rule_names)

    def test_scrubs_json_yaml_and_python_assignments(self) -> None:
        diff = (
            '+"db_password": "my_real_db_password_42"\n'
            '+API_KEY = "prod-key-abcdef-12345"\n'
        )
        res = scrub_secrets(diff)
        self.assertEqual(res.total_redactions, 2)
        self.assertNotIn("my_real_db_password_42", res.scrubbed_text)
        self.assertNotIn("prod-key-abcdef-12345", res.scrubbed_text)

    def test_preserves_clean_code(self) -> None:
        clean = (
            "+def add(a: int, b: int) -> int:\n"
            "+    return a + b\n"
            "+password = os.environ.get('DB_PASSWORD')\n"
        )
        res = scrub_secrets(clean)
        self.assertEqual(res.total_redactions, 0)
        self.assertEqual(res.scrubbed_text, clean)

    def test_sensitive_filenames_ignored_but_env_example_kept(self) -> None:
        self.assertTrue(is_ignored_path(".env"))
        self.assertTrue(is_ignored_path(".env.production"))
        self.assertTrue(is_ignored_path("config/credentials.xml"))
        self.assertTrue(is_ignored_path("keys/server.pem"))
        self.assertTrue(is_ignored_path("certs/keystore.jks"))
        self.assertFalse(is_ignored_path(".env.example"))


if __name__ == "__main__":
    unittest.main()
