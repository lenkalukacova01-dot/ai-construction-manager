export type ProviderInfo = { code: string; label: string; configured: boolean; external: boolean; default_model: string | null; note: string };
export type AiSettings = {
  provider: string; provider_label: string; model: string | null; effective_model: string | null; enabled: boolean; allow_external: boolean;
  monthly_limit: number; user_hourly_limit: number; version: number; month_runs: number; can_manage: boolean; providers: ProviderInfo[];
};
export type AgentInfo = { code: string; name: string; description: string; tools: string[] };
export type Conversation = {
  id: string; agent: string; agent_name: string; project_id: string | null; project_number: string | null; title: string;
  created_at: string; updated_at: string;
};
export type AiMessage = {
  id: string; role: "user" | "assistant"; content: string; sources: { tool: string; label: string }[];
  provider: string | null; model: string | null; created_at: string;
};
export type ConversationDetail = Conversation & { messages: AiMessage[] };
export type AiRun = {
  id: string; user_name: string | null; agent: string; provider: string; model: string | null; tools: string[]; status: string;
  error: string | null; prompt_tokens: number | null; completion_tokens: number | null; duration_ms: number | null; created_at: string;
};

// ------------------------------------------------------------ AI čítanie PDF
export type AiFinding = {
  id: string; position: number; category: string; label: string; value: string; page: number | null; excerpt: string | null;
  confidence: string | null; source_verified: boolean; status: "proposed" | "confirmed" | "rejected";
  decided_by_name: string | null; decided_at: string | null;
};
export type AiCheck = { code: string; label: string; status: "ok" | "warn" | "fail" | "unknown"; detail: string; link_id: string | null };
export type AiPoMatch = {
  id: string; number: string | null; title: string; status: string; supplier_name: string; total_net: string; total_gross: string;
  diff_net: string | null; reference_match: boolean;
};
export type DocAnalysis = {
  id: string; document_id: string; version_id: string; version_no: number; kind: "technical" | "invoice";
  status: "ok" | "no_text" | "error"; method: "rules" | "ai_text" | "ai_vision"; provider: string; model: string | null;
  page_count: number | null; text_chars: number | null; summary: string | null; message: string | null;
  result: { profession?: { code: string; label: string; confidence: number; candidates: { code: string; label: string; score: number }[] } };
  created_at: string; created_by_name: string | null; can_decide: boolean; findings: AiFinding[];
  checks: AiCheck[] | null; purchase_orders: AiPoMatch[] | null;
};
export const ANALYSIS_METHOD_LABEL: Record<DocAnalysis["method"], string> = {
  rules: "pravidlá (bez jazykového modelu)", ai_text: "AI model nad textom PDF", ai_vision: "AI model – OCR skenu",
};

// ------------------------------------------------------------ súlad dokumentácie a cenové podklady
export type ConsistencyOccurrence = { document_id: string; title: string; version_no: number; value: string; page: number | null; status: string };
export type ConsistencyIssue = {
  severity: "fail" | "warn" | "info"; kind: "conflict" | "revision_change" | "coverage"; category: string; label: string; detail: string;
  items: ConsistencyOccurrence[];
};
export type Consistency = { documents: number; analysed: number; issues: ConsistencyIssue[]; note: string };
export type PriceSource = {
  source: "purchase_order" | "invoice" | "budget"; project_number: string | null; reference: string | null; on_date: string | null;
  description: string; unit: string; unit_price: string; similarity: number; match: "code" | "name";
};
export type PriceHint = {
  item_id: string; code: string; name: string; unit: string; unit_cost: string; samples: number; median: string | null; min: string | null;
  max: string | null; latest: string | null; deviation_pct: string | null; flag: "ok" | "high" | "low" | "zero" | "no_data";
  matched_by: "code" | "name" | null; sources: PriceSource[];
};
export type PriceHints = { budget_id: string; items: PriceHint[]; note: string };

// ------------------------------------------------------------ predikcie
export type Level = "low" | "medium" | "high";
export type ScheduleDriver = {
  activity_id: string; name: string; code: string | null; planned_end: string; projected_end: string; slip_days: number;
  progress_pct: string; critical: boolean; reason: string;
};
export type ScheduleForecast = {
  available: boolean; reason: string | null; planned_finish: string | null; baseline_finish: string | null; contract_finish: string | null;
  projected_finish: string | null; delay_days: number | null; delay_vs_baseline_days: number | null; delay_vs_contract_days: number | null;
  spi: string | null; progress_pct: string | null; planned_progress_pct: string | null; risk: Level | null; confidence: Level | null;
  drivers: ScheduleDriver[];
};
export type CostDriver = {
  code: string; name: string | null; planned_cost: string; actual_cost: string; committed: string; progress_pct: string | null;
  forecast_cost: string; overrun: string; method: "progress" | "commitments" | "plan";
};
export type CostForecast = {
  available: boolean; reason: string | null; currency: string | null; planned_cost: string | null; actual_cost: string | null; committed: string | null;
  forecast_cost: string | null; overrun: string | null; overrun_pct: string | null; contract_value: string | null; forecast_margin: string | null;
  forecast_margin_pct: string | null; cpi: string | null; progress_coverage_pct: string | null; risk: Level | null; confidence: Level | null;
  drivers: CostDriver[];
};
export type Forecast = { project_id: string; as_of: string; schedule: ScheduleForecast; cost: CostForecast; method: string[]; note: string };
