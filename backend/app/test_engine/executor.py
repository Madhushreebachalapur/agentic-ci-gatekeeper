"""Isolated, allowlisted pytest execution service (NOT a true OS/container sandbox)."""

from __future__ import annotations

import fnmatch
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from app.config.settings import Settings
from app.models.test_schemas import PytestSuiteRunResult, TestCaseResult

_EXCLUDED_COPY_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
}

_EXCLUDED_COPY_PATTERNS = (
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*secret*",
    "*credentials*",
    "*.token",
)


def build_scrubbed_env(temp_root: Path) -> dict[str, str]:
    """Build a minimal allowlisted environment with NO API keys or .env secrets."""
    env: dict[str, str] = {
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        "PYTHONIOENCODING": "utf-8",
        "HOME": str(temp_root),
        "USERPROFILE": str(temp_root),
        "TMP": str(temp_root),
        "TEMP": str(temp_root),
    }
    for key in ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC"):
        val = os.environ.get(key)
        if val:
            env[key] = val
    return env


def copy_project_isolated(source_root: Path, dest_root: Path) -> None:
    """Copy project into an isolated temp directory excluding .git, .env*, secrets, and venvs."""

    def _ignore(directory: str, names: list[str]) -> set[str]:
        ignored: set[str] = set()
        for name in names:
            if name in _EXCLUDED_COPY_DIRS:
                ignored.add(name)
                continue
            for pat in _EXCLUDED_COPY_PATTERNS:
                if fnmatch.fnmatch(name, pat):
                    ignored.add(name)
                    break
        return ignored

    shutil.copytree(source_root, dest_root, ignore=_ignore, dirs_exist_ok=True)


def _truncate_output(raw: str, max_bytes: int) -> tuple[str, bool]:
    encoded = raw.encode("utf-8", errors="replace")
    if len(encoded) <= max_bytes:
        return raw, False
    sliced = encoded[:max_bytes].decode("utf-8", errors="ignore")
    return sliced + "\n...[TRUNCATED]", True


def parse_junit_xml(xml_path: Path) -> tuple[int, int, int, int, int, list[TestCaseResult]]:
    """Parse pytest JUnit XML output into structured per-test outcomes and counts."""
    if not xml_path.exists():
        return 0, 0, 0, 0, 0, []

    tree = ET.parse(xml_path)  # noqa: S314 - local pytest junitxml output
    root = tree.getroot()
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))

    tests: list[TestCaseResult] = []
    passed = failed = errors = skipped = 0

    for suite in suites:
        for tc in suite.findall("testcase"):
            classname = tc.attrib.get("classname", "")
            name = tc.attrib.get("name", "unknown")
            nodeid = f"{classname}::{name}" if classname else name
            duration = float(tc.attrib.get("time", "0") or 0.0)

            failure_el = tc.find("failure")
            error_el = tc.find("error")
            skipped_el = tc.find("skipped")

            if failure_el is not None:
                outcome = "failed"
                failed += 1
                msg = failure_el.attrib.get("message", "")
                tb = failure_el.text or ""
            elif error_el is not None:
                outcome = "error"
                errors += 1
                msg = error_el.attrib.get("message", "")
                tb = error_el.text or ""
            elif skipped_el is not None:
                outcome = "skipped"
                skipped += 1
                msg = skipped_el.attrib.get("message", "")
                tb = ""
            else:
                outcome = "passed"
                passed += 1
                msg = ""
                tb = ""

            tests.append(
                TestCaseResult(
                    nodeid=nodeid,
                    name=name,
                    outcome=outcome,
                    duration_seconds=duration,
                    message=msg,
                    traceback=tb[:2000],
                )
            )

    collected = len(tests)
    return collected, passed, failed, errors, skipped, tests


