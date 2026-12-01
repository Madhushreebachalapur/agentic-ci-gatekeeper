"""Deterministic Commit Gate Service (NO LLM involvement; never commits/stages/pushes)."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException, status

from app.config.settings import Settings
from app.models.finding_schemas import Finding
from app.models.gate_schemas import (
    CommitGateReport,
    GateCheckResult,
    GateEvaluateRequest,
    GateOutcome,
)
from app.models.patch_schemas import PatchProposal
from app.models.risk_schemas import ApprovalRecord, PolicyDecision, RiskAssessment
from app.models.test_schemas import TestProposal, ValidationRun
from app.patch_engine.validator import compute_sha256
from app.risk_engine.scoring_config import SCORING_RULES_VERSION
from app.services.audit_service import AuditService
from app.services.database import DatabaseService

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("openai_key_pattern", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("google_api_key_pattern", re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b")),
    ("aws_access_key_pattern", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    (
        "private_key_header",
        re.compile(r"-----BEGIN\s+(?:RSA|EC|OPENSSH|DSA)?\s*PRIVATE KEY-----"),
    ),
    (
        "hardcoded_secret_assignment",
        re.compile(
            r"(?:api_key|secret_key|password|token)\s*=\s*['\"][A-Za-z0-9_\-!@#$%^&*]{8,}['\"]",
            re.IGNORECASE,
        ),
    ),
)


class CommitGateService:
    """Evaluates deterministic release/commit readiness from persisted evidence only."""

    def __init__(
        self,
        *,
        settings: Settings,
        db: DatabaseService,
        audit_service: AuditService,
    ) -> None:
        self.settings = settings
        self.db = db
        self.audit_service = audit_service

    def _scan_files_for_secrets(
        self, project_root: Path, rel_paths: set[str]
    ) -> list[str]:
        hits: list[str] = []
        for rel in sorted(rel_paths):
            fpath = project_root / rel
            if not fpath.is_file():
                continue
            try:
                lines = fpath.read_text(encoding="utf-8", errors="ignore").splitlines()
            except OSError:
                continue
            for idx, line in enumerate(lines, start=1):
                for rule_name, pattern in _SECRET_PATTERNS:
                    if pattern.search(line):
                        # Never log or return the matched secret value
                        hits.append(f"{rel}:{idx} matched {rule_name}")
        return hits

    def evaluate(
        self,
        *,
        project_root: Path,
        request: GateEvaluateRequest,
    ) -> CommitGateReport:
        run_dict = self.db.get_analysis_run(request.run_id)
        if not run_dict:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Analysis run '{request.run_id}' not found.",
            )

        findings = [Finding(**f) for f in run_dict.get("findings", [])]
        risk_rows = {r["finding_id"]: r for r in self.db.get_run_risk_rows(request.run_id)}
        approval_rows = {
            a["finding_id"]: ApprovalRecord(**a)
            for a in self.db.get_run_approval_rows(request.run_id)
        }
        patches = [PatchProposal(**p) for p in self.db.get_patches_for_run(request.run_id)]
        test_props = [
            TestProposal(**t)
            for t in self.db.list_test_proposals(run_id=request.run_id, limit=200)
        ]
        validations = [
            ValidationRun(**v)
            for v in self.db.list_validation_runs(run_id=request.run_id, limit=200)
        ]

        checks: list[GateCheckResult] = []
        blocking_reasons: list[str] = []
        review_reasons: list[str] = []
        warnings: list[str] = []

        # 1. Policy & Hard-Safety Check
        blocked_findings: list[str] = []
        escalated_findings: list[str] = []
        for f in findings:
            rr = risk_rows.get(f.finding_id)
            if not rr:
                continue
            assessment = RiskAssessment(**rr["assessment"])
            policy = PolicyDecision(**rr["policy"])
            if (
                policy.outcome == "BLOCK"
                or policy.hard_block
                or assessment.risk_level == "CRITICAL"
                or assessment.impact_flags.destructive_operation
            ):
                blocked_findings.append(f"{f.file_path}:{f.title} ({policy.outcome})")
            elif (
                assessment.risk_level == "HIGH"
                or assessment.impact_flags.sensitive_area
                or assessment.impact_flags.database_schema
                or assessment.impact_flags.infrastructure
            ):
                escalated_findings.append(f"{f.file_path}:{f.title} ({assessment.risk_level})")

            appr = approval_rows.get(f.finding_id)
            if appr and appr.state == "STALE":
                blocked_findings.append(f"{f.file_path}:{f.title} (finding approval STALE)")

        if blocked_findings:
            msg = "Blocked/critical/destructive/stale findings present: " + "; ".join(
                blocked_findings
            )
            blocking_reasons.append(msg)
            checks.append(
                GateCheckResult(
                    check_id="policy_hard_safety",
                    name="Policy & Hard Safety",
                    status="fail",
                    evidence=msg,
                    blocking=True,
                )
            )
        else:
            checks.append(
                GateCheckResult(
                    check_id="policy_hard_safety",
                    name="Policy & Hard Safety",
                    status="pass",
                    evidence=(
                        f"Checked {len(findings)} findings; "
                        "no BLOCK/CRITICAL/destructive issues."
                    ),
                )
            )

        # 2. Patch & Test Proposal Approval/Staleness Check
        unready_patches = [
            f"{p.file_path} ({p.status})"
            for p in patches
            if p.status in ("PENDING_REVIEW", "GENERATED", "STALE", "FAILED")
        ]
        unready_tests = [
            f"{t.target_test_file} ({t.status})"
            for t in test_props
            if t.status in ("PENDING_REVIEW", "GENERATED", "STALE", "FAILED")
        ]
        if unready_patches or unready_tests:
            parts = []
            if unready_patches:
                parts.append("Patches: " + ", ".join(unready_patches))
            if unready_tests:
                parts.append("Tests: " + ", ".join(unready_tests))
            msg = "Unapproved or stale artifacts: " + " | ".join(parts)
            blocking_reasons.append(msg)
            checks.append(
                GateCheckResult(
                    check_id="artifact_approvals",
                    name="Patch & Test Approvals",
                    status="fail",
                    evidence=msg,
                    blocking=True,
                )
            )
        else:
            checks.append(
                GateCheckResult(
                    check_id="artifact_approvals",
                    name="Patch & Test Approvals",
                    status="pass",
                    evidence=(
                        f"All {len(patches)} patches and {len(test_props)} test proposals "
                        "are approved/applied/clean."
                    ),
                )
            )

        # 3. Applied Patch Validation & Fresh File Hash Check
        applied_patches = [p for p in patches if p.status == "APPLIED"]
        val_fail_msgs: list[str] = []
        val_inconclusive_msgs: list[str] = []

        for ap in applied_patches:
            matching_vals = [
                v for v in validations if v.patch_id == ap.patch_id or v.finding_id == ap.finding_id
            ]
            if not matching_vals:
                val_fail_msgs.append(f"Patch for {ap.file_path} applied without validation.")
                continue
            latest_val = matching_vals[0]
            if latest_val.outcome in ("FAIL", "NOT_RUN", "REGRESSION_DETECTED"):
                val_fail_msgs.append(
                    f"Validation for {ap.file_path} is {latest_val.outcome}."
                )
                continue
            if latest_val.outcome == "INCONCLUSIVE":
                val_inconclusive_msgs.append(
                    f"Validation for {ap.file_path} is INCONCLUSIVE."
                )

            # Verify tested_file_hashes still match disk
            for rel_file, expected_hash in latest_val.tested_file_hashes.items():
                disk_file = project_root / rel_file
                if not disk_file.is_file():
                    val_fail_msgs.append(
                        f"Validated file '{rel_file}' is missing from disk (stale evidence)."
                    )
                    break
                actual_hash = compute_sha256(disk_file.read_bytes())
                if actual_hash != expected_hash:
                    val_fail_msgs.append(
                        f"Validation evidence out of date: '{rel_file}' modified after validation."
                    )
                    break

        if not applied_patches and validations:
            latest_val = validations[0]
            if latest_val.outcome in ("FAIL", "NOT_RUN", "REGRESSION_DETECTED"):
                val_fail_msgs.append(f"Latest validation outcome is {latest_val.outcome}.")
            elif latest_val.outcome == "INCONCLUSIVE":
                val_inconclusive_msgs.append("Latest validation outcome is INCONCLUSIVE.")
            for rel_file, expected_hash in latest_val.tested_file_hashes.items():
                disk_file = project_root / rel_file
                if (
                    not disk_file.is_file()
                    or compute_sha256(disk_file.read_bytes()) != expected_hash
                ):
                    val_fail_msgs.append(
                        f"Validation evidence out of date: '{rel_file}' modified after validation."
                    )
                    break

        if val_fail_msgs:
            msg = "; ".join(val_fail_msgs)
            blocking_reasons.append(msg)
            checks.append(
                GateCheckResult(
                    check_id="validation_evidence",
                    name="Validation Evidence & Freshness",
                    status="fail",
                    evidence=msg,
                    blocking=True,
                )
            )
        elif val_inconclusive_msgs:
            msg = "; ".join(val_inconclusive_msgs)
            review_reasons.append(msg)
            checks.append(
                GateCheckResult(
                    check_id="validation_evidence",
                    name="Validation Evidence & Freshness",
                    status="warn",
                    evidence=msg,
                )
            )
        elif not applied_patches and not validations:
            msg = "No patches applied or validations run yet."
            warnings.append(msg)
            checks.append(
                GateCheckResult(
                    check_id="validation_evidence",
                    name="Validation Evidence & Freshness",
                    status="warn",
                    evidence=msg,
                )
            )
        else:
            checks.append(
                GateCheckResult(
                    check_id="validation_evidence",
                    name="Validation Evidence & Freshness",
                    status="pass",
                    evidence="All applied patches have fresh PASS validation evidence.",
                )
            )

        # 4. Secret-Pattern Scan in Changed/Patched Files
        changed_files = {f.file_path for f in findings} | {p.file_path for p in patches} | {
            t.target_test_file for t in test_props if t.status == "APPLIED"
        }
        secret_hits = self._scan_files_for_secrets(project_root, changed_files)
        if secret_hits:
            msg = "Potential secret pattern detected: " + "; ".join(secret_hits)
            blocking_reasons.append(msg)
            checks.append(
                GateCheckResult(
                    check_id="secret_scan",
                    name="Secret Pattern Scan",
                    status="fail",
                    evidence=msg,
                    blocking=True,
                )
            )
        else:
            checks.append(
                GateCheckResult(
                    check_id="secret_scan",
                    name="Secret Pattern Scan",
                    status="pass",
                    evidence=(
                        f"Scanned {len(changed_files)} changed file(s); "
                        "no secret patterns found."
                    ),
                )
            )

        # 5. Human Review Escalation
        if escalated_findings:
            msg = "High-risk / sensitive / DB / infra findings require human review: " + "; ".join(
                escalated_findings
            )
            review_reasons.append(msg)
            checks.append(
                GateCheckResult(
                    check_id="human_review_escalation",
                    name="Sensitive/High-Risk Review",
                    status="warn",
                    evidence=msg,
                )
            )
        else:
            checks.append(
                GateCheckResult(
                    check_id="human_review_escalation",
                    name="Sensitive/High-Risk Review",
                    status="pass",
                    evidence="No high-risk, sensitive, DB, or infra escalations.",
                )
            )

        outcome: GateOutcome
        if blocking_reasons:
            outcome = "BLOCKED"
            summary = f"Commit Gate BLOCKED ({len(blocking_reasons)} blocking check(s) failed)."
        elif review_reasons:
            outcome = "REQUIRES_HUMAN_REVIEW"
            summary = "Commit Gate REQUIRES HUMAN REVIEW before commit."
        elif warnings:
            outcome = "READY_WITH_WARNINGS"
            summary = f"Commit Gate READY WITH WARNINGS ({len(warnings)} warning(s))."
        else:
            outcome = "READY"
            summary = "Commit Gate READY: all deterministic checks and validations passed."

        report = CommitGateReport(
            run_id=request.run_id,
            outcome=outcome,
            summary=summary,
            checks=checks,
            blocking_reasons=blocking_reasons,
            review_reasons=review_reasons,
            warnings=warnings,
            evaluated_at=datetime.now(UTC),
        )
        self.db.save_commit_gate(report)
        self.audit_service.record_event(
            event_type="GATE_EVALUATED",
            run_id=request.run_id,
            finding_id=request.finding_id or "run-gate",
            actor=self.settings.reviewer_identity,
            rules_version=SCORING_RULES_VERSION,
            payload={"gate_id": report.gate_id, "outcome": report.outcome},
        )
        return report
