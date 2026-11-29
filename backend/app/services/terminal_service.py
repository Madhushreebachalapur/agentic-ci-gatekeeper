"""Sandboxed, allowlisted terminal runner strictly scoped to the active project root."""

import logging
import os
import shlex
import shutil
import subprocess
import time
from pathlib import Path

from app.config.settings import Settings
from app.models.schemas import TerminalExecuteResponse
from app.utils.exceptions import TerminalCommandRejectedError
from app.utils.path_security import resolve_safe_path

logger = logging.getLogger(__name__)

FORBIDDEN_SHELL_TOKENS = ("|", "||", "&&", ";", ">", ">>", "<", "<<", "`", "$(", "\n", "\r")
ALLOWED_GIT_SUBCOMMANDS = frozenset({"status", "branch", "log", "diff", "rev-parse", "show"})
ALLOWED_RUFF_SUBCOMMANDS = frozenset({"check", "version", "--version"})
MAX_OUTPUT_CHARS = 32_000


class TerminalService:
    """Controlled read-only / inspection terminal scoped to the project root."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def execute(self, project_root: Path, raw_command: str) -> TerminalExecuteResponse:
        if not self.settings.terminal_enabled:
            raise TerminalCommandRejectedError("Terminal execution is disabled by configuration.")

        command = raw_command.strip()
        if not command:
            raise TerminalCommandRejectedError("Command cannot be empty.")

        for token in FORBIDDEN_SHELL_TOKENS:
            if token in command:
                raise TerminalCommandRejectedError(
                    f"Shell chaining/redirection token '{token}' is blocked in the Phase 1 sandbox."
                )

        try:
            tokens = shlex.split(command, posix=(os.name != "nt"))
        except ValueError as exc:
            raise TerminalCommandRejectedError(f"Invalid command syntax: {exc}") from exc

        if not tokens:
            raise TerminalCommandRejectedError("Command cannot be empty.")

        # Strip surrounding quotes on Windows shlex if present
        tokens = [
            t[1:-1] if len(t) >= 2 and t[0] == t[-1] and t[0] in "\"'" else t
            for t in tokens
        ]
        cmd = tokens[0].lower()
        args = tokens[1:]

        start = time.perf_counter()

        if cmd == "help":
            stdout = (
                "Phase 1 Sandboxed Terminal (scoped strictly to active project root).\n"
                "Allowed commands:\n"
                "  pwd                       Print active project root\n"
                "  ls [rel_dir] / dir        List files inside project root\n"
                "  cat <rel_file> / type     Print a UTF-8 file inside project root\n"
                "  echo <text>               Echo text\n"
                "  git <status|branch|log|diff|rev-parse>  Read-only Git inspection\n"
                "  python --version          Show Python version\n"
                "  node --version            Show Node.js version\n"
                "  ruff check [rel_path]     Run Ruff linter (if installed)\n"
                "  pytest [rel_path]         Run Pytest tests inside project root (if installed)\n"
            )
            return self._response(command, project_root, 0, stdout, "", start)

        if cmd == "pwd":
            return self._response(command, project_root, 0, f"{project_root}\n", "", start)

        if cmd == "echo":
            return self._response(command, project_root, 0, " ".join(args) + "\n", "", start)

        if cmd in ("ls", "dir"):
            return self._builtin_ls(command, project_root, args, start)

        if cmd in ("cat", "type"):
            return self._builtin_cat(command, project_root, args, start)

        if cmd == "git":
            return self._run_git(command, project_root, args, start)

        if cmd in ("python", "python3"):
            if args not in (["--version"], ["-V"]):
                raise TerminalCommandRejectedError(
                    "Only 'python --version' is permitted in the Phase 1 sandbox."
                )
            exe = shutil.which("python") or shutil.which("python3")
            if not exe:
                raise TerminalCommandRejectedError("Python executable not found on PATH.")
            return self._run_subprocess(command, project_root, [exe, *args], start)

        if cmd == "node":
            if args not in (["--version"], ["-v"]):
                raise TerminalCommandRejectedError(
                    "Only 'node --version' is permitted in the Phase 1 sandbox."
                )
            exe = shutil.which("node")
            if not exe:
                raise TerminalCommandRejectedError("Node.js executable not found on PATH.")
            return self._run_subprocess(command, project_root, [exe, *args], start)

        if cmd == "ruff":
            if not args or args[0] not in ALLOWED_RUFF_SUBCOMMANDS:
                raise TerminalCommandRejectedError(
                    "Only 'ruff check [path]' or 'ruff --version' is permitted."
                )
            exe = shutil.which("ruff")
            if not exe:
                raise TerminalCommandRejectedError(
                    "Ruff is not installed in the backend environment."
                )
            self._validate_relative_path_args(project_root, args[1:])
            return self._run_subprocess(command, project_root, [exe, *args], start)

        if cmd == "pytest":
            exe = shutil.which("pytest")
            if not exe:
                raise TerminalCommandRejectedError(
                    "Pytest is not installed in the backend environment."
                )
            self._validate_relative_path_args(project_root, args)
            return self._run_subprocess(command, project_root, [exe, *args], start)

        raise TerminalCommandRejectedError(
            f"Command '{tokens[0]}' is not in the Phase 1 sandbox allowlist. "
            "Type 'help' to list allowed commands."
        )

    def _builtin_ls(
        self, command: str, project_root: Path, args: list[str], start: float
    ) -> TerminalExecuteResponse:
        target = project_root
        non_flag_args = [a for a in args if not a.startswith("-")]
        if non_flag_args:
            target = resolve_safe_path(project_root, non_flag_args[0], allow_root=True)
        if not target.exists() or not target.is_dir():
            return self._response(
                command, project_root, 1, "", f"Not a directory: {target}\n", start
            )

        entries = sorted(
            os.scandir(target),
            key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()),
        )
        lines = [
            f"{e.name}/" if e.is_dir(follow_symlinks=False) else e.name
            for e in entries
        ]
        out = "\n".join(lines) + ("\n" if lines else "")
        return self._response(command, project_root, 0, out, "", start)

    def _builtin_cat(
        self, command: str, project_root: Path, args: list[str], start: float
    ) -> TerminalExecuteResponse:
        if len(args) != 1:
            raise TerminalCommandRejectedError("Usage: cat <project-relative-file>")
        target = resolve_safe_path(project_root, args[0], allow_root=False)
        if not target.exists() or target.is_dir():
            return self._response(
                command, project_root, 1, "", f"File not found: {args[0]}\n", start
            )
        raw = target.read_bytes()
        if b"\x00" in raw[:8192]:
            return self._response(
                command, project_root, 1, "", "Binary file cannot be printed.\n", start
            )
        if len(raw) > self.settings.max_file_size_bytes:
            return self._response(command, project_root, 1, "", "File exceeds size limit.\n", start)
        text = raw.decode("utf-8", errors="replace")
        return self._response(command, project_root, 0, text, "", start)

    def _run_git(
        self, command: str, project_root: Path, args: list[str], start: float
    ) -> TerminalExecuteResponse:
        if not args or args[0] not in ALLOWED_GIT_SUBCOMMANDS:
            allowed = sorted(ALLOWED_GIT_SUBCOMMANDS)
            raise TerminalCommandRejectedError(
                f"Git subcommand is restricted to read-only inspection: {allowed}"
            )
        exe = shutil.which("git")
        if not exe:
            raise TerminalCommandRejectedError("Git executable not found on PATH.")
        # Block flags that can spawn external programs or write
        for arg in args:
            if arg.startswith("--exec") or arg.startswith("--upload-pack") or arg.startswith("-c"):
                raise TerminalCommandRejectedError(f"Git flag '{arg}' is blocked in sandbox mode.")
        return self._run_subprocess(command, project_root, [exe, *args], start)

    def _validate_relative_path_args(self, project_root: Path, args: list[str]) -> None:
        for arg in args:
            if arg.startswith("-"):
                if arg.startswith("--rootdir") or arg.startswith("--confcutdir"):
                    raise TerminalCommandRejectedError(f"Flag '{arg}' is blocked in sandbox mode.")
                continue
            resolve_safe_path(project_root, arg, allow_root=True)

    def _run_subprocess(
        self, command: str, project_root: Path, argv: list[str], start: float
    ) -> TerminalExecuteResponse:
        try:
            proc = subprocess.run(  # noqa: S603
                argv,
                cwd=str(project_root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.settings.terminal_timeout_seconds,
                check=False,
            )
            stdout = proc.stdout[:MAX_OUTPUT_CHARS]
            stderr = proc.stderr[:MAX_OUTPUT_CHARS]
            return self._response(command, project_root, proc.returncode, stdout, stderr, start)
        except subprocess.TimeoutExpired:
            return self._response(
                command,
                project_root,
                124,
                "",
                f"Command timed out after {self.settings.terminal_timeout_seconds}s.\n",
                start,
            )

    @staticmethod
    def _response(
        command: str,
        project_root: Path,
        exit_code: int,
        stdout: str,
        stderr: str,
        start: float,
    ) -> TerminalExecuteResponse:
        duration_ms = int((time.perf_counter() - start) * 1000)
        return TerminalExecuteResponse(
            command=command,
            cwd=str(project_root),
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
            duration_ms=duration_ms,
        )
