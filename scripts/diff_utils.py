"""Git diff extraction, noise filtering, and token-safe truncation."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath
import re
import subprocess

IGNORED_FILENAMES = frozenset(
    {
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "bun.lockb",
        "bun.lock",
        "poetry.lock",
        "pipfile.lock",
        "uv.lock",
        "cargo.lock",
        "go.sum",
        "composer.lock",
        "gemfile.lock",
        "podfile.lock",
        "flake.lock",
        ".env",
        "credentials.xml",
        "secrets.xml",
        "secrets.json",
        "secrets.yaml",
        "secrets.yml",
    }
)

IGNORED_DIR_PARTS = frozenset(
    {
        "dist",
        "build",
        "out",
        ".next",
        ".nuxt",
        "node_modules",
        "vendor",
        "__pycache__",
        "coverage",
        ".venv",
        "venv",
        "target",
    }
)

IGNORED_SUFFIXES = (
    ".min.js",
    ".min.css",
    ".map",
    ".lock",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".svg",
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".xlsm",
    ".ppt",
    ".pptx",
    ".odt",
    ".ods",
    ".odp",
    ".rtf",
    ".zip",
    ".tar",
    ".gz",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".pyc",
    ".pyo",
    ".so",
    ".dll",
    ".exe",
    ".bin",
    ".pem",
    ".key",
    ".pfx",
    ".p12",
    ".jks",
    ".keystore",
)

_DIFF_HEADER_RE = re.compile(r"^diff --git a/(.+?) b/(.+)$")


@dataclass
class DiffResult:
    content: str
    included_files: list[str] = field(default_factory=list)
    skipped_files: list[str] = field(default_factory=list)
    truncated_files: list[str] = field(default_factory=list)
    original_chars: int = 0
    total_chars: int = 0


def is_doc_path(file_path: str) -> bool:
    """Return True for prose documentation files (excludes prompts/*.md)."""
    lower = file_path.replace("\\", "/").lstrip("/").lower()
    if lower.startswith("prompts/") or "/prompts/" in lower:
        return False
    return lower.endswith(".md") or lower.endswith(".txt") or lower.startswith("docs/") or "/docs/" in lower


def is_ignored_path(file_path: str) -> bool:
    """Return True if the file is a lockfile, build artifact, or binary asset."""
    normalized = file_path.replace("\\", "/").lstrip("/")
    lower = normalized.lower()
    posix = PurePosixPath(lower)

    if posix.name in IGNORED_FILENAMES:
        return True
    if posix.name.startswith(".env.") and posix.name != ".env.example":
        return True
    if any(part in IGNORED_DIR_PARTS for part in posix.parts[:-1]):
        return True
    if any(lower.endswith(suffix) for suffix in IGNORED_SUFFIXES):
        return True
    return False


def parse_diff_sections(raw_diff: str) -> list[tuple[str, str]]:
    """Split a unified git diff into (file_path, section_text) pairs."""
    if not raw_diff.strip():
        return []

    sections: list[tuple[str, str]] = []
    current_path: str | None = None
    current_lines: list[str] = []

    for line in raw_diff.splitlines(keepends=True):
        match = _DIFF_HEADER_RE.match(line.rstrip("\r\n"))
        if match:
            if current_path is not None:
                sections.append((current_path, "".join(current_lines)))
            current_path = match.group(2)
            current_lines = [line]
        else:
            if current_path is None:
                current_path = "unknown"
            current_lines.append(line)

    if current_path is not None and current_lines:
        sections.append((current_path, "".join(current_lines)))

    return sections


def _is_binary_section(section_text: str) -> bool:
    for line in section_text.splitlines():
        if line.startswith("@@"):
            return False
        if line == "GIT binary patch" or line.startswith("Binary files "):
            return True
    return False


def filter_and_truncate_diff(raw_diff: str, max_chars: int = 48000) -> DiffResult:
    """Filter noise files and enforce a hard character cap with explicit metadata."""
    sections = parse_diff_sections(raw_diff)
    included_chunks: list[str] = []
    included_files: list[str] = []
    skipped_files: list[str] = []
    truncated_files: list[str] = []

    remaining = max(0, max_chars)
    original_chars = len(raw_diff)

    for file_path, section in sections:
        if is_ignored_path(file_path) or is_doc_path(file_path) or _is_binary_section(section):
            skipped_files.append(file_path)
            continue

        if remaining <= 0:
            truncated_files.append(file_path)
            continue

        if len(section) <= remaining:
            included_chunks.append(section)
            included_files.append(file_path)
            remaining -= len(section)
        else:
            # Keep a useful prefix of the current file if enough budget remains
            marker = "\n... [diff truncated due to MAX_DIFF_CHARS limit] ...\n"
            if remaining > len(marker) + 300:
                slice_len = remaining - len(marker)
                included_chunks.append(section[:slice_len] + marker)
                included_files.append(file_path)
            truncated_files.append(file_path)
            remaining = 0

    content = "".join(included_chunks).strip()
    return DiffResult(
        content=content,
        included_files=included_files,
        skipped_files=skipped_files,
        truncated_files=truncated_files,
        original_chars=original_chars,
        total_chars=len(content),
    )


def get_git_diff(base_ref: str | None = None, head_ref: str = "HEAD") -> str:
    """Extract unified git diff for the target range."""
    if base_ref:
        cmd = ["git", "diff", "--unified=3", "--no-color", f"{base_ref}...{head_ref}"]
    else:
        cmd = ["git", "diff", "--unified=3", "--no-color", "HEAD~1...HEAD"]

    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        fallback = subprocess.run(
            ["git", "diff", "--unified=3", "--no-color"],
            capture_output=True,
            text=True,
            check=False,
        )
        return fallback.stdout
    return result.stdout
