"""Backend API, security, Git integration, and terminal sandbox tests."""

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.utils.exceptions import PathTraversalError
from app.utils.path_security import resolve_safe_path


def test_health_endpoint(client: TestClient) -> None:
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["phase"] == 1
    assert data["sqlite_ok"] is True
    assert data["agent_system_connected"] is False


def test_open_project_and_file_roundtrip(client: TestClient, temp_workspace: Path) -> None:
    open_res = client.post("/api/v1/projects/open", json={"path": str(temp_workspace)})
    assert open_res.status_code == 200
    proj = open_res.json()
    assert proj["name"] == "sample_project"
    assert proj["is_git_repo"] is False

    tree_res = client.get("/api/v1/projects/tree")
    assert tree_res.status_code == 200
    tree = tree_res.json()
    assert tree["project_name"] == "sample_project"
    names = [node["name"] for node in tree["tree"]]
    assert "src" in names
    assert "README.md" in names

    read_res = client.get("/api/v1/files/read", params={"path": "src/main.py"})
    assert read_res.status_code == 200
    file_data = read_res.json()
    assert file_data["language"] == "python"
    assert "def add" in file_data["content"]

    updated = "def add(a: int, b: int) -> int:\n    return a + b + 0\n"
    save_res = client.put(
        "/api/v1/files/save", json={"path": "src/main.py", "content": updated}
    )
    assert save_res.status_code == 200
    assert save_res.json()["saved"] is True
    assert (temp_workspace / "src" / "main.py").read_text(encoding="utf-8") == updated


def test_file_error_cases(client: TestClient, temp_workspace: Path) -> None:
    client.post("/api/v1/projects/open", json={"path": str(temp_workspace)})

    missing = client.get("/api/v1/files/read", params={"path": "does_not_exist.py"})
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "FILE_NOT_FOUND"

    binary = client.get("/api/v1/files/read", params={"path": "binary.bin"})
    assert binary.status_code == 415
    assert binary.json()["error"]["code"] == "BINARY_FILE_UNSUPPORTED"

    oversized = client.get("/api/v1/files/read", params={"path": "large.txt"})
    assert oversized.status_code == 413
    assert oversized.json()["error"]["code"] == "FILE_TOO_LARGE"

    as_dir = client.get("/api/v1/files/read", params={"path": "src"})
    assert as_dir.status_code == 415
    assert as_dir.json()["error"]["code"] == "UNSUPPORTED_FILE"


@pytest.mark.parametrize(
    "bad_path",
    [
        "../outside_secret.txt",
        "src/../../outside_secret.txt",
        "/etc/passwd",
        "C:\\Windows\\System32\\drivers\\etc\\hosts",
        "src\x00main.py",
    ],
)
def test_path_traversal_blocked(
    client: TestClient, temp_workspace: Path, bad_path: str
) -> None:
    client.post("/api/v1/projects/open", json={"path": str(temp_workspace)})

    read_res = client.get("/api/v1/files/read", params={"path": bad_path})
    assert read_res.status_code == 403
    assert read_res.json()["error"]["code"] == "PATH_TRAVERSAL_BLOCKED"

    save_res = client.put(
        "/api/v1/files/save", json={"path": bad_path, "content": "pwned"}
    )
    assert save_res.status_code == 403
    assert save_res.json()["error"]["code"] == "PATH_TRAVERSAL_BLOCKED"


def test_symlink_escape_blocked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "proj"
    root.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")
    link_path = root / "escape.txt"

    try:
        os.symlink(outside, link_path)
    except OSError:
        # Unprivileged Windows accounts may disallow OS symlink creation; test resolver explicitly
        real_orig = os.path.realpath

        def fake_realpath(p):
            if str(p).endswith("escape.txt"):
                return str(outside)
            return real_orig(p)

        monkeypatch.setattr(os.path, "realpath", fake_realpath)
        monkeypatch.setattr(Path, "is_symlink", lambda self: self.name == "escape.txt")

    with pytest.raises(PathTraversalError):
        resolve_safe_path(root, "escape.txt")


def test_git_status_and_diff_and_non_git_degradation(
    client: TestClient, temp_workspace: Path, temp_git_repo: Path
) -> None:
    # Non-Git folder
    client.post("/api/v1/projects/open", json={"path": str(temp_workspace)})
    non_git = client.get("/api/v1/git/status")
    assert non_git.status_code == 200
    assert non_git.json()["is_git_repo"] is False
    assert non_git.json()["branch"] is None

    # Real Git repo
    client.post("/api/v1/projects/open", json={"path": str(temp_git_repo)})
    git_res = client.get("/api/v1/git/status")
    assert git_res.status_code == 200
    status_data = git_res.json()
    assert status_data["is_git_repo"] is True
    assert status_data["branch"] == "main"
    assert status_data["is_dirty"] is True
    paths = {f["path"]: f["status_label"] for f in status_data["files"]}
    assert paths["app.py"] == "modified"
    assert paths["notes.txt"] == "untracked"

    diff_res = client.get("/api/v1/git/diff", params={"path": "app.py"})
    assert diff_res.status_code == 200
    assert diff_res.json()["has_diff"] is True
    assert "hello world" in diff_res.json()["diff"]


def test_sandboxed_terminal(client: TestClient, temp_workspace: Path) -> None:
    client.post("/api/v1/projects/open", json={"path": str(temp_workspace)})

    ok_pwd = client.post("/api/v1/terminal/execute", json={"command": "pwd"})
    assert ok_pwd.status_code == 200
    assert ok_pwd.json()["exit_code"] == 0
    assert "sample_project" in ok_pwd.json()["stdout"]

    ok_cat = client.post("/api/v1/terminal/execute", json={"command": "cat README.md"})
    assert ok_cat.status_code == 200
    assert "Sample Project" in ok_cat.json()["stdout"]

    for dangerous in [
        "rm -rf .",
        "python -c 'print(1)'",
        "echo hi && whoami",
        "cat ../outside_secret.txt",
        "git commit -m nope",
    ]:
        bad = client.post("/api/v1/terminal/execute", json={"command": dangerous})
        assert bad.status_code == 403
        assert bad.json()["error"]["code"] in {
            "TERMINAL_COMMAND_REJECTED",
            "PATH_TRAVERSAL_BLOCKED",
        }


def test_agent_status_and_websocket(client: TestClient) -> None:
    res = client.get("/api/v1/agents/status")
    assert res.status_code == 200
    data = res.json()
    assert data["connected"] is False
    assert data["phase"] == 6
    assert len(data["stages"]) == 7
    assert data["stages"][0]["id"] == "repository_context"
    assert data["stages"][0]["status"] == "idle"
    risk_stage = next(s for s in data["stages"] if s["id"] == "risk_approval")
    assert risk_stage["status"] == "idle"

    with client.websocket_connect("/ws/status") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "connection_status"
        assert msg["phase"] == 6
        assert msg["agent_system_connected"] is False
        ws.send_text("ping")
        pong = ws.receive_json()
        assert pong["type"] == "pong"
