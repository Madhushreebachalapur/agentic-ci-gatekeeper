# Agentic CI Gatekeeper IDE

A browser-based, VS Code-inspired IDE featuring a multi-agent AI pipeline for contextual logic bug detection. It inspects local repositories, detects Git and IDE-session changes, extracts Python structural context via `ast`, maps cross-file relationships, and uses collaborative AI agents (Context Agent, Logic Analysis Agent, and independent Finding Reviewer Agent) to detect real defects before code reaches CI.

**Current Scope:** **Phase 3 — Multi-Agent AI Orchestration + Contextual Logic Bug Detection.**
Analysis is strictly **READ-ONLY** with respect to the developer's project. Code correction, test execution, risk approval, and commit-gate decisions arrive in Phases 4–8.

---

## Tech Stack

- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, Monaco Editor (`@monaco-editor/react`), Lucide Icons
- **Backend:** Python 3.14, FastAPI, Pydantic v2, Uvicorn, WebSockets, Python `ast`, OpenAI Python SDK (`openai==1.90.0`)
- **Database:** SQLite (`projects`, `app_state`, `analysis_runs`, `analysis_findings`)
- **Tooling:** Git CLI (read-only), Pytest, Ruff

---

## Prerequisites

- **Python:** 3.12+ (verified on Python 3.14.0)
- **Node.js & npm:** Node 20+ / npm 10+ (verified on Node v22.20.0, npm 10.9.3)
- **Git:** Installed and available on `PATH` (optional — IDE degrades gracefully for non-Git directories)
- **OpenAI API Key (Optional for live LLM calls):** If unconfigured, the app falls back to honest warning states; automated test suites run without network access using `MockLLMProvider`.

---

## Installation & Environment Setup

1. **Configure Environment Variables:**
   ```powershell
   Copy-Item .env.example .env
   ```
   To enable live AI analysis, set your OpenAI API key in `.env`:
   ```ini
   LLM_PROVIDER=openai
   LLM_MODEL=gpt-4o-mini
   OPENAI_API_KEY=sk-...
   ```
   > API keys are server-side environment variables only and are never exposed to the frontend, logged, or returned in responses.

2. **Backend Setup:**
   ```powershell
   cd backend
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

3. **Frontend Setup:**
   ```powershell
   cd frontend
   npm install
   ```

---

## Running the Application

Start both servers in separate terminals from `agentic-ci-gatekeeper/`:

1. **Start Backend (FastAPI on `127.0.0.1:8000`):**
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

2. **Start Frontend (Vite on `127.0.0.1:5173`):**
   ```powershell
   cd frontend
   npm run dev
   ```

3. Open `http://127.0.0.1:5173/` in your browser.

---

## Phase 3 Features

### 1. Multi-Agent AI Pipeline
- **Agent 1: Repository Context Agent (Deterministic):** Reuses the Phase 2 context engine to package targeted source code, import graphs, callers, dependencies, and test topology into `ContextPack v2.0.0` payloads with token estimation and scope caps.
- **Agent 2: Logic Analysis Agent (LLM):** Consumes context packages, reasons about behavioral invariants, off-by-one errors, operator flaws, edge cases, and contradictions with callers or tests. Requires concrete cited evidence.
- **Agent 3: Finding Reviewer Agent (Independent LLM):** Receives candidate findings and evaluates them against raw source code without seeing the Logic Agent's chain-of-thought. Confirms, refines, or rejects findings to prevent hallucinations.
- **Deterministic Line Verifier:** Validates quoted snippets against actual on-disk file bytes to ensure cited line numbers are verified and accurate.

### 2. Live WebSocket Streaming & Findings UI
- Real-time stage progress (`analysis_started`, `agent_started`, `agent_completed`, `finding_accepted`, `finding_rejected`, `analysis_completed`).
- Dedicated **Findings Panel** with severity badges (Critical, High, Medium, Low, Informational), confidence ratings, line jump triggers, expandable evidence snippets, and reviewer verdicts.
- Toggleable accordion for findings rejected by the independent Reviewer.
- Clear, honest empty states ("No issues detected in analyzed scope" with explicit disclaimer that no tool guarantees bug-free code).

