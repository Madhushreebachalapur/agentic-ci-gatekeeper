export function formatBytes(bytes: number | null | undefined): string {
  if (bytes == null || Number.isNaN(bytes)) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatTime(isoOrDate: string | Date): string {
  const date = typeof isoOrDate === "string" ? new Date(isoOrDate) : isoOrDate;
  return date.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function getDefaultSettings() {
  return {
    apiBaseUrl:
      (import.meta.env.VITE_API_BASE_URL as string | undefined) ||
      "http://127.0.0.1:8000/api/v1",
    wsUrl:
      (import.meta.env.VITE_WS_URL as string | undefined) ||
      "ws://127.0.0.1:8000/ws/status",
    fontSize: 13,
    tabSize: 4,
    wordWrap: "off" as const,
    minimap: false,
  };
}

