"""Deterministic Test Validation & AST Safety Scan (heuristic, not a sandbox)."""

from __future__ import annotations

import ast
import fnmatch
from pathlib import Path

from app.config.settings import Settings
from app.models.test_schemas import TestSafetyFinding, TestValidationResult
from app.utils.exceptions import AppError, PathTraversalError
from app.utils.path_security import normalize_relative_path, resolve_safe_path

_FORBIDDEN_IMPORTS = {
    "subprocess",
    "socket",
    "requests",
    "urllib",
    "http",
    "httpx",
    "aiohttp",
}

_FORBIDDEN_BUILTINS = {"eval", "exec", "compile", "__import__"}

_FORBIDDEN_ATTR_CALLS = {
    ("os", "system"),
    ("os", "popen"),
    ("os", "remove"),
    ("os", "unlink"),
    ("shutil", "rmtree"),
}

_SECRET_TOKENS = (".env", "credentials", "secret", "id_rsa", "api_key", "token")


class TestValidationError(AppError):
    """Raised when deterministic test path or safety validation fails."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(
            code="TEST_VALIDATION_ERROR",
            message=message,
            status_code=status_code,
        )


def is_valid_test_path(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/").strip("/")
    if not norm.endswith(".py"):
        return False
    parts = norm.split("/")
    filename = parts[-1]
    in_test_dir = any(p in ("tests", "test") for p in parts[:-1])
    matches_test_name = filename.startswith("test_") or filename.endswith("_test.py")
    return in_test_dir or matches_test_name


def is_sensitive_path(rel_path: str, patterns: list[str]) -> bool:
    norm = rel_path.replace("\\", "/")
    basename = norm.rsplit("/", 1)[-1]
    return any(
        fnmatch.fnmatch(basename, p) or fnmatch.fnmatch(norm, p) for p in patterns
    )


def resolve_safe_test_path(
    project_root: Path,
    target_test_file: str,
    settings: Settings,
) -> tuple[str, Path]:
    try:
        norm = normalize_relative_path(target_test_file)
        resolved = resolve_safe_path(project_root, norm)
    except PathTraversalError as exc:
        raise TestValidationError(str(exc), status_code=403) from exc

    if is_sensitive_path(norm, settings.sensitive_file_patterns):
        raise TestValidationError(
            f"Test path '{norm}' matches a sensitive/protected file pattern.",
            status_code=403,
        )

    if not is_valid_test_path(norm):
        raise TestValidationError(
            f"Test path '{norm}' must be a Python file in a test directory "
            "or follow test_*.py / *_test.py naming.",
            status_code=400,
        )
    return norm, resolved


def scan_test_ast_safety(test_code: str) -> tuple[bool, list[TestSafetyFinding], list[str]]:
    """Run ast.parse and heuristic AST safety checks on generated test code."""
    findings: list[TestSafetyFinding] = []
    errors: list[str] = []

    try:
        tree = ast.parse(test_code)
    except SyntaxError as exc:
        errors.append(f"Generated test has syntax error: {exc.msg} (line {exc.lineno}).")
        return False, findings, errors

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in _FORBIDDEN_IMPORTS:
                    findings.append(
                        TestSafetyFinding(
                            rule="forbidden_import",
                            line=node.lineno,
                            message=f"Forbidden import '{alias.name}' in generated test.",
                        )
                    )
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").split(".")[0]
            if mod in _FORBIDDEN_IMPORTS:
                findings.append(
                    TestSafetyFinding(
                        rule="forbidden_import",
                        line=node.lineno,
                        message=f"Forbidden import from '{node.module}' in generated test.",
                    )
                )
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in _FORBIDDEN_BUILTINS:
                findings.append(
                    TestSafetyFinding(
                        rule="forbidden_builtin",
                        line=node.lineno,
                        message=f"Forbidden builtin call '{node.func.id}()'.",
                    )
                )
            elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
                pair = (node.func.value.id, node.func.attr)
                if pair in _FORBIDDEN_ATTR_CALLS:
                    findings.append(
                        TestSafetyFinding(
                            rule="forbidden_call",
                            line=node.lineno,
                            message=f"Forbidden call '{pair[0]}.{pair[1]}()'.",
                        )
                    )
                elif node.func.attr == "unlink":
                    findings.append(
                        TestSafetyFinding(
                            rule="forbidden_unlink",
                            line=node.lineno,
                            message=(
                                "File deletion via '.unlink()' is not permitted "
                                "in generated tests."
                            ),
                        )
                    )
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            low = node.value.lower()
            if any(tok in low for tok in (".env", "id_rsa")):
                findings.append(
                    TestSafetyFinding(
                        rule="secret_path_reference",
                        line=node.lineno,
                        message=f"Suspicious secret/env path reference '{node.value}'.",
                    )
                )

    for sf in findings:
        errors.append(f"[{sf.rule}] line {sf.line}: {sf.message}")
    return True, findings, errors


def check_target_symbol_referenced(test_code: str, affected_symbol: str | None) -> bool:
    if not affected_symbol:
        return True
    short_name = affected_symbol.split(".")[-1]
    return short_name in test_code


def validate_generated_tests(
    *,
    project_root: Path,
    target_test_file: str,
    test_code: str,
    affected_symbol: str | None,
    settings: Settings,
) -> tuple[str, bool, TestValidationResult]:
    """Validate path containment, AST syntax, heuristic safety, and target symbol usage."""
    errors: list[str] = []
    warnings: list[str] = []

    norm_path, resolved = resolve_safe_test_path(project_root, target_test_file, settings)
    file_exists = resolved.exists()
    if file_exists:
        warnings.append(
            f"Target test file '{norm_path}' already exists; explicit review required "
            "or a new non-colliding filename will be used."
        )

    syntax_ok, safety_findings, scan_errors = scan_test_ast_safety(test_code)
    errors.extend(scan_errors)

    exercises_symbol = check_target_symbol_referenced(test_code, affected_symbol)
    if not exercises_symbol:
        errors.append(
            f"Generated tests do not reference target symbol '{affected_symbol}'."
        )

    return (
        norm_path,
        file_exists,
        TestValidationResult(
            valid=len(errors) == 0,
            errors=errors,
            warnings=warnings,
            safety_findings=safety_findings,
            syntax_checked=syntax_ok,
            exercises_target_symbol=exercises_symbol,
            file_exists_already=file_exists,
        ),
    )
