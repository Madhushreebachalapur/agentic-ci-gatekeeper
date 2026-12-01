"""Server-side Patch Eligibility Gate calling Phase 4 Risk, Policy, and Approval engines."""

from __future__ import annotations

from app.models.finding_schemas import Finding
from app.models.patch_schemas import EligibilityResult
from app.models.risk_schemas import (
    ApprovalRecord,
    PolicyDecision,
    RiskAssessment,
)

_ELIGIBLE_REVIEW_STATUSES = {"confirmed", "plausible"}


class PatchEligibilityService:
    """Enforces server-side eligibility and hard-safety gates for patch generation & apply.

    Design Decision:
    Findings that are BLOCKED or carry any hard-safety flag (CRITICAL risk,
    destructive_operation, database_schema, sensitive_area/auth, infrastructure)
    are refused patch generation entirely rather than generating a 'view-only' patch.
    This keeps the non-overridable safety boundary simple and unambiguous.
    """

    def check_eligibility(
        self,
        *,
        finding: Finding,
        assessment: RiskAssessment | None,
        policy: PolicyDecision | None,
        approval: ApprovalRecord | None,
    ) -> EligibilityResult:
        reasons: list[str] = []
        hard_blocked = False
        requires_finding_approval = False

        # 1. Reviewer verification & status check
        if finding.status != "accepted":
            reasons.append(
                f"Finding status is '{finding.status}'; only accepted findings are eligible."
            )
        if finding.review_status not in _ELIGIBLE_REVIEW_STATUSES:
            reasons.append(
                f"Finding review_status is '{finding.review_status}'; "
                "must be 'confirmed' or 'plausible' (not speculative, rejected, or inconclusive)."
            )

        # 2. Staleness check
        if approval is not None and (approval.state == "STALE" or approval.is_stale):
            reasons.append(
                approval.stale_reason
                or "Finding approval record is STALE; re-run analysis before generating a patch."
            )

        # 3. Require Phase 4 Risk & Policy records
        if assessment is None or policy is None:
            reasons.append(
                "Phase 4 risk assessment and policy decision are required before patch generation."
            )
            return EligibilityResult(
                eligible=False,
                reasons=reasons,
                hard_blocked=False,
                requires_finding_approval=False,
            )

        # 4. Non-overridable BLOCK & hard-safety flags
        if policy.outcome == "BLOCK" or policy.hard_block:
            hard_blocked = True
            reasons.append(
                f"Policy outcome is BLOCK ({policy.reason}). "
                "Blocked findings cannot generate or apply automated patches."
            )

        if assessment.risk_level == "CRITICAL":
            hard_blocked = True
            reasons.append(
                "CRITICAL risk findings are barred from automated patch generation."
            )

        flags = assessment.impact_flags
        if flags.destructive_operation:
            hard_blocked = True
            reasons.append(
                "Hard safety rule: findings involving destructive operations "
                "cannot generate patches."
            )
        if flags.database_schema:
            hard_blocked = True
            reasons.append(
                "Hard safety rule: findings involving database schema/DDL cannot generate patches."
            )
        if flags.sensitive_area:
            hard_blocked = True
            reasons.append(
                "Hard safety rule: findings in sensitive areas (auth/crypto/secrets/payments) "
                "cannot generate patches."
            )
        if flags.infrastructure:
            hard_blocked = True
            reasons.append(
                "Hard safety rule: findings involving infrastructure/CI/CD cannot generate patches."
            )

        # 5. HITL Finding Approval gate for REQUIRE_REVIEW / REQUIRE_APPROVAL
        if policy.outcome in {"REQUIRE_REVIEW", "REQUIRE_APPROVAL"}:
            requires_finding_approval = True
            if approval is None:
                reasons.append(
                    f"Policy '{policy.outcome}' requires an approved finding decision first."
                )
            elif approval.state != "APPROVED":
                reasons.append(
                    f"Policy '{policy.outcome}' requires the finding to be APPROVED first "
                    f"(current state: {approval.state})."
                )

        eligible = len(reasons) == 0
        return EligibilityResult(
            eligible=eligible,
            reasons=reasons,
            hard_blocked=hard_blocked,
            requires_finding_approval=requires_finding_approval,
        )
