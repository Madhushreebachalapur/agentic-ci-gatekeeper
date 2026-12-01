# Agentic CI Gatekeeper IDE

A browser-based, VS Code-inspired IDE featuring a multi-agent AI pipeline for contextual logic bug detection, deterministic risk classification, and Human-in-the-Loop (HITL) approval workflows. It inspects local repositories, detects Git and IDE-session changes, extracts Python structural context via `ast`, maps cross-file relationships, and uses collaborative AI agents (Context Agent, Logic Analysis Agent, and independent Finding Reviewer Agent) followed by deterministic safety policy engines to triage and govern findings before code reaches CI.

**Current Scope:** **Phase 6 MVP — End-to-End Pipeline (Unit Test Generation, Safe Execution, Post-Patch Validation & Deterministic Commit Gate).**
- Full flow: `Analyze -> Finding -> Risk -> Approve Finding -> Generate Patch -> Review Diff -> Approve Patch -> Apply -> Generate Tests -> Approve/Apply Tests -> Run Tests -> Validation Result -> Commit Gate`.
- **Execution Safety Caveat:** Pytest runs in an isolated temp copy (excluding `.git`, `.env*`, venvs) with a scrubbed environment and allowlisted args—**this is not a true OS/container sandbox**; use a container for untrusted code.
- **MVP Limitations:** Post-patch-only validation (pre-patch comparison not implemented), no CLI/CI runner, and no human sign-off override workflow for `REQUIRES_HUMAN_REVIEW`. Never commits, stages, or pushes.

---

## Tech Stack

- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, Monaco Editor (`@monaco-editor/react`), Lucide Icons
- **Backend:** Python 3.14, FastAPI, Pydantic v2, Uvicorn, WebSockets, Python `ast`, OpenAI Python SDK (`openai==1.90.0`)
- **Database:** SQLite (`projects`, `app_state`, `analysis_runs`, `analysis_findings`, `risk_assessments`, `approval_decisions`, `audit_trail`, `patches`, `test_proposals`, `validation_runs`, `commit_gates`)
- **Tooling:** Git CLI (read-only), Pytest, Ruff

---

## Architecture Overview (Phases 1–4)

```mermaid
flowchart TD
    subgraph UI ["Frontend (React + Vite + Monaco)"]
        TopBar["TopBar (Scope Selector & Run Button)"]
        Monaco["Monaco Editor"]
        FindingsPanel["Findings Panel (Risk Badges & HITL Actions)"]
        AuditDrawer["Audit Trail Drawer"]
    end

    subgraph Backend ["FastAPI Backend Services"]
        ContextEng["Phase 2: Context Engine (AST & Change Detection)"]
        Orchestrator["Phase 3: Multi-Agent Orchestrator"]
        RiskEngine["Phase 4: Risk Classification Engine (Deterministic)"]
        PolicyEngine["Phase 4: Policy Decision Engine (Deterministic)"]
        ApprovalService["Phase 4: HITL Approval Service (State Machine)"]
        AuditService["Phase 4: Append-Only Audit Trail"]
        DB[(SQLite DB)]
    end

    TopBar -->|POST /analysis/run| Orchestrator
    Orchestrator --> ContextEng
    ContextEng -->|ContextPack v2.0.0| Orchestrator
    Orchestrator -->|Findings| RiskEngine
    RiskEngine -->|RiskAssessment| PolicyEngine
    PolicyEngine -->|PolicyDecision| ApprovalService
    ApprovalService --> DB
    ApprovalService --> AuditService
    AuditService --> DB
    FindingsPanel -->|POST /finding/{id}/decision| ApprovalService
    ApprovalService -->|WS broadcast| FindingsPanel
    AuditDrawer -->|GET /analysis/audit| AuditService
```

---

## Phase 4: Risk Scoring & Policy Engine

### 1. Risk Scoring Model (0–100 Additive Points)
Scoring rules are versioned (`risk_rules_v1.0`) and completely deterministic:
- **LOW:** 0 – 24
- **MEDIUM:** 25 – 49
- **HIGH:** 50 – 74
- **CRITICAL:** 75 – 100

| Factor | Weight / Max Points | Deterministic Detection Evidence |
|---|---|---|
| **Base Severity** | 0 to 30 pts | Informational (0), Low (8), Medium (16), High (24), Critical (30) |
| **Verification & Confidence** | -10 to +10 pts | Confirmed+High (+10), Plausible (+4), Speculative (-6), Inconclusive (-8), Unverified Line (-10) |
| **Scope of Impact** | 0 to 15 pts | Caller / dependent count from Relationship Analyzer (0 / 5 / 10 / 15) |
| **Sensitive Areas** | +25 pts | Keyword match in path/symbol: `auth`, `password`, `secret`, `token`, `session`, `payment` |
| **Database & Infrastructure** | +25 pts | Regex on SQL DDL (`CREATE/DROP TABLE`), migrations (`alembic`), or paths (`Dockerfile`, CI workflows) |
| **Destructive Operations** | +30 pts | Unfiltered `DELETE FROM`, `DROP TABLE`, `shutil.rmtree`, `--force` flags |
| **Public Interface Impact** | +10 pts | Public symbol with callers outside the defining file |
| **Critical Business Logic** | +10 pts | Path/symbol match: `checkout`, `billing`, `transfer`, `refund`, `gatekeeper` |

### 2. Policy Matrix & Non-Overridable Hard Safety Rules
Every finding produces a deterministic `PolicyOutcome`:
- `ALLOW_AUTO_FIX`: Eligible for automated fix in a future phase (LOW risk, reviewer confirmed, line-verified, no sensitive/DB/destructive flags). *Note: No code is modified in Phase 4.*
- `REQUIRE_REVIEW`: Unverified, speculative, low confidence, or MEDIUM risk findings.
- `REQUIRE_APPROVAL`: HIGH risk, or sensitive area, DB schema, infrastructure, or public API flags.
- `BLOCK`: Hard safety rule triggered by CRITICAL risk or destructive operations.

