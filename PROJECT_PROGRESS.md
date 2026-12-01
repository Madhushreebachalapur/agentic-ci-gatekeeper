# Project Progress — Agentic CI Gatekeeper IDE

## Current Phase: Phase 6 MVP (Unit Test Generation, Safe Execution, Validation & Commit Gate) — **COMPLETE** ✅

### Completed Tasks (Phase 6 MVP)
- **Test Generation & AST Safety Scan** (`backend/app/agents/prompts/test_gen_v1.py`, `backend/app/agents/test_agent.py`, `backend/app/test_engine/validator.py`):
  - Versioned prompt (`test_gen_v1`) wrapping repository content as untrusted data; produces deterministic pytest code + per-test intents (`bug_reproduction`, `expected_behavior`, `boundary`).
  - Deterministic checks: path containment inside project root and test dir/naming, `ast.parse`, target-symbol reference check, heuristic AST safety scan rejecting `subprocess`, `os.system/popen`, network libs, `eval/exec`, `shutil.rmtree`/`os.remove`/`unlink`, and `.env`/secret reads, plus no-silent-overwrite protection.
- **Test Review, Approval & Atomic Apply** (`backend/app/models/test_schemas.py`, `backend/app/services/test_service.py`, `backend/app/services/database.py`):
  - Enforced state machine (`PENDING_REVIEW -> APPROVED -> APPLIED` / `REJECTED` / `STALE` / `FAILED`; HTTP 409 on invalid transitions), unsaved editor buffer protection, atomic temp-file write, and append-only audit events.
- **Isolated Allowlisted Pytest Execution & Post-Patch Validation** (`backend/app/test_engine/executor.py`, `backend/app/test_engine/validation_engine.py`):
  - Runs strictly allowlisted `python -m pytest <paths> --junitxml=<tmp>` (no `shell=True`) in an isolated temp copy excluding `.git`, `.env*`, secrets, and venvs, with a scrubbed minimal environment, process timeout/kill, bounded output, and JUnit XML parsing (0 collected != pass).
  - **Safety caveat:** Temp-copy + scrubbed-env isolation is **not a true OS/container sandbox**; use a container for stronger isolation.
  - **Validation limitation:** Post-patch validation only (`PASS`, `FAIL`, `INCONCLUSIVE`, `NOT_RUN`); pre-patch reproduction comparison is not implemented in this MVP.
- **Deterministic Commit Gate** (`backend/app/models/gate_schemas.py`, `backend/app/services/gate_service.py`):
  - Evaluates `READY`, `READY_WITH_WARNINGS`, `BLOCKED`, `REQUIRES_HUMAN_REVIEW` with per-check evidence, including `BLOCKED` on stale validation hashes or secret-pattern matches (without printing secret values). Read-only; never commits, stages, or pushes.
- **API & Frontend** (`backend/app/api/tests_validation.py`, `frontend/src/components/findings/TestReviewModal.tsx`, `BottomPanel.tsx`, `FindingsPanel.tsx`, `AgentsPanel.tsx`, `TopBar.tsx`, `useIdeWorkspace.ts`):
  - Added Test Review modal, bottom **Tests** tab with workflow stepper, per-test results, rerun button, and Commit Gate report checklist.
- **Verification Results:**
  - `ruff check backend tests` -> **All checks passed!**
  - `pytest` -> **148 passed, 1 skipped** (including `tests/test_phase6_tests_and_gate.py` with mocked LLM). Live LLM test-gen verification is **pending** (not run in this session).
  - `npm run build` (`tsc -b && vite build`) -> **Passed with 0 errors** (1632 modules).

---

## Previous Phase: Phase 5 (Patch Generation, Diff Review & Safe Application) — **COMPLETE** ✅

