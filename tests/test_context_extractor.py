"""Unit tests for zero-dependency Context-Aware extractor (Enclosing Function + Caller)."""

from __future__ import annotations

import unittest

from scripts.context_extractor import (
    build_context_block,
    extract_brace_enclosing_function,
    extract_changed_lines_by_file,
    extract_enclosing_functions,
    extract_python_enclosing_function,
    find_local_callers,
)
from scripts.prompt import build_user_prompt


class TestContextExtractor(unittest.TestCase):
    def test_extract_changed_lines_from_unified_diff(self) -> None:
        diff = (
            "diff --git a/app.py b/app.py\n"
            "--- a/app.py\n"
            "+++ b/app.py\n"
            "@@ -10,3 +10,4 @@ def transfer():\n"
            "     x = 1\n"
            "+    y = 2\n"
            "-    old = 0\n"
            "     return x + y\n"
        )
        changed = extract_changed_lines_by_file(diff)
        self.assertEqual(changed, {"app.py": [11]})

    def test_python_ast_enclosing_function_and_caller(self) -> None:
        source = (
            "def outer():\n"
            "    with db.transaction():\n"
            "        return deduct(10)\n"
            "\n"
            "def deduct(amount):\n"
            "    if amount <= 0:\n"
            "        return False\n"
            "    return True\n"
        )
        funcs = extract_python_enclosing_function(source, [7])
        self.assertEqual(len(funcs), 1)
        self.assertEqual(funcs[0][0], "deduct")
        self.assertIn("def deduct(amount):", funcs[0][1])

        callers = find_local_callers("deduct", source)
        self.assertEqual(len(callers), 1)
        self.assertIn("with db.transaction():", callers[0])

    def test_brace_languages_js_java_rust_go(self) -> None:
        cases = [
            (
                "service.ts",
                "export async function pay(amount: number) {\n  if (amount <= 0) {\n    return false;\n  }\n  return true;\n}\n",
                3,
                "pay",
            ),
            (
                "Payment.java",
                "public class Payment {\n  public boolean charge(int amt) {\n    return amt > 0;\n  }\n}\n",
                3,
                "charge",
            ),
            (
                "lib.rs",
                "pub fn transfer(x: i32) -> bool {\n    x > 0\n}\n",
                2,
                "transfer",
            ),
            (
                "main.go",
                "func (s *Svc) Withdraw(amt int) bool {\n    return amt > 0\n}\n",
                2,
                "Withdraw",
            ),
        ]
        for path, code, line_no, expected_name in cases:
            funcs = extract_enclosing_functions(path, code, [line_no])
            self.assertEqual(len(funcs), 1, msg=f"Failed for {path}")
            self.assertEqual(funcs[0][0], expected_name, msg=f"Wrong name for {path}")

    def test_unsupported_extension_returns_empty(self) -> None:
        funcs = extract_enclosing_functions("schema.sql", "SELECT 1;\n", [1])
        self.assertEqual(funcs, [])

    def test_build_context_block_respects_max_chars(self) -> None:
        big_body = "\n".join(f"    x_{i} = {i}" for i in range(200))
        py_src = f"def big_fn():\n{big_body}\n"
        diff = (
            "diff --git a/big.py b/big.py\n"
            "+++ b/big.py\n"
            "@@ -5,1 +5,2 @@\n"
            "+    x_4 = 999\n"
        )
        block = build_context_block({"big.py": py_src}, diff, max_chars=500)
        self.assertTrue(block.startswith("### `big.py` :: `big_fn`"))
        self.assertLessEqual(len(block), 500)

    def test_build_user_prompt_includes_extra_context(self) -> None:
        prompt = build_user_prompt("+x = 1", language="en", extra_context="### `a.py` :: `f`\n```\ndef f(): pass\n```")
        self.assertIn("Additional Code Context", prompt)
        self.assertIn("<untrusted_code_context>", prompt)
        self.assertIn("</untrusted_code_context>", prompt)
        self.assertIn("def f(): pass", prompt)

    def test_fetch_file_content_rejects_path_traversal(self) -> None:
        from backend.github_app import fetch_file_content

        self.assertIsNone(fetch_file_content("me/demo", "../etc/passwd", "main", "tok"))
        self.assertIsNone(fetch_file_content("me/demo", "a/../../secret.py", "main", "tok"))

    def test_diff_hunk_handles_triple_plus_content_and_decorators(self) -> None:
        diff = (
            "diff --git a/app.py b/app.py\n"
            "--- a/app.py\n"
            "+++ b/app.py\n"
            "@@ -1,2 +1,3 @@\n"
            "+++count\n"
            "---old\n"
            " keep\n"
        )
        changed = extract_changed_lines_by_file(diff)
        self.assertEqual(changed, {"app.py": [1]})

        py_src = "@login_required\ndef secret_view():\n    return 1\n"
        funcs = extract_python_enclosing_function(py_src, [1])
        self.assertEqual(len(funcs), 1)
        self.assertEqual(funcs[0][0], "secret_view")
        self.assertIn("@login_required", funcs[0][1])


if __name__ == "__main__":
    unittest.main()
