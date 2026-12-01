"""Deterministic Policy Decision Engine with non-overridable hard safety rules."""

from __future__ import annotations

from app.models.finding_schemas import Finding
from app.models.risk_schemas import PolicyDecision, PolicyOutcome, RiskAssessment


class PolicyEngine:
    """Maps (RiskAssessment, Finding verification) -> PolicyOutcome deterministically.

    Policy Matrix:
    - Hard Safety Rules (non-overridable):
      1. Destructive operation OR CRITICAL risk (75-100) -> BLOCK
      2. Database schema / Infrastructure / Sensitive area (auth/secrets/payments)
         -> minimum REQUIRE_APPROVAL (never ALLOW_AUTO_FIX)
      3. Unverified line, speculative/inconclusive review, or Low confidence
         -> never ALLOW_AUTO_FIX (routes to REQUIRE_REVIEW or higher)
    - Standard Matrix (when no hard block triggers):
      - HIGH risk (50-74) -> REQUIRE_APPROVAL
      - Public interface impact -> REQUIRE_APPROVAL
      - MEDIUM risk (25-49) -> REQUIRE_REVIEW
      - LOW risk (0-24) + confirmed + line_verified + High/Medium confidence + no impact flags
        -> ALLOW_AUTO_FIX (eligibility flag for Phase 5+; no code changes in Phase 4)
    """

    def evaluate(self, finding: Finding, assessment: RiskAssessment) -> PolicyDecision:
        flags = assessment.impact_flags
        hard_rules: list[str] = []

        # 1. Hard BLOCK rules (non-overridable)
        if flags.destructive_operation:
            hard_rules.append("HARD_BLOCK_DESTRUCTIVE_OPERATION")
        if assessment.risk_level == "CRITICAL":
            hard_rules.append("HARD_BLOCK_CRITICAL_RISK")

        if hard_rules:
            return PolicyDecision(
                finding_id=finding.finding_id,
                outcome="BLOCK",
                reason=(
                    f"Blocked by non-overridable safety policy ({', '.join(hard_rules)}). "
                    f"Risk level {assessment.risk_level} ({assessment.risk_score}/100) cannot be "
                    "approved for automated action."
                ),
                hard_block=True,
                hard_block_rules=hard_rules,
                auto_fix_eligible=False,
            )

        # 2. Hard REQUIRE_APPROVAL rules (sensitive / DB / infra / high risk / public API)
        approval_reasons: list[str] = []
        if flags.sensitive_area:
            approval_reasons.append("sensitive_area(auth/crypto/secrets/payments)")
        if flags.database_schema:
            approval_reasons.append("database_schema")
        if flags.infrastructure:
            approval_reasons.append("infrastructure")
        if flags.public_interface:
            approval_reasons.append("public_interface")
        if flags.critical_business_logic:
            approval_reasons.append("critical_business_logic")
        if assessment.risk_level == "HIGH":
            approval_reasons.append(f"HIGH_risk({assessment.risk_score}/100)")

        if approval_reasons:
            return PolicyDecision(
                finding_id=finding.finding_id,
                outcome="REQUIRE_APPROVAL",
                reason=(
                    "Explicit human approval required due to: "
                    f"{', '.join(approval_reasons)}. Auto-fix is prohibited."
                ),
                hard_block=False,
                hard_block_rules=[],
                auto_fix_eligible=False,
            )

        # 3. Verification / certainty gate (unverified never gets ALLOW_AUTO_FIX)
        is_confirmed = finding.review_status == "confirmed"
        is_verified = finding.line_verified
        is_low_conf = finding.confidence == "Low"

        if not is_verified or not is_confirmed or is_low_conf:
            return PolicyDecision(
                finding_id=finding.finding_id,
                outcome="REQUIRE_REVIEW",
                reason=(
                    f"Human review required: line_verified={is_verified}, "
                    f"review_status={finding.review_status}, confidence={finding.confidence}. "
                    "Unverified or low-certainty findings are ineligible for auto-fix."
                ),
                hard_block=False,
                auto_fix_eligible=False,
            )

        # 4. Medium risk requires review
        if assessment.risk_level == "MEDIUM":
            return PolicyDecision(
                finding_id=finding.finding_id,
                outcome="REQUIRE_REVIEW",
                reason=(
                    f"MEDIUM risk ({assessment.risk_score}/100) requires human review "
                    "before future-phase remediation."
                ),
                hard_block=False,
                auto_fix_eligible=False,
            )

        # 5. Low risk, confirmed, verified, no sensitive/DB/infra/destructive/public flags
        outcome: PolicyOutcome = "ALLOW_AUTO_FIX"
        return PolicyDecision(
            finding_id=finding.finding_id,
            outcome=outcome,
            reason=(
                f"LOW risk ({assessment.risk_score}/100), reviewer-confirmed, line-verified, "
                "and no sensitive/DB/infra/destructive/public-interface flags. Eligible for "
                "automated fix in Phase 5+ (no changes applied in Phase 4)."
            ),
            hard_block=False,
            auto_fix_eligible=True,
        )