### Completed Tasks (Phase 5)
- Implemented **Server-Side Eligibility Gate** (`backend/app/patch_engine/eligibility.py`):
  - Calls Phase 4 `RiskAssessment`, `PolicyDecision`, and `ApprovalRecord` directly (zero duplication).
  - Refuses patch generation entirely for `BLOCK`, `CRITICAL` risk, `destructive_operation`, `database_schema`, `sensitive_area` (auth/crypto/secrets/payments), or `infrastructure` findings.
  - Enforces that `REQUIRE_REVIEW` / `REQUIRE_APPROVAL` findings must have an `APPROVED` finding decision before patch generation; `ALLOW_AUTO_FIX` permits generation but still requires explicit patch approval before apply.
  - Re-evaluated at generation, patch approval, and patch apply time.
- Implemented **Context-Aware Patch Generation Agent & Versioned Prompt** (`backend/app/agents/prompts/patch_gen_v1.py`, `backend/app/agents/patch_agent.py`):
  - Untrusted repository content wrapped in `BEGIN/END UNTRUSTED REPOSITORY CONTENT` delimiters.
  - Returns localized `PatchEditBlock`s (`target_start_line`, `target_end_line`, `original_text`, `replacement_text`), explanation, rationale, and side effects using `BaseLLMProvider` with bounded retries.
- Implemented **Deterministic Patch Validation & Diffing** (`backend/app/patch_engine/validator.py`, `backend/app/patch_engine/diff_service.py`):
  - Enforces `resolve_safe_path`, sensitive-file exclusion, size limits, localization margin, exact `original_text` match, no-op rejection, CRLF/LF & trailing-newline preservation, Python `ast.parse` syntax check, and Phase 4 safety re-check on proposed code.
  - Computes deterministic unified diff via `difflib.unified_diff`.
- Implemented **Patch Lifecycle, Staleness & Atomic Apply** (`backend/app/models/patch_schemas.py`, `backend/app/services/patch_service.py`, `backend/app/services/database.py`):
  - Explicit state machine (`GENERATING`, `GENERATED`, `PENDING_REVIEW`, `APPROVED`, `REJECTED`, `APPLIED`, `FAILED`, `STALE`) with `threading.RLock()` concurrency protection.
  - SHA-256 `original_file_hash` staleness detection and unsaved editor buffer protection (`unsaved_paths` -> HTTP 409).
  - Atomic apply via `tempfile.NamedTemporaryFile` in target directory + `flush()` + `os.fsync()` + `shutil.copymode()` + `os.replace()`.
  - Persisted in SQLite `patches` table and recorded in append-only `audit_trail` (`PATCH_GENERATED`, `PATCH_GENERATION_FAILED`, `PATCH_APPROVED`, `PATCH_REJECTED`, `PATCH_APPLIED`, `PATCH_APPLY_FAILED`, `PATCH_MARKED_STALE`).
- Added **Phase 5 API & WebSocket Events** (`backend/app/api/patches.py`, `backend/app/api/agents.py`, `backend/app/api/ws.py`):
  - `POST /api/v1/analysis/finding/{finding_id}/patch`, `GET /api/v1/analysis/patch/{patch_id}`, `GET /api/v1/analysis/patches`, `GET /api/v1/analysis/patch/{patch_id}/diff`, `POST /api/v1/analysis/patch/{patch_id}/approve`, `POST /api/v1/analysis/patch/{patch_id}/reject`, `POST /api/v1/analysis/patch/{patch_id}/apply`.
- Added **Frontend Monaco Diff Review UI** (`frontend/src/components/findings/PatchReviewModal.tsx`, `FindingsPanel.tsx`, `AgentsPanel.tsx`, `TopBar.tsx`, `useIdeWorkspace.ts`, `apiClient.ts`, `types/ide.ts`):
  - Monaco `DiffEditor`, explanation/rationale/side-effects, separate Approve Patch / Reject Patch / Apply Approved Patch buttons, stale/unsaved warnings, editor tab reload, and Git status refresh on apply.
