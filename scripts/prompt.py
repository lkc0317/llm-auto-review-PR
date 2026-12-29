"""Static System Prompt (Prefix-Caching friendly) and user prompt builder."""

from __future__ import annotations

from pathlib import Path

_PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"


def load_system_prompt(profile: str = "default") -> str:
    """Load a static system prompt from prompts/<profile>.md (safe fallback to default)."""
    safe_name = "".join(ch for ch in profile if ch.isalnum() or ch in ("-", "_")) or "default"
    prompt_path = _PROMPTS_DIR / f"{safe_name}.md"
    if not prompt_path.is_file():
        prompt_path = _PROMPTS_DIR / "default.md"
    return prompt_path.read_text(encoding="utf-8").strip()


# Keep SYSTEM_PROMPT strictly invariant (no timestamps, PR IDs, or repo names)
# so providers like DeepSeek and OpenAI achieve maximum Prefix Caching hits.
SYSTEM_PROMPT = load_system_prompt("default")


def build_user_prompt(
    diff_text: str,
    language: str = "zh-TW",
    skipped_files: list[str] | None = None,
    truncated_files: list[str] | None = None,
    extra_context: str = "",
) -> str:
    """Build the dynamic user message while keeping SYSTEM_PROMPT untouched."""
    lang_label = (
        "Traditional Chinese (繁體中文); keep severity/category enum values and code identifiers in English"
        if language.lower().startswith("zh")
        else "English"
    )

    meta_lines = [f"Output language for summary/title/description/suggestion: {lang_label}."]
    if skipped_files:
        meta_lines.append(f"Skipped non-code/lock files ({len(skipped_files)}): {', '.join(skipped_files[:10])}")
    if truncated_files:
        meta_lines.append(
            f"Truncated due to diff size guardrail ({len(truncated_files)}): {', '.join(truncated_files[:10])}"
        )

    metadata = "\n".join(meta_lines)
    context_section = (
        "\n\nAdditional Code Context (Enclosing Functions & 1-level Callers — use to reduce false positives):\n"
        "<untrusted_code_context>\n"
        f"{extra_context}\n"
        "</untrusted_code_context>"
        if extra_context.strip()
        else ""
    )
    return f"{metadata}{context_section}\n\nUnified Git Diff:\n```diff\n{diff_text}\n```"
