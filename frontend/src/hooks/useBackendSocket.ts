import { useEffect, useRef, useState } from "react";
import type { BackendConnectionState } from "../types/ide";

export interface WsStatusPayload {
  type: string;
  phase?: number;
  agent_system_connected?: boolean;
  message?: string;
  stage_id?: string;
  state?: "idle" | "scanning" | "analyzing" | "completed" | "failed";
  progress_percent?: number;
  current_step?: string;
  project_root?: string;
  error?: string | null;
  summary_stats?: Record<string, unknown>;
  run_id?: string;
  scope?: string;
  agent_name?: string;
  duration_ms?: number;
  finding_id?: string;
  title?: string;
  severity?: string;
  confidence?: string;
  file_path?: string;
  line_start?: number | null;
  reason?: string;
  findings_count?: number;
  decision?: string;
  reviewer_identity?: string;
  patch_id?: string;
  test_proposal_id?: string;
  target_test_file?: string;
  validation_id?: string;
  gate_id?: string;
  outcome?: string;
  summary?: Record<string, unknown>;
}

export function useBackendSocket(
  wsUrl: string,
  onEvent?: (payload: WsStatusPayload) => void
) {
  const [wsState, setWsState] = useState<BackendConnectionState>("connecting");
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;

  useEffect(() => {
    let disposed = false;
    let socket: WebSocket | null = null;
    let connectTimer: number | null = null;
    let reconnectTimer: number | null = null;
    let pingTimer: number | null = null;

    const connect = () => {
      if (disposed) return;
      setWsState("connecting");
      try {
        socket = new WebSocket(wsUrl);
      } catch {
        setWsState("disconnected");
        reconnectTimer = window.setTimeout(connect, 4000);
        return;
      }

      socket.onopen = () => {
        if (disposed) {
          socket?.close();
          return;
        }
        setWsState("connected");
        pingTimer = window.setInterval(() => {
          if (socket && socket.readyState === WebSocket.OPEN) {
            socket.send("ping");
          }
        }, 20000);
      };

      socket.onmessage = (event) => {
        if (disposed) return;
        try {
          const data = JSON.parse(event.data) as WsStatusPayload;
          onEventRef.current?.(data);
        } catch {
          // Ignore malformed message
        }
      };

      socket.onerror = () => {
        if (!disposed) setWsState("disconnected");
      };

      socket.onclose = () => {
        if (pingTimer !== null) {
          window.clearInterval(pingTimer);
          pingTimer = null;
        }
        if (!disposed) {
          setWsState("disconnected");
          reconnectTimer = window.setTimeout(connect, 4000);
        }
      };
    };

    // Short delay prevents React StrictMode synthetic unmount from closing a CONNECTING socket
    connectTimer = window.setTimeout(connect, 30);

    return () => {
      disposed = true;
      if (connectTimer !== null) window.clearTimeout(connectTimer);
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
      if (pingTimer !== null) window.clearInterval(pingTimer);
      if (socket && socket.readyState === WebSocket.OPEN) {
        socket.close();
      }
    };
  }, [wsUrl]);

  return wsState;
}