- **Verification & Test Results:**
  - `ruff check backend tests` -> **All checks passed!**
  - `pytest` -> **141 passed, 1 skipped** (22 new Phase 5 tests across 6 test files + all Phase 1–4 tests).
  - `npm run build` (`tsc -b && vite build`) -> **Passed with 0 errors** (1631 modules).
  - Live HTTP verification against running FastAPI + Vite servers succeeded; interactive browser clicking was blocked by browser subagent quota (429).
- **Roadmap:** Phase 6: Unit Test Generation | Phase 7: Test Execution & Validation Loop | Phase 8: Evidence-Based Commit Gate.

---

## Previous Phase: Phase 4 (Risk-Based Decision Engine + Human-in-the-Loop Approvals) — **COMPLETE** ✅

### Completed Tasks (Phase 4)
- Inspected Phase 1-3 architecture, schema interfaces, and baseline tests.
- Designed & implemented deterministic, additive **Risk Classification Engine** (`backend/app/risk_engine/`):
  - `scoring_config.py`: Centralized factor weights, version `risk_rules_v1.0`, levels (LOW: 0-24, MEDIUM: 25-49, HIGH: 50-74, CRITICAL: 75-100), regex patterns for SQL DDL, migrations, infrastructure files, and destructive operations.
  - `risk_scorer.py`: 8 additive scoring factors (Severity, Verification status, Scope of callers, Sensitive areas, Database/infrastructure impact, Destructive operations, Public interface impact, Critical business logic). Fully deterministic, explainable, citing code evidence.
  - `policy_engine.py`: Deterministic Policy Decision Engine with outcomes `ALLOW_AUTO_FIX`, `REQUIRE_REVIEW`, `REQUIRE_APPROVAL`, `BLOCK`. Enforces hard non-overridable safety blocks on CRITICAL risk or destructive operations.
- Implemented **HITL Approval Workflow Service & State Machine** (`backend/app/services/approval_service.py`):
  - States: `PENDING`, `APPROVED`, `REJECTED`, `CHANGES_REQUESTED`, `BLOCKED`, `NOT_APPLICABLE`, `STALE`.
  - Enforces server-side non-overridable safety rules: returns HTTP 403 `POLICY_BLOCKED_DECISION` on attempt to approve or override `BLOCK` policy.
  - Finding fingerprinting (`compute_finding_fingerprint`) across runs with automatic staleness tracking and invalidation.
  - Concurrency locking with `threading.RLock()`.
- Implemented **Append-Only Audit Trail Service** (`backend/app/services/audit_service.py`):
  - Tracks `RISK_CLASSIFIED`, `POLICY_EVALUATED`, `DECISION_SUBMITTED`, `DECISION_MARKED_STALE`, `DECISION_BLOCKED_ATTEMPT`.
  - Strictly append-only; supports pagination and filtering by `run_id` and `finding_id`.
- Extended SQLite Persistence (`backend/app/services/database.py`):
  - Created tables: `risk_assessments`, `approval_decisions`, `audit_trail`.
- Integrated with Phase 3 Orchestrator (`backend/app/agents/orchestrator.py`):
  - Deterministic Stage 5 automatically assesses findings, evaluates policy, initializes HITL approval state, records audit entries, and persists records.
- Added API Endpoints (`backend/app/api/analysis.py`):
  - `GET /api/v1/analysis/run/{run_id}/risk-summary`: returns `RunApprovalSummary`.
  - `GET /api/v1/analysis/finding/{finding_id}/risk`: returns `RiskAssessment` + `PolicyDecision`.
  - `POST /api/v1/analysis/finding/{finding_id}/decision`: records human decision and broadcasts WebSocket event.
  - `GET /api/v1/analysis/audit`: returns paginated audit history.
