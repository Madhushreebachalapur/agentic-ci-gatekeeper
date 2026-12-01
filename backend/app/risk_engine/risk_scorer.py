"""Deterministic, explainable additive risk classification engine (NO LLM involvement)."""

from __future__ import annotations

from datetime import UTC, datetime

from app.config.settings import Settings
from app.context_engine.relationship_analyzer import RelationshipAnalyzer
from app.context_engine.scanner import ScanArtifact
from app.models.finding_schemas import Finding
from app.models.risk_schemas import (
    FactorContribution,
    ImpactFlags,
    RiskAssessment,
)
from app.risk_engine.scoring_config import (
    CRITICAL_BUSINESS_POINTS,
    DATABASE_INFRA_POINTS,
    DB_SCHEMA_PATTERNS,
    DESTRUCTIVE_OP_POINTS,
    DESTRUCTIVE_PATTERNS,
    INFRA_PATH_PATTERNS,
    PUBLIC_INTERFACE_POINTS,
    SCOPE_MAX_POINTS,
    SCORING_RULES_VERSION,
    SENSITIVE_AREA_POINTS,
    SEVERITY_MAX_POINTS,
    SEVERITY_WEIGHTS,
    VERIFICATION_ADJUSTMENTS,
    VERIFICATION_MAX_POINTS,
    classify_score,
)


