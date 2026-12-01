"""Deterministic unified diff generation and line change counting."""

from __future__ import annotations

import difflib


def compute_unified_diff(
    file_path: str,
    original_text: str,
    proposed_text: str,
) -> tuple[str, int, int]:
    """Build a deterministic unified diff and return (diff_text, added, removed)."""
    norm_path = file_path.replace("\\", "/")
    orig_lines = original_text.splitlines()
    prop_lines = proposed_text.splitlines()

    diff_lines = list(
        difflib.unified_diff(
            orig_lines,
            prop_lines,
            fromfile=f"a/{norm_path}",
            tofile=f"b/{norm_path}",
            lineterm="",
        )
    )

    lines_added = 0
    lines_removed = 0
    for line in diff_lines:
        if line.startswith("+++ ") or line.startswith("--- ") or line.startswith("@@ "):
            continue
        if line.startswith("+"):
            lines_added += 1
        elif line.startswith("-"):
            lines_removed += 1

    return "\n".join(diff_lines), lines_added, lines_removed