### 3. Security & Safety
- **Strictly READ-ONLY:** Analysis never modifies project files, applies patches, or executes target code (enforced and tested via SHA-256 integrity checks).
- **Prompt-Injection Resistance:** Untrusted repository code and comments are enclosed in strict delimiters (`=== BEGIN UNTRUSTED REPOSITORY CONTENT ===`) with explicit policy boundaries preventing embedded code directives from hijacking agents.

---

## Phase 2 Features

### 1. Change Detection Engine & Analysis Scopes
- **Git Status Classification (Read-Only):** Detects `modified`, `staged`, `unstaged`, `untracked`, `deleted`, and `renamed` files, plus changed line ranges parsed from `git diff -U0`.
- **IDE Session Tracking:** Merges unsaved editor buffers (`unsaved_in_ide`) with on-disk Git changes.
- **Non-Git Fallback:** Tracks IDE unsaved edits only and explicitly surfaces which Git capabilities are unavailable.
- **Four Real Scopes:** `Current File`, `Modified Files`, `Staged Files`, and `Entire Project` — selectable in the top bar and evaluated on explicit scan/save/refresh (never per keystroke).

### 2. Repository Scanner & Security Exclusions
- Honors root and nested `.gitignore` rules plus configurable default exclusions (`.git`, `node_modules`, `.venv`, `venv`, `__pycache__`, `dist`, `build`, `coverage`, `.mypy_cache`, `.pytest_cache`, `.ruff_cache`, etc.).
- **Sensitive-File Protection:** Never reads `.env*`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `*credentials*`, `*secret*`, `*token*`, `id_rsa*`, `.npmrc`, or `.pypirc` into source caches or context packs.
- Skips binary and oversized files (`MAX_SCAN_FILE_BYTES`, default 512 KiB), detects languages, package manifests (`pyproject.toml`, `requirements*.txt`, `package.json`), configs, test files/directories, Python version hints, and frameworks.
- Never executes scanned code and preserves strict Phase 1 project-root path traversal & symlink-escape checks.

### 3. Code Structure & Relationship Analysis (Python `ast`)
- **Supported Language:** Python (via stdlib `ast`). Non-Python languages (JS/TS/etc.) are indexed as files and reported honestly as unsupported for structural AST parsing in Phase 2 behind the `LanguageAnalyzer` interface.
- **Extracted Structure:** Top-level functions, async functions, classes, methods, nested functions, parameters (with annotations and default flags), return annotations, docstrings, decorators, imports, globals, and start/end line ranges. Syntax errors are captured per file without crashing the scan.
- **Relationships:** Resolves intra-repository imports, same-file and cross-file function/method calls, callers, dependencies, related class members, and related test functions/files — while explicitly listing unresolved, dynamic, or un-inferred calls in `unresolved_references`.

### 4. Context Retrieval & Versioned Context Pack (`v2.0.0`)
- Relevance-ranked selection with item/character caps (`CONTEXT_PACK_MAX_ITEMS`, `CONTEXT_PACK_MAX_CHARS`).
- Every context item includes `file_path`, `context_type`, `symbol_name`, `line_range`, `relationship`, and **`why_included`**.
- `ContextPack` bundles target source/symbol, related context items, project metadata, Git change/diff info, limitations/unresolved references, and truncation metadata.