> **Hard Safety Non-Overridable Rule:**
> If a finding has outcome `BLOCK` (or flags `destructive_operation`), it can **never** be approved for auto-fix or overridden. The backend API strictly returns HTTP 403 `POLICY_BLOCKED_DECISION` and logs the blocked override attempt in the audit trail.

---

## Phase 4: HITL Approval State Machine

```
      +-------------+
      |   PENDING   |
      +------+------+
             |
     +-------+-------+--------------------+
     |               |                    |
     v               v                    v
+----------+   +----------+     +-------------------+
| APPROVED |   | REJECTED |     | CHANGES_REQUESTED |
+----------+   +----------+     +---------+---------+
 (terminal)     (terminal)                |
                                          |
                         +----------------+----------------+
                         |                                 |
                         v                                 v
                   +----------+                      +----------+
                   | APPROVED |                      | REJECTED |
                   +----------+                      +----------+
                    (terminal)                        (terminal)
```
- Non-approvable states: `BLOCKED` (hard policy block), `NOT_APPLICABLE` (`ALLOW_AUTO_FIX`), and `STALE` (finding superseded by a newer run).
- Idempotency: Re-submitting an identical terminal decision returns the existing record cleanly without error.
- Staleness: New analysis runs compute a SHA-256 fingerprint (`file_path::symbol::category::evidence`). Prior matching decisions are marked `STALE` and locked against further modification.

---

## Phase 4 API Endpoints

All endpoints are prefixed with `/api/v1` and strictly scoped to the active project:
- `GET /analysis/run/{run_id}/risk-summary` — Get high-level risk and approval summary (`RunApprovalSummary`)
- `GET /analysis/finding/{finding_id}/risk` — Get detailed `RiskAssessment`, `PolicyDecision`, and `ApprovalRecord`
- `POST /analysis/finding/{finding_id}/decision` — Submit decision (`APPROVE`, `REJECT`, `REQUEST_CHANGES` with comment)
- `GET /analysis/audit` — Paginated append-only audit trail (`?run_id=...&finding_id=...&limit=50&offset=0`)

---

## Phase 5: Patch Generation, Diff Review & Safe Application

- **Eligibility Gate:** Server-side `PatchEligibilityService` enforces reviewer verification, non-staleness, absence of `BLOCK` / hard-safety flags, and prior finding approval when required by policy.
- **Localized Edit Generation & Deterministic Diff:** `PatchGenerationAgent` (`patch_gen_v1`) produces localized `PatchEditBlock`s; deterministic code applies edits, checks `ast.parse` and Phase 4 safety patterns, preserves CRLF/LF, and builds the `difflib.unified_diff`.
- **Separate Approval & Atomic Apply:** `PatchService` enforces `PENDING_REVIEW -> APPROVED -> APPLIED` (or `REJECTED` / `STALE`), verifies SHA-256 file hashes and unsaved IDE buffers, and writes atomically via `tempfile` + `os.fsync()` + `os.replace()`.
- **Phase 5 API Endpoints (`/api/v1`):**
  - `POST /analysis/finding/{finding_id}/patch` — Generate & validate patch proposal
  - `GET /analysis/patch/{patch_id}` & `GET /analysis/patches` — Inspect or list patches
  - `GET /analysis/patch/{patch_id}/diff` — Retrieve unified diff and original/proposed code
  - `POST /analysis/patch/{patch_id}/approve` & `POST /analysis/patch/{patch_id}/reject` — Record patch decision
  - `POST /analysis/patch/{patch_id}/apply` — Atomically apply approved, non-stale patch

---

## Roadmap (Renumbered)

- **Phase 1:** Core IDE Foundation (React/TS/Monaco, FastAPI, SQLite, WebSocket) ✅
- **Phase 2:** AST Context Engine & Change Detection (`ContextPack v2.0.0`) ✅
- **Phase 3:** Multi-Agent AI Orchestration (Context, Logic Analysis, Finding Reviewer) ✅
- **Phase 4:** Risk-Based Decision Engine & Human-in-the-Loop Approvals ✅
- **Phase 5:** Patch Generation, Diff Review & Safe Application ✅
- **Phase 6 MVP:** Unit Test Generation, Safe Execution, Post-Patch Validation & Commit Gate ✅
- **Future (6B+):** Pre-patch reproduction comparison, human sign-off workflow, CLI/CI gate runner

---

## Manual Demo Script (Sample `subtract` Bug Copy)

1. Copy `samples/demo_calculator/` to a temporary folder (never run against the IDE's own source) and add a buggy `subtract(a, b): return a - b - 1` function if not present.
2. Start backend (`uvicorn app.main:app --port 8000`) and frontend (`npm run dev --port 5173`), then open the copied folder via **Open Project**.
3. Switch to **Findings**, select scope **Entire Project**, and click **Analyze**.
4. Expand the `subtract` finding -> **Approve** finding (if `REQUIRE_REVIEW`/`REQUIRE_APPROVAL`) -> click **Generate Fix** -> review diff in Monaco -> **Approve Patch** -> **Apply Approved Patch**.
5. Click **Generate Tests** -> inspect AST scan & test intents -> **Approve Tests** -> **Apply Approved Tests**.
6. Click **Validate** (or open the bottom **Tests** tab and click **Run Validation**) -> confirm `PASS`.
7. Click **Evaluate Commit Gate** -> confirm `READY` (or edit `calculator.py` and re-evaluate to see the gate flip to `BLOCKED` due to stale validation evidence).
