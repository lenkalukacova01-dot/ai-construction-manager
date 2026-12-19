import type { ProjectStatus } from "./types";

export function projectStatusTone(s: ProjectStatus): "neutral" | "ok" | "warn" | "crit" | "info" {
  switch (s) {
    case "in_progress": case "handover": return "info";
    case "completed": return "ok";
    case "suspended": return "warn";
    case "warranty_claim": return "crit";
    default: return "neutral";
  }
}
