"""Phase 2 tests for Change Detection, Scanner, AST, Relationships, and Context Packs."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config.settings import Settings
from app.context_engine.scanner import RepoScannerService
from app.main import create_app


@pytest.fixture()
def phase2_client(tmp_path: Path) -> TestClient:
    db_path = tmp_path / "phase2_test.db"
    settings = Settings(
        app_env="test",
        sqlite_db_path=db_path,
        max_file_size_bytes=4096,
        max_scan_file_bytes=2048,
        context_pack_max_items=20,
        terminal_enabled=True,
    )
    app = create_app(custom_settings=settings)
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def rich_python_repo(tmp_path: Path) -> Path:
    git_exe = shutil.which("git")
    assert git_exe is not None

    repo = tmp_path / "calc_repo"
    repo.mkdir()
    (repo / "tests").mkdir()
    (repo / "node_modules").mkdir()
    (repo / "__pycache__").mkdir()
    (repo / "ignored_dir").mkdir()

    (repo / ".gitignore").write_text("ignored_dir/\n*.generated.py\n", encoding="utf-8")
    (repo / ".env").write_text("SECRET_API_KEY=do_not_read_me\n", encoding="utf-8")
    (repo / "credentials.json").write_text('{"token":"topsecret"}\n', encoding="utf-8")
    (repo / "node_modules" / "pkg.py").write_text("def ignored():\n    pass\n", encoding="utf-8")
    (repo / "ignored_dir" / "skip.py").write_text("def skipped():\n    pass\n", encoding="utf-8")
    (repo / "foo.generated.py").write_text("def gen():\n    pass\n", encoding="utf-8")
    (repo / "huge.py").write_text("# " + ("x" * 4096), encoding="utf-8")
    (repo / "helper.js").write_text("export function jsHelper() { return 1; }\n", encoding="utf-8")
    (repo / "broken.py").write_text("def bad(:\n    pass\n", encoding="utf-8")

    (repo / "pyproject.toml").write_text(
        '[project]\nname = "calc-demo"\nrequires-python = ">=3.12"\n'
        'dependencies = ["pytest>=8.0"]\n',
        encoding="utf-8",
    )

    (repo / "calculator.py").write_text(
        '"""Calculator utilities."""\n\n'
        "GLOBAL_TAX = 0.08\n\n"
        "class Engine:\n"
        '    """Simple calculation engine."""\n\n'
        "    def scale(self, x: int) -> int:\n"
        "        return self._double(x)\n\n"
        "    def _double(self, val: int) -> int:\n"
        "        return val * 2\n\n"
        "def add(a: int, b: int) -> int:\n"
        '    """Add two integers."""\n'
        "    return a + b\n\n"
        "def subtract(a: int, b: int) -> int:\n"
        "    return a - b\n\n"
        "def calculate_total(items: list[int], dyn=None) -> int:\n"
        "    def inner_sum(vals: list[int]) -> int:\n"
        "        return sum(vals)\n"
        "    if dyn is not None:\n"
        "        dyn()\n"
        "    return add(inner_sum(items), 0)\n",
        encoding="utf-8",
    )

    (repo / "main.py").write_text(
        "from calculator import calculate_total\n\n"
        "def main() -> int:\n"
        "    return calculate_total([1, 2, 3])\n",
        encoding="utf-8",
    )

    (repo / "tests" / "test_calculator.py").write_text(
        "from calculator import calculate_total\n\n"
        "def test_calculate_total() -> None:\n"
        "    assert calculate_total([2, 3]) == 5\n",
        encoding="utf-8",
    )

    subprocess.run([git_exe, "init", "-b", "main"], cwd=repo, check=True, capture_output=True)  # noqa: S603
    subprocess.run(  # noqa: S603
        [git_exe, "config", "user.email", "test@example.com"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    subprocess.run(  # noqa: S603
        [git_exe, "config", "user.name", "Test User"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    subprocess.run(  # noqa: S603
        [git_exe, "add", "calculator.py", "main.py", "tests/test_calculator.py", "pyproject.toml"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    subprocess.run([git_exe, "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)  # noqa: S603

    # Create staged, unstaged, and untracked changes
    (repo / "main.py").write_text(
        "from calculator import calculate_total\n\n"
        "def main() -> int:\n"
        "    return calculate_total([4, 5, 6])\n",
        encoding="utf-8",
    )
    subprocess.run([git_exe, "add", "main.py"], cwd=repo, check=True, capture_output=True)  # noqa: S603

    calc_text = (repo / "calculator.py").read_text(encoding="utf-8")
    (repo / "calculator.py").write_text(
        calc_text.replace("return a - b", "return a - b  # edited"),
        encoding="utf-8",
    )
    (repo / "new_module.py").write_text("def helper() -> None:\n    pass\n", encoding="utf-8")
    return repo


def test_repo_scanner_exclusions_secrets_syntax_and_large_files(
    phase2_client: TestClient, rich_python_repo: Path
) -> None:
    phase2_client.post("/api/v1/projects/open", json={"path": str(rich_python_repo)})
    scan_res = phase2_client.post("/api/v1/context/scan?sync=true", json={"force": True})
    assert scan_res.status_code == 200
    assert scan_res.json()["state"] == "completed"

    summary_res = phase2_client.get("/api/v1/context/summary")
    assert summary_res.status_code == 200
    summary = summary_res.json()

    scanned_paths = {f["path"] for f in summary["files"]}
    assert "calculator.py" in scanned_paths
    assert "main.py" in scanned_paths
    assert "tests/test_calculator.py" in scanned_paths
    assert "helper.js" in scanned_paths

    # Ignored & gitignore exclusions
    assert "node_modules/pkg.py" not in scanned_paths
    assert "ignored_dir/skip.py" not in scanned_paths
    assert "foo.generated.py" not in scanned_paths
    assert summary["gitignore_loaded"] is True

    # Sensitive files excluded without reading
    assert ".env" not in scanned_paths
    assert "credentials.json" not in scanned_paths
    assert summary["excluded_sensitive_count"] >= 2

    # Large file skipped cleanly
    assert "huge.py" not in scanned_paths
    assert summary["skipped_oversized_count"] >= 1

    # Syntax errors reported without crashing scan
    assert any(err["path"] == "broken.py" for err in summary["syntax_errors"])

    # Unsupported language reported honestly
    assert any(u["language"] == "javascript" for u in summary["unsupported_languages"])

    # Metadata
    assert summary["metadata"]["python_version_hint"] == ">=3.12"
    assert "Pytest" in summary["metadata"]["frameworks"]


def test_scanner_never_reads_sensitive_bytes(tmp_path: Path) -> None:
    proj = tmp_path / "secret_proj"
    proj.mkdir()
    secret_file = proj / ".env"
    secret_file.write_text("TOP_SECRET_VALUE=12345", encoding="utf-8")
    scanner = RepoScannerService(Settings(app_env="test"))
    artifact = scanner.scan_repository(proj)
    assert ".env" not in artifact.sources
    assert artifact.summary.excluded_sensitive_count == 1


def test_ast_extraction_and_relationships(
    phase2_client: TestClient, rich_python_repo: Path
) -> None:
    phase2_client.post("/api/v1/projects/open", json={"path": str(rich_python_repo)})

    struct_res = phase2_client.get("/api/v1/context/structure", params={"path": "calculator.py"})
    assert struct_res.status_code == 200
    struct = struct_res.json()
    assert struct["supported"] is True
    qnames = {s["qualified_name"]: s for s in struct["symbols"]}
    assert "Engine" in qnames
    assert "Engine.scale" in qnames
    assert "Engine._double" in qnames
    assert "add" in qnames
    assert qnames["add"]["docstring"] == "Add two integers."
    assert qnames["add"]["return_annotation"] == "int"
    assert [p["name"] for p in qnames["add"]["parameters"]] == ["a", "b"]
    assert "calculate_total.inner_sum" in qnames
    assert any(g["name"] == "GLOBAL_TAX" for g in struct["globals"])

    # calculate_total -> caller main.py::main, test tests/test_calculator.py::test_calculate_total,
    # dependency calculator.py::add, and unresolved dynamic call `dyn`
    detail_res = phase2_client.get(
        "/api/v1/context/symbol-detail",
        params={"path": "calculator.py", "symbol": "calculate_total"},
    )
    assert detail_res.status_code == 200
    rel = detail_res.json()["relationships"]
    caller_qnames = {c["qualified_name"] for c in rel["callers"]}
    dep_qnames = {d["qualified_name"] for d in rel["dependencies"]}
    test_syms = {t["test_symbol"] for t in rel["related_tests"]}

    assert "main" in caller_qnames
    assert "add" in dep_qnames
    assert "test_calculate_total" in test_syms
    assert len(rel["unresolved_references"]) >= 1

    # subtract has no callers and no tests — must report empty lists honestly
    sub_res = phase2_client.get(
        "/api/v1/context/symbol-detail",
        params={"path": "calculator.py", "symbol": "subtract"},
    )
    assert sub_res.status_code == 200
    sub_rel = sub_res.json()["relationships"]
    assert sub_rel["callers"] == []
    assert sub_rel["related_tests"] == []


def test_change_detection_scopes_and_context_pack(
    phase2_client: TestClient, rich_python_repo: Path
) -> None:
    phase2_client.post("/api/v1/projects/open", json={"path": str(rich_python_repo)})

    # Staged scope -> main.py
    staged_res = phase2_client.post(
        "/api/v1/context/changes",
        json={"scope": "staged_files", "current_file": "calculator.py", "unsaved_paths": []},
    )
    assert staged_res.status_code == 200
    assert "main.py" in staged_res.json()["scope_files"]
    assert "calculator.py" not in staged_res.json()["scope_files"]

    # Modified scope includes staged, unstaged, untracked, and unsaved IDE files
    mod_res = phase2_client.post(
        "/api/v1/context/changes",
        json={
            "scope": "modified_files",
            "current_file": "calculator.py",
            "unsaved_paths": ["tests/test_calculator.py"],
        },
    )
    assert mod_res.status_code == 200
    mod_data = mod_res.json()
    assert "calculator.py" in mod_data["scope_files"]
    assert "main.py" in mod_data["scope_files"]
    assert "new_module.py" in mod_data["scope_files"]
    assert any(u["path"] == "tests/test_calculator.py" for u in mod_data["unsaved_ide_files"])

    # Context retrieval & pack for calculate_total
    pack_res = phase2_client.post(
        "/api/v1/context/pack",
        json={
            "scope": "current_file",
            "target_file": "calculator.py",
            "target_symbol": "calculate_total",
            "unsaved_paths": [],
            "unsaved_contents": {},
        },
    )
    assert pack_res.status_code == 200
    pack = pack_res.json()
    assert pack["schema_version"] == "2.0.0"
    assert pack["target"]["symbol_name"] == "calculate_total"
    assert pack["change_info"]["is_git_repo"] is True
    assert pack["change_info"]["branch"] == "main"
    types = {item["context_type"] for item in pack["related_context"]}
    assert "target_symbol" in types
    assert "caller" in types
    assert "dependency" in types
    assert "related_test" in types
    assert all(item["why_included"] for item in pack["related_context"])


def test_non_git_empty_repo_and_path_security(
    phase2_client: TestClient, tmp_path: Path
) -> None:
    empty_dir = tmp_path / "empty_non_git"
    empty_dir.mkdir()
    outside = tmp_path / "outside.py"
    outside.write_text("SECRET = 1\n", encoding="utf-8")

    phase2_client.post("/api/v1/projects/open", json={"path": str(empty_dir)})

    scan_res = phase2_client.post("/api/v1/context/scan?sync=true", json={"force": True})
    assert scan_res.status_code == 200
    assert phase2_client.get("/api/v1/context/summary").json()["analyzed_source_files"] == 0

    changes = phase2_client.post(
        "/api/v1/context/changes",
        json={"scope": "staged_files", "current_file": None, "unsaved_paths": ["draft.py"]},
    ).json()
    assert changes["is_git_repo"] is False
    assert changes["scope_files"] == []
    assert changes["scope_empty_reason"] is not None
    assert len(changes["non_git_limitations"]) >= 1
    assert any(u["path"] == "draft.py" for u in changes["unsaved_ide_files"])

    # Path traversal blocked on Phase 2 endpoints
    bad_struct = phase2_client.get("/api/v1/context/structure", params={"path": "../outside.py"})
    assert bad_struct.status_code == 403
    assert bad_struct.json()["error"]["code"] == "PATH_TRAVERSAL_BLOCKED"

    bad_pack = phase2_client.post(
        "/api/v1/context/pack",
        json={"scope": "current_file", "target_file": "../outside.py"},
    )
    assert bad_pack.status_code == 403

    # Symlink escape check
    link_file = empty_dir / "link.py"
    try:
        os.symlink(outside, link_file)
    except OSError:
        pytest.skip("OS user lacks symlink privilege")
    sym_res = phase2_client.get("/api/v1/context/structure", params={"path": "link.py"})
    assert sym_res.status_code == 403
