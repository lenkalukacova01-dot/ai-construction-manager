import type { DocCategory } from "./types-economy";

export type Handover = {
  has_passport: boolean; assets: number; public_files: number; public_size: number; internal_files: number; internal_size: number;
  documents: { category: DocCategory; files: number; size_bytes: number }[];
  inspections: number; changes: number; draft_inspections: number; open_issues: number;
  gaps: { id: string; name: string; missing: ("manual" | "warranty" | "revision")[] }[];
  max_bytes: number;
};
export const GAP_LABEL = { manual: "návod", warranty: "záručný list", revision: "revízia" } as const;
