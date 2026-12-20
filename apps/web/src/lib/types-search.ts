export type IndexInfo = {
  document_id: string; version_id: string; title: string; format: string; status: "ok" | "no_text" | "unsupported" | "error";
  parts: number; chars: number; message: string | null; indexed_at: string;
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