### 5. Frontend Phase 2 Views
- **Top Bar:** Scope selector (`Current File`, `Modified Files`, `Staged Files`, `Entire Project`) + `Scan Context` action.
- **Git / Changes Sidebar:** Unsaved IDE files, Git staged/modified/untracked/deleted/renamed lists, read-only diff modal, and one-click Context Pack build.
- **Agents Tab:** Live `Repository Context` agent status (`Idle` / `Scanning` / `Analyzing` / `Completed` / `Failed`) updated via `/ws/status`; Stages 2–7 remain `"Not implemented"`.
- **Context Tab:** Repository scan metrics, languages, dependencies, discovered tests, security exclusions, syntax errors, and limitations.
- **Symbols Tab (Function Explorer):** File imports, symbols, signatures, callers, dependencies, related tests, jump-to-line in Monaco, and one-click symbol Context Pack generation.
- **Pack Tab (Context Viewer):** Structured inspection of every `ContextItem` (`why_included`, snippet, line range), change metadata, limitations, and raw JSON toggle.

---

## Phase 2 API Endpoints

All endpoints are prefixed with `/api/v1` (unless noted) and strictly scoped to the active project root:

- `POST /context/scan` — Trigger (or deduplicate) background repository scan (`?sync=true` optional)
- `GET /context/scan/status` — Current scan job status & progress
- `GET /context/summary` — Repository scan summary (`RepoScanSummary`)
- `GET /context/changes` & `POST /context/changes` — Change detection & scope resolution (supports `unsaved_paths`)
- `GET /context/structure?path=...` — AST structure for a file
- `GET /context/symbols?path=...` — Extracted symbols (file or full repo)
- `GET /context/symbol-detail?path=...&symbol=...` — Symbol metadata, source snippet, callers, dependencies, related tests
- `GET /context/relationships?path=...&symbol=...` — File/symbol relationship graph & unresolved calls
- `POST /context/retrieve` — Ranked context items with `why_included`
- `POST /context/pack` — Build full versioned `ContextPack` (`schema_version: "2.0.0"`)
- `GET /agents/status` — Live `repository_context` stage status + Phase 3–8 placeholders
- `WS /ws/status` — Real-time `agent_stage_update` progress & connection heartbeats

---

## Reproducing the Phase 2 Demo (`samples/demo_calculator/`)

A standalone sample Git repository is included at `samples/demo_calculator/` (`calculator.py`, `main.py`, `tests/test_calculator.py`, `pyproject.toml`):

1. Start the backend and frontend servers and open `http://127.0.0.1:5173/`.
2. Click **Open Project** and select `agentic-ci-gatekeeper/samples/demo_calculator`.
3. Click **Scan Context** in the top bar (watch `Repository Context` transition through live states in **Agents**, then inspect counts in **Context**).
4. Open `calculator.py` in the Explorer, edit `subtract(a, b)` (e.g. add a comment or adjust expression), and save with `Ctrl/Cmd + S`.
5. Switch to the **Git** sidebar tab to confirm `calculator.py` is listed as `modified`.
6. Open the **Symbols** tab with `calculator.py` active:
   - Select `subtract` -> **Callers (0)** and **Related Tests (0)** are reported honestly; click **Context Pack** to inspect its pack and limitations.
   - Select `calculate_total` -> **Callers** surfaces `main.py::main`, **Dependencies** surfaces `calculator.py::add`, and **Related Tests** surfaces `tests/test_calculator.py::test_calculate_total`; click **Context Pack** to see each item and why it was included.

---

## Known Limitations (Phase 2)

- Structural AST extraction currently supports **Python only**; other languages are indexed as files and reported as unsupported for AST parsing.
- Dynamic Python calls (`getattr`, callbacks, un-typed chained attribute calls like `obj.foo().bar()`) cannot be resolved statically and are reported explicitly under `unresolved_references`.
- No AI/LLM analysis, automated bug detection, patching, or commit gate decisions exist yet.

## What Phase 3 Will Implement

- **Multi-Agent Orchestration & Contextual Logic Bug Detection:** Wire a real LangGraph-style orchestrator and `BaseLLMProvider` implementation consuming `ContextPack` v2.0.0 payloads to detect contextual logic flaws, edge-case regressions, and invariant violations, streaming findings into the **AI Agents** and **Problems** panels.