class IsolatedPytestExecutor:
    """Runs allowlisted `python -m pytest` inside an isolated temp copy.

    Security Note:
    This provides temp-copy isolation and a scrubbed environment, NOT a true OS/container
    sandbox. Use a container (e.g., Docker) for stronger untrusted-code isolation.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._semaphore = threading.Semaphore(max(1, settings.test_exec_max_concurrency))

    def is_pytest_available(self) -> bool:
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "--version"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            return proc.returncode == 0
        except Exception:
            return False

    def run_in_temp_copy(
        self,
        *,
        project_root: Path,
        target_paths: list[str],
        override_files: dict[str, str] | None = None,
        timeout_seconds: int | None = None,
    ) -> PytestSuiteRunResult:
        if not target_paths:
            return PytestSuiteRunResult(
                status="not_run",
                error_message="No test paths provided.",
            )

        if not self.is_pytest_available():
            return PytestSuiteRunResult(
                status="not_run",
                error_message="pytest is not installed in the active Python environment.",
            )

        effective_timeout = timeout_seconds or self.settings.test_exec_timeout_seconds

        with self._semaphore, tempfile.TemporaryDirectory(prefix="gk_pytest_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            temp_repo = tmp_path / "repo"
            copy_project_isolated(project_root, temp_repo)

            if override_files:
                for rel, content in override_files.items():
                    dest = temp_repo / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_text(content, encoding="utf-8")

            junit_path = tmp_path / "junit.xml"
            cmd = [
                sys.executable,
                "-m",
                "pytest",
                *target_paths,
                f"--junitxml={junit_path}",
                "-q",
                "--no-header",
            ]
            env = build_scrubbed_env(tmp_path)

            start = time.monotonic()
            proc: subprocess.Popen[str] | None = None
            try:
                popen_kwargs: dict[str, object] = {
                    "cwd": str(temp_repo),
                    "env": env,
                    "stdout": subprocess.PIPE,
                    "stderr": subprocess.PIPE,
                    "text": True,
                }
                if os.name == "nt":
                    popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
                else:
                    popen_kwargs["start_new_session"] = True

                proc = subprocess.Popen(cmd, **popen_kwargs)  # type: ignore[arg-type]  # noqa: S603
                stdout_raw, stderr_raw = proc.communicate(timeout=effective_timeout)
                duration = round(time.monotonic() - start, 3)
            except subprocess.TimeoutExpired:
                if proc is not None:
                    proc.kill()
                    stdout_raw, stderr_raw = proc.communicate()
                else:
                    stdout_raw, stderr_raw = "", ""
                duration = round(time.monotonic() - start, 3)
                out_t, t1 = _truncate_output(stdout_raw, self.settings.test_exec_max_output_bytes)
                err_t, t2 = _truncate_output(stderr_raw, self.settings.test_exec_max_output_bytes)
                return PytestSuiteRunResult(
                    status="timeout",
                    duration_seconds=duration,
                    stdout=out_t,
                    stderr=err_t,
                    truncated=t1 or t2,
                    error_message=f"pytest timed out after {effective_timeout}s",
                )
            except Exception as exc:
                return PytestSuiteRunResult(
                    status="internal_error",
                    duration_seconds=round(time.monotonic() - start, 3),
                    error_message=f"Failed to execute pytest: {exc}",
                )

            out_t, t1 = _truncate_output(stdout_raw, self.settings.test_exec_max_output_bytes)
            err_t, t2 = _truncate_output(stderr_raw, self.settings.test_exec_max_output_bytes)
            collected, passed, failed, errors, skipped, tests = parse_junit_xml(junit_path)

            if collected == 0:
                run_status = "collection_error" if proc.returncode in (2, 3, 4) else "not_run"
                return PytestSuiteRunResult(
                    status=run_status,
                    exit_code=proc.returncode,
                    collected=0,
                    passed=0,
                    failed=0,
                    errors=errors,
                    skipped=0,
                    duration_seconds=duration,
                    stdout=out_t,
                    stderr=err_t,
                    truncated=t1 or t2,
                    tests=tests,
                    error_message=(
                        "Collection error during pytest run."
                        if run_status == "collection_error"
                        else "Zero tests were collected (cannot pass with 0 collected tests)."
                    ),
                )

            if errors > 0 or proc.returncode in (2, 3, 4):
                run_status = "collection_error"
            elif failed > 0 or proc.returncode != 0:
                run_status = "failed"
            else:
                run_status = "completed"

            return PytestSuiteRunResult(
                status=run_status,
                exit_code=proc.returncode,
                collected=collected,
                passed=passed,
                failed=failed,
                errors=errors,
                skipped=skipped,
                duration_seconds=duration,
                stdout=out_t,
                stderr=err_t,
                truncated=t1 or t2,
                tests=tests,
            )
