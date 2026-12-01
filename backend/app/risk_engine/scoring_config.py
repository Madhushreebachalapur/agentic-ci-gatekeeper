"""Centralized deterministic risk scoring weights, boundaries, and pattern rules."""

from __future__ import annotations

import re

from app.models.risk_schemas import RiskLevel

SCORING_RULES_VERSION = "risk_rules_v1.0"

# Risk level boundaries (inclusive)
RISK_LEVEL_BOUNDARIES: tuple[tuple[int, int, RiskLevel], ...] = (
    (0, 24, "LOW"),
    (25, 49, "MEDIUM"),
    (50, 74, "HIGH"),
    (75, 100, "CRITICAL"),
)

# Additive factor weights and caps
SEVERITY_WEIGHTS: dict[str, int] = {
    "Informational": 0,
    "Low": 8,
    "Medium": 16,
    "High": 24,
    "Critical": 30,
}
SEVERITY_MAX_POINTS = 30

VERIFICATION_MAX_POINTS = 15
VERIFICATION_ADJUSTMENTS: dict[str, int] = {
    "confirmed_high": 10,
    "confirmed_other": 5,
    "plausible": 4,
    "speculative": -6,
    "inconclusive": -8,
    "unverified_line": -10,
}

SCOPE_MAX_POINTS = 15
SENSITIVE_AREA_POINTS = 25
DATABASE_INFRA_POINTS = 25
DESTRUCTIVE_OP_POINTS = 30
PUBLIC_INTERFACE_POINTS = 10
CRITICAL_BUSINESS_POINTS = 10

# Deterministic regex rules for DB / Infrastructure / Destructive detection
DB_SCHEMA_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "sql_ddl",
        re.compile(
            r"\b(CREATE\s+TABLE|ALTER\s+TABLE|DROP\s+TABLE|DROP\s+DATABASE|CREATE\s+INDEX)\b",
            re.I,
        ),
    ),
    (
        "migration_tool",
        re.compile(
            r"\b(alembic|op\.drop_column|op\.drop_table|op\.add_column|migrations?)\b",
            re.I,
        ),
    ),
)

INFRA_PATH_PATTERNS: tuple[str, ...] = (
    "dockerfile",
    "docker-compose",
    ".github/workflows",
    "terraform",
    ".tf",
    "k8s",
    "kubernetes",
    "helm",
    "ansible",
    "deploy",
)

DESTRUCTIVE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("sql_drop_truncate", re.compile(r"\b(DROP\s+TABLE|DROP\s+DATABASE|TRUNCATE\s+TABLE)\b", re.I)),
    (
        "sql_unfiltered_delete",
        re.compile(r"\bDELETE\s+FROM\s+[A-Za-z0-9_.\"`]+\s*(;|$|['\"])", re.I),
    ),
    (
        "fs_recursive_delete",
        re.compile(r"\b(shutil\.rmtree|rm\s+-rf|os\.remove|os\.unlink|Path\.unlink)\b"),
    ),
    ("force_flag", re.compile(r"(--force|--no-preserve-root|force\s*=\s*True)")),
)


def classify_score(score: int) -> RiskLevel:
    """Map clamped integer score [0, 100] to RiskLevel."""
    clamped = max(0, min(100, score))
    for low, high, level in RISK_LEVEL_BOUNDARIES:
        if low <= clamped <= high:
            return level
    return "CRITICAL"
