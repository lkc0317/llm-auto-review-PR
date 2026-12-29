"""Zero-dependency code context extractor (Enclosing Function + 1-level Caller).

Reduces false positives caused by diff-only reviews without sending entire files:
- Python (.py): stdlib `ast` for exact enclosing def/async def extraction.
- Brace languages (.js/.jsx/.ts/.tsx/.mjs/.java/.rs/.go/.cs): lightweight
  declaration + brace-depth matcher.
- 1-level caller search: language-agnostic call-site lookup with surrounding lines.
"""

from __future__ import annotations

import ast
import re

DEFAULT_CONTEXT_MAX_CHARS = 4000
_DIFF_HEADER_RE = re.compile(r"^diff --git a/(.+?) b/(.+)$")
_HUNK_HEADER_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")

_BRACE_EXTENSIONS = frozenset({".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".java", ".rs", ".go", ".cs"})

# Recognizes common function/method headers across JS/TS, Java, Rust, Go, C#
_BRACE_FUNC_RE = re.compile(
    r"^\s*(?:"
    r"(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+([A-Za-z_]\w*)\s*\(|"
    r"(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+([A-Za-z_]\w*)\s*[<\(]|"
    r"func\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)\s*\(|"
    r"(?:public|private|protected|internal|static|final|async|override|virtual|synchronized)\s+"
    r"[\w<>\[\],.?\s]{1,120}\s([A-Za-z_]\w*)\s*\("
    r")"
)
_DECL_SKIP_KEYWORDS = frozenset({"def", "function", "fn", "func", "class", "if", "for", "while", "switch", "catch"})


def extract_changed_lines_by_file(diff_text: str) -> dict[str, list[int]]:
    """Parse unified git diff and return 1-based new-file line numbers per path."""
    changed: dict[str, list[int]] = {}
    current_file: str | None = None
    new_line = 0

    for raw_line in diff_text.splitlines():
        header_match = _DIFF_HEADER_RE.match(raw_line)
        if header_match:
            current_file = header_match.group(2)
            changed.setdefault(current_file, [])
            new_line = 0
            continue

        hunk_match = _HUNK_HEADER_RE.match(raw_line)
        if hunk_match and current_file is not None:
            new_line = int(hunk_match.group(1))
            continue

        if current_file is None or new_line <= 0:
            continue

        if raw_line.startswith("+"):
            changed[current_file].append(new_line)
            new_line += 1
        elif raw_line.startswith("-"):
            continue
        else:
            new_line += 1

    return {path: lines for path, lines in changed.items() if lines}


def extract_python_enclosing_function(source: str, target_lines: list[int]) -> list[tuple[str, str]]:
    """Use stdlib `ast` to extract innermost enclosing functions for changed lines."""
    if not source.strip() or not target_lines:
        return []
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []

    src_lines = source.splitlines()
    funcs: list[ast.FunctionDef | ast.AsyncFunctionDef] = [
        node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]

    found: dict[tuple[int, int], tuple[str, str]] = {}
    for line_no in target_lines:
        def _func_start(f: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
            return min([f.lineno] + [d.lineno for d in f.decorator_list])

        candidates = [
            f
            for f in funcs
            if _func_start(f) <= line_no <= (getattr(f, "end_lineno", f.lineno) or f.lineno)
        ]
        if not candidates:
            continue
        # Pick innermost (smallest span) enclosing function
        inner = min(candidates, key=lambda f: ((getattr(f, "end_lineno", f.lineno) or f.lineno) - _func_start(f)))
        start_no = _func_start(inner)
        end_no = getattr(inner, "end_lineno", inner.lineno) or inner.lineno
        key = (start_no, end_no)
        if key not in found:
            snippet = "\n".join(src_lines[start_no - 1 : end_no])
            found[key] = (inner.name, snippet)

    return [found[k] for k in sorted(found.keys())]


def extract_brace_enclosing_function(source: str, target_lines: list[int]) -> list[tuple[str, str]]:
    """Extract enclosing function/method blocks for brace-delimited languages."""
    if not source.strip() or not target_lines:
        return []

    src_lines = source.splitlines()
    total = len(src_lines)
    blocks: list[tuple[int, int, str]] = []

    for idx, line in enumerate(src_lines):
        if len(line) > 300:
            continue
        match = _BRACE_FUNC_RE.match(line)
        if not match:
            continue
        name = next((g for g in match.groups() if g), "")
        if not name or name in _DECL_SKIP_KEYWORDS:
            continue

        # Find opening brace on this line or the next few lines
        open_idx = None
        for probe in range(idx, min(idx + 4, total)):
            if "{" in src_lines[probe]:
                open_idx = probe
                break
        if open_idx is None:
            continue

        depth = 0
        end_idx = open_idx
        for cur in range(open_idx, total):
            depth += src_lines[cur].count("{") - src_lines[cur].count("}")
            end_idx = cur
            if depth <= 0:
                break
        blocks.append((idx + 1, end_idx + 1, name))

    found: dict[tuple[int, int], tuple[str, str]] = {}
    for line_no in target_lines:
        candidates = [b for b in blocks if b[0] <= line_no <= b[1]]
        if not candidates:
            continue
        inner = min(candidates, key=lambda b: b[1] - b[0])
        key = (inner[0], inner[1])
        if key not in found:
            snippet = "\n".join(src_lines[inner[0] - 1 : inner[1]])
            found[key] = (inner[2], snippet)

    return [found[k] for k in sorted(found.keys())]


def extract_enclosing_functions(file_path: str, source: str, target_lines: list[int]) -> list[tuple[str, str]]:
    """Dispatch enclosing function extraction by file extension."""
    lower = file_path.lower()
    if lower.endswith(".py"):
        return extract_python_enclosing_function(source, target_lines)
    if any(lower.endswith(ext) for ext in _BRACE_EXTENSIONS):
        return extract_brace_enclosing_function(source, target_lines)
    return []


def find_local_callers(
    func_name: str,
    source: str,
    *,
    max_callers: int = 2,
    context_lines: int = 6,
) -> list[str]:
    """Find up to `max_callers` call sites of `func_name(` within the same file."""
    if not func_name or len(func_name) < 3 or func_name in _DECL_SKIP_KEYWORDS:
        return []

    call_re = re.compile(rf"\b{re.escape(func_name)}\s*\(")
    def_re = re.compile(rf"^\s*(?:async\s+)?(?:def|function|fn|func)\s+{re.escape(func_name)}\b")
    src_lines = source.splitlines()
    snippets: list[str] = []

    for idx, line in enumerate(src_lines):
        if def_re.match(line):
            continue
        if not call_re.search(line):
            continue
        # Skip Java/TS method declaration lines ending with '{' containing signature on same line
        if re.match(rf"^\s*(?:public|private|protected|static|final|export|async)\b.*\b{re.escape(func_name)}\s*\([^;]*\{{", line):
            continue
        start = max(0, idx - context_lines)
        end = min(len(src_lines), idx + context_lines + 1)
        header = f"# Caller at L{idx + 1}:"
        snippets.append(header + "\n" + "\n".join(src_lines[start:end]))
        if len(snippets) >= max_callers:
            break

    return snippets


def build_context_block(
    file_sources: dict[str, str],
    diff_text: str,
    *,
    max_chars: int = DEFAULT_CONTEXT_MAX_CHARS,
) -> str:
    """Build a bounded context block containing enclosing functions and 1-level callers."""
    if not file_sources or not diff_text.strip() or max_chars <= 0:
        return ""

    changed_by_file = extract_changed_lines_by_file(diff_text)
    sections: list[str] = []
    remaining = int(max_chars)

    for path, target_lines in changed_by_file.items():
        source = file_sources.get(path)
        if not source or remaining <= 120:
            continue

        funcs = extract_enclosing_functions(path, source, target_lines)
        for func_name, snippet in funcs:
            chunk = f"### `{path}` :: `{func_name}`\n```\n{snippet}\n```"
            if len(chunk) > remaining:
                if remaining > 240:
                    allowed = remaining - 80
                    chunk = chunk[:allowed] + "\n... [context truncated] ...\n```"
                else:
                    remaining = 0
                    break
            sections.append(chunk)
            remaining -= len(chunk) + 2

            # 1-level caller lookup within the same file
            callers = find_local_callers(func_name, source)
            for caller in callers:
                caller_block = f"#### Caller of `{func_name}` in `{path}`\n```\n{caller}\n```"
                if len(caller_block) <= remaining:
                    sections.append(caller_block)
                    remaining -= len(caller_block) + 2

    return "\n\n".join(sections).strip()
