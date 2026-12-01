"""Phase 4: Deterministic risk scoring and policy engine tests.

Verifies the additive factor model, boundary conditions, detector patterns,
determinism guarantees, score clamping, and policy matrix outcomes.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.config.settings import Settings
from app.models.finding_schemas import Finding
from app.models.risk_schemas import ImpactFlags, RiskAssessment
from app.risk_engine.policy_engine import PolicyEngine
from app.risk_engine.risk_scorer import RiskScoringEngine
from app.risk_engine.scoring_config import classify_score

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_settings(**overrides) -> Settings:
    defaults = dict(
        app_env="test",
        risk_sensitive_patterns=[
            "auth", "password", "secret", "crypto", "token",
            "login", "session", "payment", "credential",
        ],
        risk_critical_business_patterns=["checkout", "billing", "payment"],
    )
    defaults.update(overrides)
    return Settings(**defaults)


def _make_finding(**overrides) -> Finding:
    """Return a minimal valid Finding with Informational severity and no flags."""
    defaults = dict(
        title="Test bug",
        category="Logic Error",
        severity="Informational",
        confidence="High",
        file_path="src/utils.py",
        evidence="x = 1 + 1",
        description="Off by one",
        why_it_is_a_bug="Returns wrong value",
        expected_behavior="Returns 2",
        actual_behavior="Returns 3",
        line_verified=True,
        review_status="confirmed",
        related_files=[],
    )
    defaults.update(overrides)
    return Finding(**defaults)


def _make_assessment(
    *,
    finding_id: str = "f1",
    run_id: str = "run1",
    risk_score: int = 10,
    risk_level: str = "LOW",
    impact_flags: ImpactFlags | None = None,
) -> RiskAssessment:
    """Build a RiskAssessment directly (bypasses scorer, for policy unit tests)."""
    return RiskAssessment(
        finding_id=finding_id,
        run_id=run_id,
        risk_score=risk_score,
        risk_level=risk_level,
        rules_version="risk_rules_v1.0",
        factors=[],
        impact_flags=impact_flags or ImpactFlags(),
        reasons=[],
        created_at=datetime.now(UTC),
    )


# ---------------------------------------------------------------------------
# classify_score boundary tests
# ---------------------------------------------------------------------------


class TestClassifyScore:
    def test_zero_is_low(self):
        assert classify_score(0) == "LOW"

    def test_24_is_low(self):
        assert classify_score(24) == "LOW"

    def test_25_is_medium(self):
        assert classify_score(25) == "MEDIUM"

    def test_49_is_medium(self):
        assert classify_score(49) == "MEDIUM"

    def test_50_is_high(self):
        assert classify_score(50) == "HIGH"

    def test_74_is_high(self):
        assert classify_score(74) == "HIGH"

    def test_75_is_critical(self):
        assert classify_score(75) == "CRITICAL"

    def test_100_is_critical(self):
        assert classify_score(100) == "CRITICAL"

    def test_negative_clamped_to_low(self):
        assert classify_score(-5) == "LOW"

    def test_above_100_clamped_to_critical(self):
        assert classify_score(200) == "CRITICAL"


# ---------------------------------------------------------------------------
# RiskScoringEngine: basic severity tests
# ---------------------------------------------------------------------------


class TestScorerSeverity:
    @pytest.fixture()
    def scorer(self):
        return RiskScoringEngine(settings=_make_settings())

    def test_informational_no_flags_is_low(self, scorer):
        finding = _make_finding(severity="Informational")
        assessment = scorer.assess(finding, run_id="run1")
        assert assessment.risk_level == "LOW"
        assert assessment.risk_score <= 24

    def test_low_severity_starts_at_8(self, scorer):
        finding = _make_finding(severity="Low")
        assessment = scorer.assess(finding, run_id="run1")
        severity_factor = next(
            f for f in assessment.factors if f.factor_name == "finding_severity"
        )
        assert severity_factor.points == 8

    def test_medium_severity_starts_at_16(self, scorer):
        finding = _make_finding(severity="Medium")
        assessment = scorer.assess(finding, run_id="run1")
        severity_factor = next(
            f for f in assessment.factors if f.factor_name == "finding_severity"
        )
        assert severity_factor.points == 16

    def test_high_severity_starts_at_24(self, scorer):
        finding = _make_finding(severity="High")
        assessment = scorer.assess(finding, run_id="run1")
        severity_factor = next(
            f for f in assessment.factors if f.factor_name == "finding_severity"
        )
        assert severity_factor.points == 24

    def test_critical_severity_starts_at_30(self, scorer):
        finding = _make_finding(severity="Critical")
        assessment = scorer.assess(finding, run_id="run1")
        severity_factor = next(
            f for f in assessment.factors if f.factor_name == "finding_severity"
        )
        assert severity_factor.points == 30


# ---------------------------------------------------------------------------
# RiskScoringEngine: determinism
# ---------------------------------------------------------------------------


class TestScorerDeterminism:
    def test_same_input_same_score(self):
        scorer = RiskScoringEngine(settings=_make_settings())
        finding = _make_finding(severity="Medium", confidence="Medium")
        a1 = scorer.assess(finding, run_id="run1")
        a2 = scorer.assess(finding, run_id="run1")
        assert a1.risk_score == a2.risk_score
        assert a1.risk_level == a2.risk_level
        assert [f.points for f in a1.factors] == [f.points for f in a2.factors]

    def test_determinism_across_scorer_instances(self):
        s1 = RiskScoringEngine(settings=_make_settings())
        s2 = RiskScoringEngine(settings=_make_settings())
        finding = _make_finding(severity="High", confidence="High")
        score1 = s1.assess(finding, run_id="r").risk_score
        score2 = s2.assess(finding, run_id="r").risk_score
        assert score1 == score2


# ---------------------------------------------------------------------------
# RiskScoringEngine: score clamping
# ---------------------------------------------------------------------------


class TestScoreClamping:
    def test_score_never_exceeds_100(self):
        scorer = RiskScoringEngine(settings=_make_settings())
        finding = _make_finding(
            severity="Critical",
            file_path="auth/session.py",
            evidence="DELETE FROM users; DROP TABLE users; shutil.rmtree('/')",
            description="DELETE FROM users; password auth login checkout",
            affected_symbol="checkout_payment",
            related_files=["a.py", "b.py", "c.py", "d.py", "e.py", "f.py", "g.py"],
        )
        assessment = scorer.assess(finding, run_id="run1")
        assert assessment.risk_score <= 100

    def test_score_never_below_zero(self):
        scorer = RiskScoringEngine(settings=_make_settings())
        finding = _make_finding(
            severity="Informational",
            confidence="Low",
            line_verified=False,
            review_status=None,
        )
        assessment = scorer.assess(finding, run_id="run1")
        assert assessment.risk_score >= 0


# ---------------------------------------------------------------------------
# RiskScoringEngine: verification factor
# ---------------------------------------------------------------------------


class TestVerificationFactor:
    @pytest.fixture()
    def scorer(self):
        return RiskScoringEngine(settings=_make_settings())

    def test_unverified_gives_negative_points(self, scorer):
        f = _make_finding(line_verified=False, review_status=None)
        a = scorer.assess(f, run_id="r")
        ver_factor = next(x for x in a.factors if x.factor_name == "verification_and_confidence")
        assert ver_factor.points == -10  # unverified_line

    def test_confirmed_high_gives_10(self, scorer):
        f = _make_finding(line_verified=True, review_status="confirmed", confidence="High")
        a = scorer.assess(f, run_id="r")
        ver_factor = next(x for x in a.factors if x.factor_name == "verification_and_confidence")
        assert ver_factor.points == 10

    def test_speculative_gives_negative(self, scorer):
        f = _make_finding(line_verified=True, review_status="speculative", confidence="Medium")
        a = scorer.assess(f, run_id="r")
        ver_factor = next(x for x in a.factors if x.factor_name == "verification_and_confidence")
        assert ver_factor.points == -6

    def test_inconclusive_gives_negative(self, scorer):
        f = _make_finding(line_verified=True, review_status="inconclusive", confidence="Medium")
        a = scorer.assess(f, run_id="r")
        ver_factor = next(x for x in a.factors if x.factor_name == "verification_and_confidence")
        assert ver_factor.points == -8


# ---------------------------------------------------------------------------
# RiskScoringEngine: sensitive area detector
# ---------------------------------------------------------------------------


class TestSensitiveAreaDetector:
    @pytest.fixture()
    def scorer(self):
        return RiskScoringEngine(settings=_make_settings())

    def test_auth_in_path_triggers_flag(self, scorer):
        f = _make_finding(file_path="backend/auth/login.py")
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.sensitive_area is True
        sa = next(x for x in a.factors if x.factor_name == "sensitive_area")
        assert sa.points == 25

    def test_password_in_symbol_triggers_flag(self, scorer):
        f = _make_finding(affected_symbol="verify_password")
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.sensitive_area is True

    def test_login_in_evidence_triggers_flag(self, scorer):
        f = _make_finding(evidence="user = login(username, password)")
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.sensitive_area is True

    def test_no_sensitive_keyword_no_flag(self, scorer):
        f = _make_finding(
            file_path="src/calculator.py",
            evidence="x = a + b",
            affected_symbol="add",
        )
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.sensitive_area is False
        sa = next(x for x in a.factors if x.factor_name == "sensitive_area")
        assert sa.points == 0


# ---------------------------------------------------------------------------
# RiskScoringEngine: DB schema detector
# ---------------------------------------------------------------------------


class TestDatabaseSchemaDetector:
    @pytest.fixture()
    def scorer(self):
        return RiskScoringEngine(settings=_make_settings())

    def test_drop_table_triggers_db_flag(self, scorer):
        f = _make_finding(evidence="DROP TABLE users;")
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.database_schema is True
        db_factor = next(x for x in a.factors if x.factor_name == "database_and_infrastructure")
        assert db_factor.points == 25

    def test_alembic_in_evidence_triggers_db_flag(self, scorer):
        f = _make_finding(evidence="op = alembic.op.drop_column('users', 'email')")
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.database_schema is True

    def test_no_sql_no_db_flag(self, scorer):
        f = _make_finding(evidence="result = compute(x, y)")
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.database_schema is False


# ---------------------------------------------------------------------------
# RiskScoringEngine: infrastructure detector
# ---------------------------------------------------------------------------


class TestInfrastructureDetector:
    @pytest.fixture()
    def scorer(self):
        return RiskScoringEngine(settings=_make_settings())

    def test_dockerfile_path_triggers_infra(self, scorer):
        f = _make_finding(file_path="Dockerfile")
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.infrastructure is True

    def test_github_workflows_triggers_infra(self, scorer):
        f = _make_finding(file_path=".github/workflows/ci.yml")
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.infrastructure is True

    def test_terraform_path_triggers_infra(self, scorer):
        f = _make_finding(file_path="infra/main.terraform")
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.infrastructure is True

    def test_regular_python_no_infra(self, scorer):
        f = _make_finding(file_path="src/app.py")
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.infrastructure is False


# ---------------------------------------------------------------------------
# RiskScoringEngine: destructive operations detector
# ---------------------------------------------------------------------------


class TestDestructiveOperationsDetector:
    @pytest.fixture()
    def scorer(self):
        return RiskScoringEngine(settings=_make_settings())

    def test_shutil_rmtree_triggers_destructive(self, scorer):
        f = _make_finding(evidence="shutil.rmtree(path)")
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.destructive_operation is True
        dest = next(x for x in a.factors if x.factor_name == "destructive_operations")
        assert dest.points == 30

    def test_delete_from_unfiltered_triggers_destructive(self, scorer):
        f = _make_finding(evidence="DELETE FROM users;")
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.destructive_operation is True

    def test_drop_database_triggers_destructive(self, scorer):
        f = _make_finding(evidence="DROP DATABASE production;")
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.destructive_operation is True

    def test_no_destructive_no_flag(self, scorer):
        f = _make_finding(evidence="x = safe_delete(item_id)")
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.destructive_operation is False


# ---------------------------------------------------------------------------
# RiskScoringEngine: scope / caller count
# ---------------------------------------------------------------------------


class TestScopeOfImpact:
    @pytest.fixture()
    def scorer(self):
        return RiskScoringEngine(settings=_make_settings())

    def test_zero_related_files_gives_zero(self, scorer):
        f = _make_finding(related_files=[])
        a = scorer.assess(f, run_id="r")
        scope = next(x for x in a.factors if x.factor_name == "scope_of_impact")
        assert scope.points == 0

    def test_one_related_file_gives_5(self, scorer):
        f = _make_finding(related_files=["other.py"])
        a = scorer.assess(f, run_id="r")
        scope = next(x for x in a.factors if x.factor_name == "scope_of_impact")
        assert scope.points == 5

    def test_three_related_files_gives_10(self, scorer):
        f = _make_finding(related_files=["a.py", "b.py", "c.py"])
        a = scorer.assess(f, run_id="r")
        scope = next(x for x in a.factors if x.factor_name == "scope_of_impact")
        assert scope.points == 10

    def test_six_related_files_gives_15(self, scorer):
        f = _make_finding(related_files=[f"f{i}.py" for i in range(6)])
        a = scorer.assess(f, run_id="r")
        scope = next(x for x in a.factors if x.factor_name == "scope_of_impact")
        assert scope.points == 15


# ---------------------------------------------------------------------------
# RiskScoringEngine: public interface
# ---------------------------------------------------------------------------


class TestPublicInterfaceDetector:
    @pytest.fixture()
    def scorer(self):
        return RiskScoringEngine(settings=_make_settings())

    def test_public_symbol_with_external_callers_triggers_flag(self, scorer):
        # Public symbol (doesn't start with _) + external callers (different file)
        f = _make_finding(
            file_path="src/core.py",
            affected_symbol="compute",
            related_files=["src/main.py"],  # different file → external callers
        )
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.public_interface is True
        pub = next(x for x in a.factors if x.factor_name == "public_interface")
        assert pub.points == 10

    def test_private_symbol_no_public_flag(self, scorer):
        f = _make_finding(affected_symbol="_internal_helper", related_files=["other.py"])
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.public_interface is False

    def test_no_callers_no_public_flag(self, scorer):
        f = _make_finding(affected_symbol="compute", related_files=[])
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.public_interface is False


# ---------------------------------------------------------------------------
# RiskScoringEngine: critical business logic
# ---------------------------------------------------------------------------


class TestCriticalBusinessLogic:
    @pytest.fixture()
    def scorer(self):
        return RiskScoringEngine(settings=_make_settings())

    def test_checkout_in_path_triggers_flag(self, scorer):
        f = _make_finding(file_path="services/checkout/flow.py")
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.critical_business_logic is True
        biz = next(x for x in a.factors if x.factor_name == "critical_business_logic")
        assert biz.points == 10

    def test_billing_in_symbol_triggers_flag(self, scorer):
        f = _make_finding(affected_symbol="process_billing")
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.critical_business_logic is True

    def test_no_match_no_flag(self, scorer):
        f = _make_finding(file_path="utils/formatter.py", affected_symbol="format_date")
        a = scorer.assess(f, run_id="r")
        assert a.impact_flags.critical_business_logic is False


# ---------------------------------------------------------------------------
# Assessment has evidence for every factor (never invented)
# ---------------------------------------------------------------------------


class TestFactorEvidence:
    def test_all_factors_have_evidence_string(self):
        scorer = RiskScoringEngine(settings=_make_settings())
        f = _make_finding(severity="High")
        a = scorer.assess(f, run_id="r")
        for factor in a.factors:
            assert factor.evidence, f"Factor '{factor.factor_name}' has empty evidence"
            assert factor.matched_rule, f"Factor '{factor.factor_name}' has empty matched_rule"


# ---------------------------------------------------------------------------
# PolicyEngine: policy matrix tests
# ---------------------------------------------------------------------------


class TestPolicyMatrix:
    @pytest.fixture()
    def engine(self):
        return PolicyEngine()

    def test_low_confirmed_verified_no_flags_allows_auto_fix(self, engine):
        f = _make_finding(
            line_verified=True,
            review_status="confirmed",
            confidence="High",
        )
        a = _make_assessment(risk_score=10, risk_level="LOW")
        decision = engine.evaluate(f, a)
        assert decision.outcome == "ALLOW_AUTO_FIX"
        assert decision.auto_fix_eligible is True
        assert decision.hard_block is False

    def test_unverified_never_allow_auto_fix(self, engine):
        f = _make_finding(line_verified=False, review_status="confirmed", confidence="High")
        a = _make_assessment(risk_score=10, risk_level="LOW")
        decision = engine.evaluate(f, a)
        assert decision.outcome != "ALLOW_AUTO_FIX"

    def test_speculative_verdict_gives_require_review(self, engine):
        f = _make_finding(line_verified=True, review_status="speculative", confidence="Medium")
        a = _make_assessment(risk_score=10, risk_level="LOW")
        decision = engine.evaluate(f, a)
        assert decision.outcome == "REQUIRE_REVIEW"

    def test_low_confidence_gives_require_review(self, engine):
        f = _make_finding(line_verified=True, review_status="confirmed", confidence="Low")
        a = _make_assessment(risk_score=10, risk_level="LOW")
        decision = engine.evaluate(f, a)
        assert decision.outcome == "REQUIRE_REVIEW"

    def test_medium_risk_gives_require_review(self, engine):
        f = _make_finding(line_verified=True, review_status="confirmed", confidence="High")
        a = _make_assessment(risk_score=35, risk_level="MEDIUM")
        decision = engine.evaluate(f, a)
        assert decision.outcome == "REQUIRE_REVIEW"

    def test_high_risk_gives_require_approval(self, engine):
        f = _make_finding(line_verified=True, review_status="confirmed", confidence="High")
        a = _make_assessment(risk_score=55, risk_level="HIGH")
        decision = engine.evaluate(f, a)
        assert decision.outcome == "REQUIRE_APPROVAL"

    def test_sensitive_area_flag_gives_require_approval_not_allow(self, engine):
        f = _make_finding(line_verified=True, review_status="confirmed", confidence="High")
        a = _make_assessment(
            risk_score=10, risk_level="LOW",
            impact_flags=ImpactFlags(sensitive_area=True),
        )
        decision = engine.evaluate(f, a)
        assert decision.outcome == "REQUIRE_APPROVAL"
        assert decision.auto_fix_eligible is False

    def test_critical_risk_gives_block(self, engine):
        f = _make_finding(line_verified=True, review_status="confirmed", confidence="High")
        a = _make_assessment(risk_score=80, risk_level="CRITICAL")
        decision = engine.evaluate(f, a)
        assert decision.outcome == "BLOCK"
        assert decision.hard_block is True

    def test_destructive_operation_gives_block(self, engine):
        f = _make_finding(line_verified=True, review_status="confirmed", confidence="High")
        a = _make_assessment(
            risk_score=20, risk_level="LOW",
            impact_flags=ImpactFlags(destructive_operation=True),
        )
        decision = engine.evaluate(f, a)
        assert decision.outcome == "BLOCK"
        assert decision.hard_block is True

    def test_database_schema_gives_require_approval(self, engine):
        f = _make_finding(line_verified=True, review_status="confirmed", confidence="High")
        a = _make_assessment(
            risk_score=10, risk_level="LOW",
            impact_flags=ImpactFlags(database_schema=True),
        )
        decision = engine.evaluate(f, a)
        assert decision.outcome == "REQUIRE_APPROVAL"

    def test_infrastructure_gives_require_approval(self, engine):
        f = _make_finding(line_verified=True, review_status="confirmed", confidence="High")
        a = _make_assessment(
            risk_score=10, risk_level="LOW",
            impact_flags=ImpactFlags(infrastructure=True),
        )
        decision = engine.evaluate(f, a)
        assert decision.outcome == "REQUIRE_APPROVAL"

    def test_public_interface_gives_require_approval(self, engine):
        f = _make_finding(line_verified=True, review_status="confirmed", confidence="High")
        a = _make_assessment(
            risk_score=10, risk_level="LOW",
            impact_flags=ImpactFlags(public_interface=True),
        )
        decision = engine.evaluate(f, a)
        assert decision.outcome == "REQUIRE_APPROVAL"

    def test_block_even_for_confirmed_verified_critical(self, engine):
        """Hard BLOCK cannot be overridden by any finding properties."""
        f = _make_finding(line_verified=True, review_status="confirmed", confidence="High")
        a = _make_assessment(risk_score=90, risk_level="CRITICAL")
        decision = engine.evaluate(f, a)
        assert decision.outcome == "BLOCK"
        assert decision.hard_block is True

    def test_hard_block_rules_listed_in_decision(self, engine):
        f = _make_finding(line_verified=True, review_status="confirmed", confidence="High")
        a = _make_assessment(
            risk_score=20, risk_level="LOW",
            impact_flags=ImpactFlags(destructive_operation=True),
        )
        decision = engine.evaluate(f, a)
        assert any("DESTRUCTIVE" in r for r in decision.hard_block_rules)

    def test_inconclusive_gives_require_review(self, engine):
        f = _make_finding(line_verified=True, review_status="inconclusive", confidence="Medium")
        a = _make_assessment(risk_score=10, risk_level="LOW")
        decision = engine.evaluate(f, a)
        assert decision.outcome == "REQUIRE_REVIEW"
