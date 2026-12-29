"""Size-tiered diff chunking and Map-Reduce review merging (zero dependencies).

Small/medium diffs stay a single LLM call (preserving cross-file visibility).
Large diffs split cleanly at file boundaries so each call stays compact and
benefits from Prefix Caching hits on repeated static system prompts.
"""

from __future__ import annotations

from scripts.diff_utils import parse_diff_sections

DEFAULT_CHUNK_CHARS = 8000
DEFAULT_MAX_CHUNKS = 6
_SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}


def split_diff_into_chunks(
    diff_text: str,
    chunk_chars: int = DEFAULT_CHUNK_CHARS,
    max_chunks: int = DEFAULT_MAX_CHUNKS,
) -> tuple[list[str], int]:
    """Pack file-level diff sections into chunks up to `chunk_chars` each.

    Returns (chunks, dropped_sections_count). Never splits mid-file unless a
    single file section itself exceeds `chunk_chars`.
    """
    cleaned = diff_text.strip()
    if not cleaned:
        return [], 0

    limit = max(1, int(chunk_chars))
    cap = max(1, int(max_chunks))

    if len(cleaned) <= limit:
        return [cleaned], 0

    sections = parse_diff_sections(cleaned)
    if not sections:
        return [cleaned[:limit]], 0

    chunks: list[str] = []
    current_parts: list[str] = []
    current_len = 0
    dropped = 0

    for _, section in sections:
        sec_text = section if len(section) <= limit else (
            section[: limit - 60] + "\n... [file diff truncated to fit chunk limit] ...\n"
        )
        sec_len = len(sec_text)

        if current_parts and current_len + sec_len > limit:
            chunks.append("".join(current_parts).strip())
            current_parts = []
            current_len = 0
            if len(chunks) >= cap:
                dropped += 1
                continue

        if len(chunks) >= cap:
            dropped += 1
            continue

        current_parts.append(sec_text)
        current_len += sec_len

    if current_parts and len(chunks) < cap:
        chunks.append("".join(current_parts).strip())
    elif current_parts:
        dropped += 1

    return chunks, dropped


def merge_chunk_reviews(reviews: list[dict], max_findings: int = 8) -> dict:
    """Merge multiple chunk review JSON objects into one deduplicated report."""
    if not reviews:
        return {"summary": "", "risk_level": "LOW", "findings": []}
    if len(reviews) == 1:
        return reviews[0]

    seen_keys: set[tuple[str, str, str]] = set()
    merged_findings: list[dict] = []
    summaries: list[str] = []
    highest_rank = 99
    highest_level = "LOW"

    for review in reviews:
        summary = str(review.get("summary") or "").strip()
        if summary and summary not in summaries:
            summaries.append(summary)

        level = str(review.get("risk_level") or "LOW").upper()
        rank = _SEVERITY_ORDER.get(level, 99)
        if rank < highest_rank:
            highest_rank = rank
            highest_level = level

        for item in review.get("findings") or []:
            if not isinstance(item, dict):
                continue
            file_key = str(item.get("file") or "").strip().lower()
            line_key = str(item.get("line") or "").strip()
            title_key = str(item.get("title") or "").strip().lower()
            dedup_key = (file_key, line_key, title_key)
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)
            merged_findings.append(item)

            f_level = str(item.get("severity") or "LOW").upper()
            f_rank = _SEVERITY_ORDER.get(f_level, 99)
            if f_rank < highest_rank:
                highest_rank = f_rank
                highest_level = f_level

    merged_findings.sort(key=lambda f: _SEVERITY_ORDER.get(str(f.get("severity") or "LOW").upper(), 99))
    kept_findings = merged_findings[: max(1, int(max_findings))]

    return {
        "summary": " ".join(summaries[:3]),
        "risk_level": highest_level,
        "findings": kept_findings,
    }