- Frontend HITL & Risk Integration (`frontend/`):
  - `types/ide.ts`: Added Pydantic-mirrored types (`RiskLevel`, `PolicyOutcome`, `ApprovalState`, `ApprovalRecord`, `AuditEntry`, etc.).
  - `components/findings/FindingsPanel.tsx`: Complete overhaul showing risk score badges, factor breakdown with evidence, policy badges, Approve/Reject/Request Changes buttons with tooltips on disabled states, comment input, and an expandable audit trail drawer.
  - `components/findings/AnalysisSummary.tsx`: Displays summary counts for risk levels and approval states.
  - `components/agents/AgentsPanel.tsx`: Updated to Phase 4 active with "Risk & HITL Approval Active (Phase 4)".
  - `components/layout/TopBar.tsx`: Phase 4 badge.
- Comprehensive Test Suite (`tests/`):
  - `test_phase4_risk_and_policy.py`: 64 tests covering factor points, boundaries, clamping, determinism, detectors, and policy matrix.
  - `test_phase4_approval_and_audit.py`: 20 tests covering state machine transitions, safety blocks (403), staleness, audit append-only, pagination, and read-only safety.
  - `test_phase4_integration.py`: 8 tests covering enriched run status, summary endpoints, decision submission, 403 on blocked findings, and audit retrieval.
  - Created demo file `samples/demo_calculator/auth_db.py` illustrating sensitive area, SQL injection, and destructive DDL triggers.

### Files Created / Modified in Phase 4
- **Backend Created:**
  - `backend/app/models/risk_schemas.py`
  - `backend/app/risk_engine/__init__.py`
  - `backend/app/risk_engine/scoring_config.py`
  - `backend/app/risk_engine/risk_scorer.py`
  - `backend/app/risk_engine/policy_engine.py`
  - `backend/app/services/audit_service.py`
  - `backend/app/services/approval_service.py`
  - `samples/demo_calculator/auth_db.py`
- **Backend Modified:**
  - `backend/app/config/settings.py`
  - `backend/app/models/finding_schemas.py`
  - `backend/app/services/database.py`
  - `backend/app/agents/context_agent.py`
  - `backend/app/agents/orchestrator.py`
  - `backend/app/services/analysis_service.py`
  - `backend/app/api/analysis.py`
  - `backend/app/api/agents.py`
  - `backend/app/api/ws.py`
  - `backend/app/api/dependencies.py`
- **Frontend Modified:**
  - `frontend/src/types/ide.ts`
  - `frontend/src/services/apiClient.ts`
  - `frontend/src/hooks/useBackendSocket.ts`
  - `frontend/src/hooks/useIdeWorkspace.ts`
  - `frontend/src/components/layout/TopBar.tsx`
  - `frontend/src/components/agents/AgentsPanel.tsx`
  - `frontend/src/components/findings/AnalysisSummary.tsx`
  - `frontend/src/components/findings/FindingsPanel.tsx`
  - `frontend/src/pages/IdeWorkspacePage.tsx`
- **Tests Created/Modified:**
  - `tests/test_phase4_risk_and_policy.py` (New: 64 tests)
  - `tests/test_phase4_approval_and_audit.py` (New: 20 tests)
  - `tests/test_phase4_integration.py` (New: 8 tests)
  - `tests/test_api_and_security.py` (Updated assertions for Phase 4)
  - `tests/test_phase3_api.py` (Updated assertions for Phase 4)

### Verification & Test Results
- `ruff check backend tests` -> **All checks passed!** (exit 0)
- `pytest` -> **120 passed, 1 skipped** in 48.82s (100% pass rate across Phase 1, Phase 2, Phase 3, and Phase 4)
- `npm run build` (`tsc -b && vite build`) -> **Passed with 0 errors** (1630 modules transformed)
- Read-only safety -> **Verified** (approval action performs zero workspace source code modifications)
- Hard safety blocks -> **Verified** (attempts to approve CRITICAL or destructive findings fail with HTTP 403 `POLICY_BLOCKED_DECISION`)
- Renumbered Roadmap -> Updated for future phases (Phase 5: Patch Generation & Diff Review, Phase 6: Unit Test Generation, Phase 7: Validation Loop, Phase 8: Commit Gate)
