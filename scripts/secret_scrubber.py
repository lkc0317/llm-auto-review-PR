"""Pre-LLM deterministic secret scanner and redactor (zero external dependencies).

Scrubs likely credentials (API keys, private keys, XML/JSON/YAML/code secrets)
BEFORE diff text is sent to any external LLM provider.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re

REDACTED_PLACEHOLDER = "***REDACTED_BY_SCANNER***"


@dataclass(frozen=True)
class SecretFinding:
    rule: str
    count: int


@dataclass
class ScrubResult:
    scrubbed_text: str
    findings: list[SecretFinding] = field(default_factory=list)
    total_redactions: int = 0

    @property
    def rule_names(self) -> list[str]:
        return [f.rule for f in self.findings]


_SECRET_KEY_PATTERN = (
    r"(?:password|passwd|pwd|secret|client_?secret|api_?secret|api_?key|access_?token|"
    r"auth_?token|private_?key|connection_?string|db_?password|smtp_?password)"
)

# Ordered from most specific (multi-line blocks / known prefixes) to generic assignments.
_COMPILED_RULES: list[tuple[str, re.Pattern[str], str]] = [
    (
        "private_key_block",
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
            re.MULTILINE,
        ),
        REDACTED_PLACEHOLDER,
    ),
    (
        "aws_access_key",
        re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
        REDACTED_PLACEHOLDER,
    ),
    (
        "github_token",
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
        REDACTED_PLACEHOLDER,
    ),
    (
        "google_api_key",
        re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"),
        REDACTED_PLACEHOLDER,
    ),
    (
        "slack_token",
        re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
        REDACTED_PLACEHOLDER,
    ),
    (
        "prefixed_api_key",
        re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
        REDACTED_PLACEHOLDER,
    ),
    (
        "xml_tag_secret",
        re.compile(
            rf"(<{_SECRET_KEY_PATTERN}\b[^>]*>)\s*(?!{re.escape(REDACTED_PLACEHOLDER)})([^<\r\n]{{3,}})\s*(</{_SECRET_KEY_PATTERN}>)",
            re.IGNORECASE,
        ),
        rf"\1{REDACTED_PLACEHOLDER}\3",
    ),
    (
        "xml_attr_secret",
        re.compile(
            rf"(\b{_SECRET_KEY_PATTERN}\s*=\s*[\"'])(?!{re.escape(REDACTED_PLACEHOLDER)})([^\"'\r\n]{{4,}})([\"'])",
            re.IGNORECASE,
        ),
        rf"\1{REDACTED_PLACEHOLDER}\3",
    ),
    (
        "kv_quoted_secret",
        re.compile(
            rf"([\"']?[A-Za-z0-9_]*{_SECRET_KEY_PATTERN}\b[\"']?\s*[:=]\s*[\"'])(?!{re.escape(REDACTED_PLACEHOLDER)})([^\"'\r\n]{{4,}})([\"'])",
            re.IGNORECASE,
        ),
        rf"\1{REDACTED_PLACEHOLDER}\3",
    ),
]


def _is_already_redacted(text: str) -> bool:
    return REDACTED_PLACEHOLDER in text


def scrub_secrets(text: str) -> ScrubResult:
    """Redact likely hardcoded credentials in diff text before calling an LLM."""
    if not text:
        return ScrubResult(scrubbed_text=text)

    current = text
    findings: list[SecretFinding] = []
    total = 0

    for rule_name, pattern, replacement in _COMPILED_RULES:
        new_text, count = pattern.subn(replacement, current)
        if count > 0:
            findings.append(SecretFinding(rule=rule_name, count=count))
            total += count
            current = new_text

    return ScrubResult(scrubbed_text=current, findings=findings, total_redactions=total)