class RiskScoringEngine:
    """Scores findings 0-100 deterministically using named additive factors."""

    def __init__(
        self,
        settings: Settings,
        relationship_analyzer: RelationshipAnalyzer | None = None,
    ) -> None:
        self.settings = settings
        self.relationship_analyzer = relationship_analyzer or RelationshipAnalyzer()

    def assess(
        self,
        finding: Finding,
        run_id: str,
        artifact: ScanArtifact | None = None,
    ) -> RiskAssessment:
        """Compute deterministic RiskAssessment for a single finding."""
        factors: list[FactorContribution] = []
        reasons: list[str] = []
        flags = ImpactFlags()

        searchable_text = "\n".join(
            [
                finding.file_path,
                finding.affected_symbol or "",
                finding.evidence,
                finding.title,
                finding.description,
            ]
        )
        lower_path = finding.file_path.lower()
        lower_symbol = (finding.affected_symbol or "").lower()
        lower_text = searchable_text.lower()

        # 1. Finding Severity
        sev_pts = SEVERITY_WEIGHTS.get(finding.severity, 16)
        factors.append(
            FactorContribution(
                factor_name="finding_severity",
                points=sev_pts,
                max_points=SEVERITY_MAX_POINTS,
                evidence=f"Severity={finding.severity}",
                matched_rule=f"SEVERITY_WEIGHTS[{finding.severity}]",
            )
        )
        reasons.append(f"Base severity '{finding.severity}' contributed +{sev_pts} points.")

        # 2. Confidence & Verification Status
        ver_pts, ver_rule = self._score_verification(finding)
        factors.append(
            FactorContribution(
                factor_name="verification_and_confidence",
                points=ver_pts,
                max_points=VERIFICATION_MAX_POINTS,
                evidence=(
                    f"line_verified={finding.line_verified}, "
                    f"review_status={finding.review_status}, confidence={finding.confidence}"
                ),
                matched_rule=ver_rule,
            )
        )
        reasons.append(
            f"Verification/confidence ({finding.review_status or 'unreviewed'}, "
            f"line_verified={finding.line_verified}) adjusted score by {ver_pts:+d} points."
        )

        # 3. Scope of Impact (callers/dependents from ContextPack/RelationshipAnalyzer)
        caller_count = 0
        has_external_callers = False
        if artifact is not None and finding.file_path in artifact.structures:
            rel_report = self.relationship_analyzer.get_relationships(
                artifact,
                file_path=finding.file_path,
                symbol_name=finding.affected_symbol,
            )
            caller_count = len(rel_report.callers)
            has_external_callers = any(
                c.file_path != finding.file_path for c in rel_report.callers
            )
        else:
            caller_count = len(finding.related_files)
            has_external_callers = any(
                rf != finding.file_path for rf in finding.related_files
            )

        if caller_count >= 6:
            scope_pts = 15
        elif caller_count >= 3:
            scope_pts = 10
        elif caller_count >= 1:
            scope_pts = 5
        else:
            scope_pts = 0

        factors.append(
            FactorContribution(
                factor_name="scope_of_impact",
                points=scope_pts,
                max_points=SCOPE_MAX_POINTS,
                evidence=f"callers_or_related_files={caller_count}",
                matched_rule="caller_count_tier",
            )
        )
        if scope_pts > 0:
            reasons.append(
                f"Impact scope ({caller_count} caller/related refs) added +{scope_pts} points."
            )

        # 4. Sensitive Area Detector (auth, crypto, secrets, payments)
        matched_sensitive = [
            pat for pat in self.settings.risk_sensitive_patterns
            if pat.lower() in lower_path or pat.lower() in lower_symbol or pat.lower() in lower_text
        ]
        if matched_sensitive:
            flags.sensitive_area = True
            sens_pts = SENSITIVE_AREA_POINTS
            rule_str = f"sensitive_pattern:{matched_sensitive[0]}"
            matched_preview = ", ".join(sorted(set(matched_sensitive))[:5])
            ev_str = f"Matched sensitive keyword(s): {matched_preview}"
            reasons.append(f"Sensitive area detected ({ev_str}): +{sens_pts} points.")
        else:
            sens_pts = 0
            rule_str = "none"
            ev_str = "No sensitive area patterns matched"

        factors.append(
            FactorContribution(
                factor_name="sensitive_area",
                points=sens_pts,
                max_points=SENSITIVE_AREA_POINTS,
                evidence=ev_str,
                matched_rule=rule_str,
            )
        )

        # 5. Database / Infrastructure Impact
        db_match_name = None
        for rule_name, rx in DB_SCHEMA_PATTERNS:
            if rx.search(searchable_text):
                db_match_name = rule_name
                flags.database_schema = True
                break

        infra_match = next(
            (pat for pat in INFRA_PATH_PATTERNS if pat in lower_path),
            None,
        )
        if infra_match:
            flags.infrastructure = True

        if flags.database_schema or flags.infrastructure:
            db_pts = DATABASE_INFRA_POINTS
            matched = db_match_name or f"infra_path:{infra_match}"
            ev = f"Matched {matched} in {finding.file_path}"
            reasons.append(f"Database/infrastructure impact ({matched}) added +{db_pts} points.")
        else:
            db_pts = 0
            matched = "none"
            ev = "No database schema or infrastructure patterns matched"

        factors.append(
            FactorContribution(
                factor_name="database_and_infrastructure",
                points=db_pts,
                max_points=DATABASE_INFRA_POINTS,
                evidence=ev,
                matched_rule=matched,
            )
        )

        # 6. Destructive / Irreversible Operations
        dest_match = None
        for rule_name, rx in DESTRUCTIVE_PATTERNS:
            if rx.search(searchable_text):
                dest_match = rule_name
                flags.destructive_operation = True
                break

        if flags.destructive_operation:
            dest_pts = DESTRUCTIVE_OP_POINTS
            ev = f"Matched destructive pattern '{dest_match}' in evidence/source"
            reasons.append(f"Destructive operation ({dest_match}) added +{dest_pts} points.")
        else:
            dest_pts = 0
            dest_match = "none"
            ev = "No destructive operation patterns matched"

        factors.append(
            FactorContribution(
                factor_name="destructive_operations",
                points=dest_pts,
                max_points=DESTRUCTIVE_OP_POINTS,
                evidence=ev,
                matched_rule=dest_match,
            )
        )

        # 7. Public Interface / Breaking Change
        sym_name = finding.affected_symbol or ""
        is_public_sym = bool(sym_name and not sym_name.startswith("_"))
        if is_public_sym and has_external_callers:
            flags.public_interface = True
            pub_pts = PUBLIC_INTERFACE_POINTS
            pub_ev = f"Public symbol '{sym_name}' has external callers"
            pub_rule = "public_symbol_with_external_callers"
            reasons.append(f"Public interface impact ({pub_ev}) added +{pub_pts} points.")
        else:
            pub_pts = 0
            pub_ev = "No external callers to a public symbol detected"
            pub_rule = "none"

        factors.append(
            FactorContribution(
                factor_name="public_interface",
                points=pub_pts,
                max_points=PUBLIC_INTERFACE_POINTS,
                evidence=pub_ev,
                matched_rule=pub_rule,
            )
        )

        # 8. Critical Business Logic
        matched_biz = [
            pat for pat in self.settings.risk_critical_business_patterns
            if pat.lower() in lower_path or pat.lower() in lower_symbol
        ]
        if matched_biz:
            flags.critical_business_logic = True
            biz_pts = CRITICAL_BUSINESS_POINTS
            biz_rule = f"business_pattern:{matched_biz[0]}"
            biz_ev = f"Matched critical business pattern(s): {', '.join(sorted(set(matched_biz)))}"
            reasons.append(f"Critical business logic ({biz_ev}) added +{biz_pts} points.")
        else:
            biz_pts = 0
            biz_rule = "none"
            biz_ev = "No critical business logic patterns matched"

        factors.append(
            FactorContribution(
                factor_name="critical_business_logic",
                points=biz_pts,
                max_points=CRITICAL_BUSINESS_POINTS,
                evidence=biz_ev,
                matched_rule=biz_rule,
            )
        )

        raw_total = sum(f.points for f in factors)
        clamped_score = max(0, min(100, raw_total))
        risk_level = classify_score(clamped_score)

        return RiskAssessment(
            finding_id=finding.finding_id,
            run_id=run_id,
            risk_score=clamped_score,
            risk_level=risk_level,
            rules_version=SCORING_RULES_VERSION,
            factors=factors,
            impact_flags=flags,
            reasons=reasons,
            created_at=datetime.now(UTC),
        )

    def _score_verification(self, finding: Finding) -> tuple[int, str]:
        if not finding.line_verified:
            return VERIFICATION_ADJUSTMENTS["unverified_line"], "unverified_line"
        verdict = finding.review_status or "plausible"
        if verdict == "confirmed":
            if finding.confidence == "High":
                return VERIFICATION_ADJUSTMENTS["confirmed_high"], "confirmed_high"
            return VERIFICATION_ADJUSTMENTS["confirmed_other"], "confirmed_other"
        if verdict == "plausible":
            return VERIFICATION_ADJUSTMENTS["plausible"], "plausible"
        if verdict == "speculative":
            return VERIFICATION_ADJUSTMENTS["speculative"], "speculative"
        return VERIFICATION_ADJUSTMENTS["inconclusive"], "inconclusive"
