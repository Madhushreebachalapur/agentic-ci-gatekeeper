"""Read-only Git repository inspection service."""

import logging
import re
import shutil
import subprocess
from pathlib import Path

from app.models.context_schemas import LineRange
from app.models.schemas import (
    GitDiffResponse,
    GitFileChange,
    GitStatusCounts,
    GitStatusResponse,
)
from app.utils.exceptions import GitIntegrationError
from app.utils.path_security import normalize_relative_path, resolve_safe_path

logger = logging.getLogger(__name__)
HUNK_HEADER_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


class GitService:
    """Executes strictly read-only Git inspection commands scoped to a project root."""

    def is_git_available(self) -> bool:
        return shutil.which("git") is not None

    def _run_git(self, project_root: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
        git_exe = shutil.which("git")
        if not git_exe:
            raise GitIntegrationError("Git executable was not found on PATH.")
        return subprocess.run(  # noqa: S603
            [git_exe, *args],
            cwd=str(project_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )

    def inspect_repository(self, project_root: Path) -> GitStatusResponse:
        if not self.is_git_available():
            return GitStatusResponse(
                git_available=False,
                is_git_repo=False,
                message="Git executable was not found on PATH.",
            )

        inside_proc = self._run_git(project_root, ["rev-parse", "--is-inside-work-tree"])
        if inside_proc.returncode != 0 or inside_proc.stdout.strip().lower() != "true":
            return GitStatusResponse(
                git_available=True,
                is_git_repo=False,
                message="Selected directory is not a Git repository.",
            )

        branch_proc = self._run_git(project_root, ["branch", "--show-current"])
        branch_name = branch_proc.stdout.strip()
        detached = False
        if not branch_name:
            sha_proc = self._run_git(project_root, ["rev-parse", "--short", "HEAD"])
            if sha_proc.returncode == 0 and sha_proc.stdout.strip():
                branch_name = f"HEAD detached @ {sha_proc.stdout.strip()}"
                detached = True
            else:
                branch_name = "HEAD (unborn)"

        status_proc = self._run_git(
            project_root,
            ["status", "--porcelain=v1", "-z", "--untracked-files=all"],
        )
        if status_proc.returncode != 0:
            raise GitIntegrationError(
                f"Failed to read Git status: {status_proc.stderr.strip() or 'unknown error'}"
            )

        files, counts = self._parse_porcelain_z(status_proc.stdout)
        return GitStatusResponse(
            git_available=True,
            is_git_repo=True,
            branch=branch_name,
            detached_head=detached,
            is_dirty=len(files) > 0,
            counts=counts,
            files=files,
        )

    def get_file_diff(
        self, project_root: Path, relative_path: str, *, staged: bool = False
    ) -> GitDiffResponse:
        status = self.inspect_repository(project_root)
        if not status.git_available:
            raise GitIntegrationError("Git executable is not available.")
        if not status.is_git_repo:
            raise GitIntegrationError("Active project is not a Git repository.")

        # Validate path stays inside project root (blocks traversal/symlinks)
        resolve_safe_path(project_root, relative_path, allow_root=False)
        clean_rel = normalize_relative_path(relative_path)

        args = ["diff", "--no-color"]
        if staged:
            args.append("--cached")
        args.extend(["--", clean_rel])

        diff_proc = self._run_git(project_root, args)
        if diff_proc.returncode != 0:
            raise GitIntegrationError(
                f"Unable to inspect diff for '{clean_rel}': {diff_proc.stderr.strip()}"
            )

        diff_text = diff_proc.stdout
        if not diff_text.strip():
            # Check if untracked file — show honest status message rather than fabricating diff
            matching = [f for f in status.files if f.path == clean_rel]
            if matching and matching[0].status_label == "untracked":
                return GitDiffResponse(
                    path=clean_rel,
                    staged=staged,
                    has_diff=False,
                    diff="",
                    message="File is untracked in Git (no baseline diff available).",
                )
            return GitDiffResponse(
                path=clean_rel,
                staged=staged,
                has_diff=False,
                diff="",
                message="No diff changes detected for this selection.",
            )

        return GitDiffResponse(
            path=clean_rel,
            staged=staged,
            has_diff=True,
            diff=diff_text,
        )

    def get_changed_line_ranges(
        self, project_root: Path, relative_path: str, *, staged: bool = False
    ) -> list[LineRange]:
        """Parse added/modified target line ranges from read-only `git diff -U0`."""
        status = self.inspect_repository(project_root)
        if not status.git_available or not status.is_git_repo:
            return []

        resolve_safe_path(project_root, relative_path, allow_root=False)
        clean_rel = normalize_relative_path(relative_path)

        args = ["diff", "--no-color", "-U0"]
        if staged:
            args.append("--cached")
        args.extend(["--", clean_rel])

        proc = self._run_git(project_root, args)
        if proc.returncode != 0 or not proc.stdout:
            return []

        ranges: list[LineRange] = []
        for line in proc.stdout.splitlines():
            match = HUNK_HEADER_RE.match(line)
            if not match:
                continue
            start = int(match.group(1))
            count = int(match.group(2)) if match.group(2) is not None else 1
            if count <= 0:
                ranges.append(LineRange(start_line=max(1, start), end_line=max(1, start)))
            else:
                ranges.append(LineRange(start_line=start, end_line=start + count - 1))
        return ranges

    def get_combined_diff(
        self, project_root: Path, relative_path: str
    ) -> tuple[str, list[LineRange]]:
        """Return staged + unstaged unified diff and changed line ranges for a file."""
        staged_diff = self.get_file_diff(project_root, relative_path, staged=True)
        unstaged_diff = self.get_file_diff(project_root, relative_path, staged=False)
        parts = [d.diff.strip() for d in (staged_diff, unstaged_diff) if d.has_diff]
        combined_text = "\n\n".join(parts)

        line_ranges = self.get_changed_line_ranges(project_root, relative_path, staged=True)
        line_ranges.extend(
            self.get_changed_line_ranges(project_root, relative_path, staged=False)
        )
        return combined_text, line_ranges

    @staticmethod
    def _parse_porcelain_z(raw_output: str) -> tuple[list[GitFileChange], GitStatusCounts]:
        files: list[GitFileChange] = []
        counts = GitStatusCounts()
        if not raw_output:
            return files, counts

        entries = raw_output.split("\x00")
        idx = 0
        while idx < len(entries):
            entry = entries[idx]
            idx += 1
            if not entry or len(entry) < 4:
                continue

            x_code = entry[0]
            y_code = entry[1]
            path = entry[3:]

            # Rename/copy entries in -z mode consume an extra NUL-terminated path token
            if x_code in ("R", "C") or y_code in ("R", "C"):
                if idx < len(entries):
                    idx += 1

            staged = x_code not in (" ", "?")
            unstaged = y_code != " "

            if x_code == "?" and y_code == "?":
                label = "untracked"
                counts.untracked += 1
            elif "U" in (x_code, y_code) or (x_code == "A" and y_code == "A") or (
                x_code == "D" and y_code == "D"
            ):
                label = "conflicted"
                counts.conflicted += 1
            elif x_code == "R" or y_code == "R":
                label = "renamed"
                counts.renamed += 1
            elif x_code == "D" or y_code == "D":
                label = "deleted"
                counts.deleted += 1
            elif x_code == "A":
                label = "added"
            else:
                label = "modified"
                counts.modified += 1

            if staged:
                counts.staged += 1

            files.append(
                GitFileChange(
                    path=path.replace("\\", "/"),
                    index_status=x_code,
                    worktree_status=y_code,
                    status_label=label,
                    staged=staged,
                    unstaged=unstaged,
                )
            )

        return files, counts
