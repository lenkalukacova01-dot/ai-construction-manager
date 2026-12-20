export type MarkupKind = "arrow" | "cloud" | "rect" | "text" | "pin" | "freehand";

export type Geometry =
  | { x1: number; y1: number; x2: number; y2: number }
  | { x: number; y: number; size?: number }
  | { points: [number, number][] };

export type Markup = {
  id: string; version_id: string; page: number; kind: MarkupKind; geometry: Geometry; color: string; text: string | null;
  status: "open" | "resolved"; photo_url: string | null; issue_id: string | null; issue_status: string | null;
  task_id: string | null; task_status: string | null; carried_from: string | null; created_by_name: string | null;
  created_at: string; updated_at: string; version: number; can_edit: boolean;
};

export type DrawingPages = {
  version_id: string; document_id: string; title: string; version_no: number; page_count: number; can_manage: boolean; can_share: boolean;
};

export type MarkupShare = {
  id: string; version_id: string; version_no: number; page: number | null; label: string; message: string | null; recipients: string[];
  expires_at: string; revoked_at: string | null; access_count: number; last_accessed_at: string | null; created_at: string;
  created_by_name: string | null; active: boolean;
};

export type MarkupShareCreated = MarkupShare & { token: string; path: string; emailed: number; skipped: number };

export type PublicMarkupShare = {
  label: string; message: string | null; page: number | null; expires_at: string; organization: string;
  project: { number: string; name: string }; document: string; version_no: number; file_name: string; mime_type: string;
  shared_by: string | null; page_count: number;
  markups: Pick<Markup, "id" | "page" | "kind" | "geometry" | "color" | "text" | "status" | "photo_url">[];
};

export const KIND_LABEL: Record<MarkupKind, string> = {
  arrow: "Šípka", cloud: "Oblak", rect: "Obdĺžnik", text: "Text", pin: "Špendlík", freehand: "Voľná čiara",
};

export const MARKUP_COLORS = ["#dc2626", "#ea580c", "#16a34a", "#2563eb", "#7c3aed", "#0f172a"] as const;
