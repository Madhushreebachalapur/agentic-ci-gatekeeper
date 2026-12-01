# Architecture Overview — Agentic CI Gatekeeper IDE (Phase 2)

## 1. High-Level Separation of Concerns

```
Frontend (React + TS + Monaco)
  ├── pages/IdeWorkspacePage.tsx        (3-pane resizable IDE + Right Inspector tabs)
  ├── hooks/useIdeWorkspace.ts          (Workspace, scope, scan, AST, context pack state)
  ├── hooks/useBackendSocket.ts         (WebSocket `/ws/status` + `agent_stage_update`)
  ├── services/apiClient.ts             (Typed REST client)
  └── components/
       ├── {layout,explorer,editor,panels,agents,modals}/
       └── context/                     (RepositoryContext, FunctionExplorer, ContextPack)

Backend (FastAPI, Modular)
  ├── api/                              (REST routers, WS manager, DI, error handlers)
  ├── context_engine/
  │    ├── change_detection.py          (Git + IDE unsaved + 4 scopes + non-Git fallback)
  │    ├── scanner.py                   (.gitignore, exclusions, secrets block, metadata)
  │    ├── language_analyzer.py         (LanguageAnalyzer ABC + unsupported fallback)
  │    ├── python_ast_analyzer.py       (Python stdlib `ast` structural extraction)
  │    ├── relationship_analyzer.py     (Imports, callers, dependencies, tests, unresolved)
  │    ├── context_retrieval.py         (Ranked selection + `why_included`)
  │    ├── context_pack.py              (Versioned ContextPack v2.0.0 builder)
  │    └── coordinator.py               (Deduped background scans + WS progress broadcast)
  ├── git_integration/git_service.py    (Read-only Git CLI + `-U0` changed line hunks)
  ├── services/                         (Project, File, Terminal, SQLite Database)
  ├── utils/                            (Path security, domain exceptions, logging)
  ├── config/settings.py                (Env-driven Pydantic Settings)
  └── ai_boundary/                      (Phase 3+ LLM & LangGraph interfaces)
```

## 2. Security & Boundary Guarantees

- **Root Containment (`path_security.py`):** All Phase 1 and Phase 2 endpoints validate paths via `normalize_relative_path` and `resolve_safe_path`, blocking `..`, absolute/drive paths, null bytes, and symlink escapes.
- **Secret Exclusion:** `RepoScannerService` matches `.env*`, key/cert files, credential/secret/token patterns before reading file bytes, ensuring secrets never enter source caches or `ContextPack` objects.
- **No Code Execution:** Python `ast.parse()` inspects syntax trees statically without importing or running project code.
- **Read-Only Git:** `GitService` only executes read-only inspection commands (`rev-parse`, `branch --show-current`, `status`, `diff`).

## 3. Phase 3 Extension Point

Phase 3 plugs `LogicAnalysisAgent` into `ai_boundary/orchestrator.py` and `ServiceContainer`, passing `ContextPack` (`schema_version="2.0.0"`) to a configured `BaseLLMProvider` and streaming findings via `WsManager` to the `AgentsPanel` and `Problems` tab.

---

## Phase 4 & Phase 5 Extensions

- **Phase 4 (Risk & HITL Approvals):** Deterministic `RiskScoringEngine` (`scoring_config.py`, `risk_rules_v1.0`) and `PolicyEngine` (`ALLOW_AUTO_FIX`, `REQUIRE_REVIEW`, `REQUIRE_APPROVAL`, `BLOCK`) evaluate every finding after Phase 3 review. `ApprovalService` enforces HITL transitions and `AuditService` records append-only events in SQLite.
- **Phase 5 (Patch Generation & Safe Application):** `PatchEligibilityService` gates generation/approval/apply using Phase 4 records (refusing `BLOCK` and hard-safety flags entirely). `PatchGenerationAgent` (`patch_gen_v1`) returns localized `PatchEditBlock`s; `validator.py` and `diff_service.py` deterministically apply edits, verify `ast.parse` and safety patterns, and compute `unified_diff`. `PatchService` enforces the patch state machine, SHA-256 staleness, unsaved-buffer protection, and atomic `tempfile` + `os.fsync` + `os.replace` writes.

## Renumbered Roadmap
- **Phase 6:** Unit Test Generation *(gated by Phase 4/5 approvals)*
- **Phase 7:** Test Execution & Validation Loop
- **Phase 8:** Evidence-Based Commit Gate & CI Enforcement
