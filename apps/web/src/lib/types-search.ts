export type IndexInfo = {
  document_id: string; version_id: string; title: string; format: string; status: "ok" | "no_text" | "unsupported" | "error";
  parts: number; chars: number; message: string | null; indexed_at: string;
  ocr_engine: "tesseract" | "ai" | null; ocr_provider: string | null; ocr_pages: number | null; ocr_confidence: number | null;
  drawing: DrawingSummary | null;
};
export type DrawingRoom = { number: string | null; name: string; area_m2: number; text: string };
export type DrawingSummary = {
  source: "dxf" | "dwg"; units: string | null; scales: string[]; drawing_number: string | null; title: string | null;
  attributes: Record<string, string>; rooms: DrawingRoom[]; rooms_area_total_m2: number | null;
  blocks: { name: string; count: number }[]; layers: string[]; text_count: number; dimension_count: number; note: string;
};
export type Hit = {
  n: number; document_id: string; version_id: string; version_no: number; title: string; file_name: string; location: string;
  page: number | null; snippet: string; rank: number;
};
export type SearchResult = { query: string; hits: Hit[]; documents: number; indexed: number; not_indexed: number };
export type AskResult = {
  question: string; answer: string | null; sources: Hit[]; cited: number[]; uncited: boolean; provider: string | null;
  model: string | null; message: string | null;
};
export const INDEX_STATUS: Record<IndexInfo["status"], [string, "ok" | "warn" | "crit" | "neutral"]> = {
  ok: ["Text prečítaný", "ok"], no_text: ["Bez textu", "warn"], unsupported: ["Nepodporovaný formát", "neutral"], error: ["Chyba čítania", "crit"],
};
export type IndexStatus = { documents: number; indexed: number; not_indexed: number };
