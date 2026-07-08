from __future__ import annotations

from difflib import unified_diff


def build_unified_diff(relative_path: str, original_content: str, new_content: str) -> str:
    return "".join(
        unified_diff(
            original_content.splitlines(keepends=True),
            new_content.splitlines(keepends=True),
            fromfile=f"a/{relative_path}",
            tofile=f"b/{relative_path}",
            lineterm="",
        )
    )
