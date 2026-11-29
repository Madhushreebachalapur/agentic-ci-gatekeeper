import {
  File,
  FileCode2,
  FileJson,
  FileSpreadsheet,
  FileText,
  FileType,
  Terminal,
} from "lucide-react";

export function getFileIconSpec(filename: string) {
  const lower = filename.toLowerCase();
  if (lower.endsWith(".py") || lower.endsWith(".pyi")) {
    return { Icon: FileCode2, className: "text-sky-400" };
  }
  if (lower.endsWith(".ts") || lower.endsWith(".tsx")) {
    return { Icon: FileCode2, className: "text-blue-400" };
  }
  if (lower.endsWith(".js") || lower.endsWith(".jsx") || lower.endsWith(".mjs")) {
    return { Icon: FileCode2, className: "text-amber-300" };
  }
  if (lower.endsWith(".json")) {
    return { Icon: FileJson, className: "text-yellow-400" };
  }
  if (lower.endsWith(".md") || lower.endsWith(".mdx") || lower.endsWith(".txt")) {
    return { Icon: FileText, className: "text-slate-300" };
  }
  if (lower.endsWith(".css") || lower.endsWith(".scss") || lower.endsWith(".html")) {
    return { Icon: FileType, className: "text-orange-400" };
  }
  if (lower.endsWith(".yaml") || lower.endsWith(".yml") || lower.endsWith(".toml")) {
    return { Icon: FileSpreadsheet, className: "text-emerald-400" };
  }
  if (lower.endsWith(".sh") || lower.endsWith(".ps1") || lower.endsWith(".bash")) {
    return { Icon: Terminal, className: "text-emerald-300" };
  }
  return { Icon: File, className: "text-slate-400" };
}

