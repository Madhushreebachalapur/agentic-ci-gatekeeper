"""Deterministic verification of finding evidence against real file bytes."""

from __future__ import annotations

import logging
from pathlib import Path

from app.models.finding_schemas import RawFinding
from app.utils.path_security import normalize_relative_path, resolve_safe_path

logger = logging.getLogger(__name__)


class LineVerifier:
    """Verifies that cited code snippets exist at or near cited line numbers in project files."""

    def __init__(self, project_root: str | Path) -> None:
        self.project_root = Path(project_root).resolve()

    def verify_finding(self, finding: RawFinding) -> tuple[bool, int | None, int | None, str]:
        """Verify cited line numbers and evidence snippet.

        Returns:
            (line_verified, verified_start, verified_end, verification_note)
        """
        evidence = (finding.evidence or "").strip()
        if not evidence:
            return False, finding.line_start, finding.line_end, "No evidence snippet cited"

        try:
            rel_norm = normalize_relative_path(finding.file_path)
            abs_path = resolve_safe_path(self.project_root, rel_norm)
        except Exception as exc:
            return False, finding.line_start, finding.line_end, f"Invalid path traversal: {exc}"

        if not abs_path.is_file():
            msg = f"File not found: {finding.file_path}"
            return False, finding.line_start, finding.line_end, msg

        try:
            content = abs_path.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            return False, finding.line_start, finding.line_end, f"Failed to read file: {exc}"

        lines = content.splitlines()
        total_lines = len(lines)

        evidence_lines = [line.strip() for line in evidence.splitlines() if line.strip()]
        if not evidence_lines:
            return False, finding.line_start, finding.line_end, "Empty evidence lines"

        first_needle = evidence_lines[0]

        # 1. Exact or near check at cited line_start
        if finding.line_start is not None and 1 <= finding.line_start <= total_lines:
            # Check window around cited line
            start_search = max(0, finding.line_start - 3)
            end_search = min(total_lines, (finding.line_end or finding.line_start) + 3)
            for idx in range(start_search, end_search):
                if first_needle in lines[idx]:
                    actual_start = idx + 1
                    actual_end = actual_start + len(evidence_lines) - 1
                    return True, actual_start, actual_end, "Evidence verified near cited line"

        # 2. Global search in file if cited line was inaccurate or missing
        for idx, line_text in enumerate(lines):
            if first_needle in line_text:
                actual_start = idx + 1
                actual_end = actual_start + len(evidence_lines) - 1
                msg = f"Evidence found at line {actual_start} (corrected)"
                return True, actual_start, actual_end, msg

        return False, finding.line_start, finding.line_end, "Evidence snippet not found in file"
