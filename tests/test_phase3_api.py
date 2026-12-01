"""API and endpoint tests for Phase 3 analysis routes and WebSocket events."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config.settings import Settings
from app.main import create_app


def test_analysis_endpoints_and_provider_status(temp_workspace: Path, tmp_path: Path):
    settings = Settings(
        sqlite_db_path=tmp_path / "api_test.db",
        llm_provider="unconfigured",
    )
    app = create_app(settings)
    client = TestClient(app)

    # 1. Provider status endpoint
    status_res = client.get("/api/v1/analysis/provider-status")
    assert status_res.status_code == 200
    status_data = status_res.json()
    assert status_data["configured"] is False
    assert "not configured" in status_data["message"]

    # 2. Run analysis without open project -> 400 or 409
    res_no_proj = client.post("/api/v1/analysis/run", json={"scope": "entire_project"})
    assert res_no_proj.status_code in {400, 409}

    # 3. Open project
    client.post("/api/v1/projects/open", json={"path": str(temp_workspace)})

    # 4. Trigger analysis with unconfigured provider -> returns unconfigured honest response
    run_res = client.post("/api/v1/analysis/run", json={"scope": "entire_project"})
    assert run_res.status_code == 200
    run_data = run_res.json()
    assert run_data["status"] == "failed"
    assert run_data["provider_unconfigured"] is True
    assert len(run_data["errors"]) > 0

    run_id = run_data["run_id"]

    # 5. Get run by id
    get_res = client.get(f"/api/v1/analysis/run/{run_id}")
    assert get_res.status_code == 200
    assert get_res.json()["run_id"] == run_id

    # 6. List runs
    list_res = client.get("/api/v1/analysis/runs")
    assert list_res.status_code == 200
    assert len(list_res.json()) >= 1

    # 7. Cancel run
    cancel_res = client.delete(f"/api/v1/analysis/run/{run_id}/cancel")
    assert cancel_res.status_code == 200
    assert cancel_res.json()["run_id"] == run_id


def test_phase3_websocket_connection_message(temp_workspace: Path, tmp_path: Path):
    settings = Settings(
        sqlite_db_path=tmp_path / "ws_test.db",
        llm_provider="unconfigured",
    )
    app = create_app(settings)
    client = TestClient(app)

    with client.websocket_connect("/ws/status") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "connection_status"
        assert msg["phase"] == 6
        assert msg["backend_connected"] is True
        assert msg["agent_system_connected"] is False
        assert "Phase 6 active" in msg["message"]
