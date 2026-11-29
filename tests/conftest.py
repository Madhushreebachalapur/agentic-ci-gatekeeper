"""Shared pytest fixtures for backend API and security tests."""

import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config.settings import Settings
from app.main import create_app


@pytest.fixture()
def temp_workspace(tmp_path: Path) -> Path:
    """Create a realistic sample non-Git project directory."""
    proj = tmp_path / "sample_project"
    proj.mkdir()
    (proj / "src").mkdir()
    (proj / "src" / "main.py").write_text(
        "def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8"
    )
    (proj / "README.md").write_text("# Sample Project\n", encoding="utf-8")
    (proj / "binary.bin").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    (proj / "large.txt").write_text("x" * 2048, encoding="utf-8")
    (tmp_path / "outside_secret.txt").write_text("TOP_SECRET", encoding="utf-8")
    return proj


@pytest.fixture()
def temp_git_repo(tmp_path: Path) -> Path:
    """Create a real temporary Git repository with committed, modified, and untracked files."""
    git_exe = shutil.which("git")
    assert git_exe is not None
    repo = tmp_path / "git_project"
    repo.mkdir()
    subprocess.run([git_exe, "init", "-b", "main"], cwd=repo, check=True, capture_output=True)  # noqa: S603
    subprocess.run(  # noqa: S603
        [git_exe, "config", "user.email", "ci@example.com"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    subprocess.run(  # noqa: S603
        [git_exe, "config", "user.name", "CI Gatekeeper"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    app_py = repo / "app.py"
    app_py.write_text("def greet():\n    return 'hello'\n", encoding="utf-8")
    subprocess.run([git_exe, "add", "app.py"], cwd=repo, check=True, capture_output=True)  # noqa: S603
    subprocess.run([git_exe, "commit", "-m", "initial"], cwd=repo, check=True, capture_output=True)  # noqa: S603

    # Modify tracked file and add untracked file
    app_py.write_text("def greet():\n    return 'hello world'\n", encoding="utf-8")
    (repo / "notes.txt").write_text("untracked note\n", encoding="utf-8")
    return repo


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    """FastAPI TestClient backed by an isolated SQLite DB and small max_file_size for tests."""
    db_path = tmp_path / "test_gatekeeper.db"
    test_settings = Settings(
        app_env="test",
        sqlite_db_path=db_path,
        max_file_size_bytes=1024,
        terminal_enabled=True,
    )
    app = create_app(custom_settings=test_settings)
    with TestClient(app) as test_client:
        yield test_client
