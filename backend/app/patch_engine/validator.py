"""Deterministic patch validation: path security, exact match, AST parse, and safety re-check."""

from __future__ import annotations

import ast
import fnmatch
import hashlib
import re
from pathlib import Path

from app.config.settings import Settings
from app.models.finding_schemas import Finding
from app.models.patch_schemas import PatchEditBlock, PatchValidationResult
from app.patch_engine.diff_service import compute_unified_diff
from app.risk_engine.scoring_config import DB_SCHEMA_PATTERNS, DESTRUCTIVE_PATTERNS
from app.utils.exceptions import AppError, PathTraversalError
from app.utils.path_security import resolve_safe_path

_EXTRA_DANGEROUS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\beval\s*\(", re.IGNORECASE),
    re.compile(r"\bexec\s*\(", re.IGNORECASE),
    re.compile(r"\bos\.system\s*\(", re.IGNORECASE),
    re.compile(r"\bsubprocess\.\w+\([^)]*shell\s*=\s*True", re.IGNORECASE),
)


class PatchValidationError(AppError):
    """Raised when deterministic patch validation or target file checks fail."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(
            code="PATCH_VALIDATION_ERROR",
            message=message,
            status_code=status_code,
        )


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_sensitive_filename(relative_path: str, patterns: list[str]) -> bool:
    norm = relative_path.replace("\\", "/")
    basename = norm.rsplit("/", 1)[-1]
    for pat in patterns:
        if fnmatch.fnmatch(basename, pat) or fnmatch.fnmatch(norm, pat):
            return True
    return False


def detect_line_ending(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def validate_target_file(
    project_root: Path,
    file_path: str,
    settings: Settings,
) -> tuple[Path, bytes, str]:
    """Validate target file path security, existence, sensitivity, size, and UTF-8 encoding."""
    try:
        resolved = resolve_safe_path(project_root, file_path)
    except PathTraversalError as exc:
        raise PatchValidationError(str(exc), status_code=403) from exc

    if is_sensitive_filename(file_path, settings.sensitive_file_patterns):
        raise PatchValidationError(
            f"Target file '{file_path}' matches a sensitive/excluded file pattern.",
            status_code=403,
        )

    if not resolved.exists() or not resolved.is_file():
        raise PatchValidationError(
            f"Target file '{file_path}' does not exist.",
            status_code=404,
        )

    size = resolved.stat().st_size
    if size > settings.max_file_size_bytes:
        raise PatchValidationError(
            f"Target file '{file_path}' exceeds maximum allowed size "
            f"({size} > {settings.max_file_size_bytes} bytes).",
            status_code=400,
        )

    raw_bytes = resolved.read_bytes()
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PatchValidationError(
            f"Target file '{file_path}' is not valid UTF-8 text.",
            status_code=400,
        ) from exc

    return resolved, raw_bytes, text


def apply_edit_blocks_deterministically(
    original_text: str,
    edit_blocks: list[PatchEditBlock],
) -> tuple[str, list[str]]:
    """Apply localized edit blocks deterministically, preserving line endings & trailing newline."""
    if not edit_blocks:
        return original_text, ["No edit blocks provided."]

    eol = detect_line_ending(original_text)
    has_trailing_newline = original_text.endswith(("\n", "\r\n"))

    # Normalize to LF lines for exact 1-based line indexing
    normalized_text = original_text.replace("\r\n", "\n")
    lines = normalized_text.split("\n")
    if has_trailing_newline and lines and lines[-1] == "":
        lines = lines[:-1]

    total_lines = len(lines)
    errors: list[str] = []

    # Sort descending by start line to apply bottom-up without shifting earlier indices
    sorted_blocks = sorted(
        edit_blocks,
        key=lambda b: (b.target_start_line, b.target_end_line),
        reverse=True,
    )

    # Check overlaps & bounds
    prev_start: int | None = None
    for blk in sorted_blocks:
        if blk.target_start_line < 1 or blk.target_end_line > total_lines:
            errors.append(
                f"Edit block lines {blk.target_start_line}..{blk.target_end_line} "
                f"out of file bounds (1..{total_lines})."
            )
            continue
        if blk.target_start_line > blk.target_end_line:
            errors.append(
                f"Invalid edit block range: start {blk.target_start_line} > end "
                f"{blk.target_end_line}."
            )
            continue
        if prev_start is not None and blk.target_end_line >= prev_start:
            errors.append("Overlapping edit blocks are not permitted.")
            continue
        prev_start = blk.target_start_line

        actual_slice = "\n".join(lines[blk.target_start_line - 1 : blk.target_end_line])
        expected_orig = blk.original_text.replace("\r\n", "\n")
        if expected_orig.endswith("\n") and not actual_slice.endswith("\n"):
            expected_orig = expected_orig[:-1]

        if actual_slice != expected_orig:
            errors.append(
                f"Original text mismatch at lines {blk.target_start_line}..{blk.target_end_line}."
            )

    if errors:
        return original_text, errors

    working_lines = list(lines)
    for blk in sorted_blocks:
        replacement_norm = blk.replacement_text.replace("\r\n", "\n")
        if replacement_norm.endswith("\n"):
            replacement_norm = replacement_norm[:-1]
        rep_lines = replacement_norm.split("\n") if replacement_norm != "" else []
        working_lines[blk.target_start_line - 1 : blk.target_end_line] = rep_lines

    rejoined = eol.join(working_lines)
    if has_trailing_newline:
        rejoined += eol
    return rejoined, []


def _find_new_safety_matches(original_text: str, proposed_text: str) -> list[str]:
    """Detect if proposed_text introduces new destructive, DDL, or dangerous patterns."""
    violations: list[str] = []
    all_patterns: list[tuple[str, re.Pattern[str]]] = (
        [(f"destructive:{name}", p) for name, p in DESTRUCTIVE_PATTERNS]
        + [(f"db_schema:{name}", p) for name, p in DB_SCHEMA_PATTERNS]
        + [("dangerous_call", p) for p in _EXTRA_DANGEROUS_PATTERNS]
    )
    for label, pattern in all_patterns:
        orig_count = len(pattern.findall(original_text))
        prop_count = len(pattern.findall(proposed_text))
        if prop_count > orig_count:
            violations.append(
                f"Proposed patch introduces new {label} pattern matching '{pattern.pattern}'."
            )
    return violations


def validate_patch_proposal(
    *,
    finding: Finding,
    original_text: str,
    edit_blocks: list[PatchEditBlock],
    imports_changed: bool,
    settings: Settings,
) -> tuple[str, str, PatchValidationResult]:
    """Deterministically apply, validate syntax, check localization, and re-check safety."""
    errors: list[str] = []
    warnings: list[str] = []

    if not edit_blocks:
        return (
            original_text,
            "",
            PatchValidationResult(valid=False, errors=["No edit blocks provided."]),
        )

    # Localization check around finding's line range
    if finding.line_start is not None:
        margin = settings.patch_context_margin_lines
        f_start = finding.line_start
        f_end = finding.line_end or f_start
        for blk in edit_blocks:
            is_top_import = imports_changed and blk.target_end_line <= 30
            if not is_top_import and (
                blk.target_end_line < f_start - margin
                or blk.target_start_line > f_end + margin
            ):
                errors.append(
                    f"Edit block lines {blk.target_start_line}..{blk.target_end_line} "
                    f"exceed localization margin ({margin} lines) around finding "
                    f"lines {f_start}..{f_end}."
                )

    proposed_text, apply_errors = apply_edit_blocks_deterministically(original_text, edit_blocks)
    errors.extend(apply_errors)

    if not apply_errors and proposed_text == original_text:
        errors.append("Patch produces no changes (no-op).")

    diff_text, added, removed = compute_unified_diff(
        finding.file_path, original_text, proposed_text
    )

    if not apply_errors and (added + removed) == 0:
        errors.append("Patch diff is empty (no-op).")

    if added + removed > settings.patch_max_changed_lines:
        errors.append(
            f"Patch modifies {added + removed} lines, exceeding limit of "
            f"{settings.patch_max_changed_lines}."
        )

    syntax_checked = False
    if not apply_errors and finding.file_path.lower().endswith(".py"):
        syntax_checked = True
        try:
            ast.parse(proposed_text)
        except SyntaxError as exc:
            errors.append(f"Proposed Python code has syntax error: {exc.msg} (line {exc.lineno}).")

    safety_rechecked = False
    if not apply_errors:
        safety_rechecked = True
        safety_violations = _find_new_safety_matches(original_text, proposed_text)
        errors.extend(safety_violations)

    return (
        proposed_text,
        diff_text,
        PatchValidationResult(
            valid=len(errors) == 0,
            errors=errors,
            warnings=warnings,
            lines_added=added,
            lines_removed=removed,
            syntax_checked=syntax_checked,
            safety_rechecked=safety_rechecked,
        ),
    )
