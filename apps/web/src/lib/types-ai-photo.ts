export type PhotoFinding = {
  id: string; position: number; category: "safety" | "quality" | "progress" | "material" | "other"; label: string; description: string | null;
  severity: "low" | "medium" | "high" | "critical" | null; region: { x1: number; y1: number; x2: number; y2: number } | null;
  confidence: number; status: "proposed" | "confirmed" | "rejected"; issue_id: string | null; decided_by_name: string | null; decided_at: string | null;
};
export type PhotoAnalysis = {
  id: string; photo_id: string; status: "ok" | "error"; provider: string; model: string | null; summary: string | null; message: string | null;
  created_at: string; created_by_name: string | null; findings: PhotoFinding[]; can_decide: boolean; disclaimer: string;
};
export type PhotoInfo = {
  id: string; project_id: string; entry_id: string; entry_date: string; file_name: string; caption: string | null; url: string | null;
  author_name: string | null; created_at: string; can_analyze: boolean; vision_ready: boolean; analyses: PhotoAnalysis[];
};
export const PHOTO_CATEGORY: Record<PhotoFinding["category"], string> = {
  safety: "BOZP", quality: "Kvalita", progress: "Postup prác", material: "Materiál", other: "Iné",
};
export const PHOTO_SEVERITY: Record<NonNullable<PhotoFinding["severity"]>, string> = {
  low: "nízka", medium: "stredná", high: "vysoká", critical: "kritická",
};
