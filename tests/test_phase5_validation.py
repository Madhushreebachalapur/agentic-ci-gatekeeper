"""Phase 5: Deterministic patch validation, diffing, CRLF, path security, and syntax tests."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.config.settings import Settings
from app.models.finding_schemas import Finding
from app.models.patch_schemas import PatchEditBlock
from app.patch_engine.diff_service import compute_unified_diff
from app.patch_engine.validator import (
    PatchValidationError,
    apply_edit_blocks_deterministically,
    validate_patch_proposal,
    validate_target_file,
)


def _finding(file_path: str = "calc.py", line_start: int = 2) -> Finding:
    return Finding(
        finding_id="f_val_1",
        title="Bug",
        category="Logic Error",
        severity="Low",
        confidence="High",
        status="accepted",
        file_path=file_path,
        line_start=line_start,
        line_end=line_start,
        line_verified=True,
        affected_symbol="subtract",
        evidence="    return a - b - 1",
        description="desc",
        why_it_is_a_bug="why",
        expected_behavior="return a - b",
        actual_behavior="return a - b - 1",
        review_status="confirmed",
    )


def test_unified_diff_accuracy_and_counts() -> None:
    orig = "def subtract(a, b):\n    return a - b - 1\n"
    prop = "def subtract(a, b):\n    return a - b\n"
    diff, added, removed = compute_unified_diff("calc.py", orig, prop)
    assert "--- a/calc.py" in diff
    assert "+++ b/calc.py" in diff
    assert "-    return a - b - 1" in diff
    assert "+    return a - b" in diff
    assert added == 1
    assert removed == 1


def test_crlf_and_trailing_newline_preserved() -> None:
    orig = "def subtract(a, b):\r\n    return a - b - 1\r\n"
    blocks = [
        PatchEditBlock(
            target_start_line=2,
            target_end_line=2,
            original_text="    return a - b - 1",
            replacement_text="    return a - b",
        )
    ]
    proposed, errors = apply_edit_blocks_deterministically(orig, blocks)
    assert errors == []
    assert proposed == "def subtract(a, b):\r\n    return a - b\r\n"
    assert "\r\n" in proposed


def test_noop_patch_rejected() -> None:
    orig = "def subtract(a, b):\n    return a - b\n"
    blocks = [
        PatchEditBlock(
            target_start_line=2,
            target_end_line=2,
            original_text="    return a - b",
            replacement_text="    return a - b",
        )
    ]
    _, _, res = validate_patch_proposal(
        finding=_finding(),
        original_text=orig,
        edit_blocks=blocks,
        imports_changed=False,
        settings=Settings(app_env="test"),
    )
    assert not res.valid
    assert any("no-op" in e.lower() for e in res.errors)


def test_syntax_error_in_proposed_python_rejected() -> None:
    orig = "def subtract(a, b):\n    return a - b - 1\n"
    blocks = [
        PatchEditBlock(
            target_start_line=2,
            target_end_line=2,
            original_text="    return a - b - 1",
            replacement_text="    return a - (",
        )
    ]
    _, _, res = validate_patch_proposal(
        finding=_finding(),
        original_text=orig,
        edit_blocks=blocks,
        imports_changed=False,
        settings=Settings(app_env="test"),
    )
    assert not res.valid
    assert res.syntax_checked is True
    assert any("syntax error" in e.lower() for e in res.errors)


def test_unrelated_region_edit_rejected() -> None:
    lines = ["def f():\n"] + [f"    x = {i}\n" for i in range(60)]
    orig = "".join(lines)
    blocks = [
        PatchEditBlock(
            target_start_line=55,
            target_end_line=55,
            original_text="    x = 53",
            replacement_text="    x = 999",
        )
    ]
    _, _, res = validate_patch_proposal(
        finding=_finding(line_start=2),
        original_text=orig,
        edit_blocks=blocks,
        imports_changed=False,
        settings=Settings(app_env="test", patch_context_margin_lines=10),
    )
    assert not res.valid
    assert any("localization margin" in e.lower() for e in res.errors)


def test_path_security_blocks_traversal_sensitive_missing_and_symlink(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    outside = tmp_path / "secret.py"
    outside.write_text("SECRET = 1\n", encoding="utf-8")
    (root / ".env").write_text("API_KEY=123\n", encoding="utf-8")

    settings = Settings(app_env="test")

    with pytest.raises(PatchValidationError) as exc1:
        validate_target_file(root, "../secret.py", settings)
    assert exc1.value.status_code == 403

    with pytest.raises(PatchValidationError) as exc2:
        validate_target_file(root, ".env", settings)
    assert exc2.value.status_code == 403

    with pytest.raises(PatchValidationError) as exc3:
        validate_target_file(root, "does_not_exist.py", settings)
    assert exc3.value.status_code == 404

    symlink_path = root / "link.py"
    try:
        os.symlink(outside, symlink_path)
    except OSError:
        pytest.skip("Symlink creation requires elevated privileges on this Windows host")
    with pytest.raises(PatchValidationError) as exc4:
        validate_target_file(root, "link.py", settings)
    assert exc4.value.status_code == 403
