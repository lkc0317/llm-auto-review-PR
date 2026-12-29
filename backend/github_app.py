"""GitHub App authentication (RS256 JWT -> Installation Token) and PR diff fetching."""

from __future__ import annotations

import base64
import json
import os
import time
import urllib.request


def normalize_private_key(raw_key: str) -> str:
    """Accept raw PEM, escaped-newline PEM, or base64-encoded PEM."""
    key = raw_key.strip()
    if not key:
        raise ValueError("GitHub App private key is empty.")
    if "-----BEGIN" not in key:
        decoded = base64.b64decode(key).decode("utf-8").strip()
        key = decoded
    return key.replace("\\n", "\n")


def build_app_jwt(app_id: str, private_key_pem: str, now_ts: int | None = None) -> str:
    """Create a short-lived GitHub App JWT (max 10 minutes)."""
    import jwt

    now = int(now_ts if now_ts is not None else time.time())
    payload = {
        "iat": now - 60,  # clock drift buffer
        "exp": now + 540,  # 9 minutes
        "iss": str(app_id).strip(),
    }
    pem = normalize_private_key(private_key_pem)
    token = jwt.encode(payload, pem, algorithm="RS256")
    return token if isinstance(token, str) else token.decode("utf-8")


def get_installation_token(app_id: str, private_key_pem: str, installation_id: int) -> str:
    """Exchange a GitHub App JWT for a repository-scoped installation access token."""
    api_base = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
    app_jwt = build_app_jwt(app_id, private_key_pem)
    url = f"{api_base}/app/installations/{installation_id}/access_tokens"
    req = urllib.request.Request(
        url,
        data=b"{}",
        headers={
            "Authorization": f"Bearer {app_jwt}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ai-pr-review-github-app",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    token = data.get("token", "")
    if not token:
        raise RuntimeError("GitHub did not return an installation access token.")
    return token


def fetch_pr_diff(repo: str, pr_number: int, installation_token: str) -> str:
    """Fetch unified diff text for a pull request using GitHub REST API."""
    api_base = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
    url = f"{api_base}/repos/{repo}/pulls/{pr_number}"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {installation_token}",
            "Accept": "application/vnd.github.v3.diff",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ai-pr-review-github-app",
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_file_content(
    repo: str,
    file_path: str,
    ref: str,
    installation_token: str,
    *,
    max_bytes: int = 100_000,
    timeout_s: int = 5,
) -> str | None:
    """Fetch a UTF-8 file from GitHub Contents API at `ref` (best-effort)."""
    import posixpath
    import urllib.error
    import urllib.parse

    if not (repo and file_path and ref and installation_token):
        return None

    normalized = posixpath.normpath(file_path.replace("\\", "/").lstrip("/"))
    if normalized in ("", ".") or normalized.startswith("..") or "/../" in f"/{normalized}/":
        print(f"[ai-pr-review-worker] Context fetch rejected unsafe path: {file_path}")
        return None

    api_base = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
    quoted_path = urllib.parse.quote(normalized, safe="/")
    quoted_ref = urllib.parse.quote(ref, safe="")
    url = f"{api_base}/repos/{repo}/contents/{quoted_path}?ref={quoted_ref}"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {installation_token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ai-pr-review-github-app",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        print(f"[ai-pr-review-worker] Context fetch HTTP {exc.code} for {normalized}")
        return None
    except (urllib.error.URLError, json.JSONDecodeError, ValueError) as exc:
        print(f"[ai-pr-review-worker] Context fetch skipped for {normalized}: {type(exc).__name__}")
        return None

    if not isinstance(data, dict) or data.get("type") != "file":
        return None
    if int(data.get("size") or 0) > max_bytes:
        return None
    if data.get("encoding") != "base64":
        return None
    raw_b64 = data.get("content") or ""
    try:
        return base64.b64decode(raw_b64).decode("utf-8", errors="replace")
    except ValueError:
        return None
