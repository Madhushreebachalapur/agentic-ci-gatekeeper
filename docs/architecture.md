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
