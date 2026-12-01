"""WebSocket endpoint for backend connection, heartbeats, and Phase 3 event streaming."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

logger = logging.getLogger(__name__)
router = APIRouter()


@router.websocket("/ws/status")
async def status_websocket(websocket: WebSocket) -> None:
    container = websocket.app.state.container
    await container.ws_manager.connect(websocket)
    logger.info("WebSocket client connected to /ws/status")

    provider_configured = container.analysis_service.is_provider_configured()
    provider_name = container.llm_provider.provider_name

    msg = (
        f"Phase 6 MVP active: Test Generation, Validation & Commit Gate ({provider_name})."
        if provider_configured
        else "Phase 6 active. LLM provider is unconfigured."
    )

    try:
        await websocket.send_json(
            {
                "type": "connection_status",
                "phase": 6,
                "backend_connected": True,
                "agent_system_connected": False,
                "message": msg,
                "timestamp": datetime.now(UTC).isoformat(),
            }
        )

        while True:
            raw = await websocket.receive_text()

            if raw.strip().lower() == "ping":
                await websocket.send_json(
                    {
                        "type": "pong",
                        "phase": 4,
                        "agent_system_connected": False,
                        "timestamp": datetime.now(UTC).isoformat(),
                    }
                )

    except WebSocketDisconnect:
        container.ws_manager.disconnect(websocket)
        logger.info("WebSocket client disconnected from /ws/status")

    except Exception:
        container.ws_manager.disconnect(websocket)