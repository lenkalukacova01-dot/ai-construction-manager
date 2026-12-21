export const COST_TYPES = ["material", "labor", "subcontract", "equipment", "other"] as const;
export type CostType = (typeof COST_TYPES)[number];
export const COST_TYPE_LABEL: Record<CostType, string> = {
  material: "Materiál", labor: "Práca", subcontract: "Subdodávky", equipment: "Stroje a mechanizmy", other: "Iné",
};

export type Budget = {
  id: string; project_id: string; version_no: number; name: string; status: "draft" | "approved" | "superseded";
  notes: string | null; approved_at: string | null; approved_by: string | null; item_count: number;
  total_cost: string; total_price: string; version: number; created_at: string; updated_at: string;
};
export type BudgetItem = {
  id: string; budget_id: string; position: number; code: string; section: string | null; name: string; unit: string;
  quantity: string; unit_cost: string; unit_price: string; cost_type: CostType; total_cost: string; total_price: string;
  note: string | null; version: number;
};
export type BudgetDetail = Budget & { items: BudgetItem[] };
export const BUDGET_STATUS_LABEL: Record<Budget["status"], string> = { draft: "Návrh", approved: "Platný", superseded: "Nahradený" };

export type Cost = {
  id: string; project_id: string; entry_date: string; budget_code: string | null; cost_type: CostType; amount: string;
  currency: string; supplier_name: string | null; document_number: string | null; description: string; source: string;
  archived: boolean; version: number; created_at: string; created_by: string | null;
};

export type Indicators = {
  project_id: string; currency: string; contract_value: string | null; approved_budget_id: string | null;
  approved_budget_version: number | null; budget_price_total: string | null; contract_vs_budget_price: string | null;
  planned_cost: string | null; planned_margin: string | null; planned_margin_pct: string | null; actual_cost: string;
  cost_variance: string | null; budget_consumption_pct: string | null; unbudgeted_cost: string; forecast_cost: string;
  forecast_margin: string | null; forecast_margin_pct: string | null;
  by_cost_type: Record<CostType, { planned_cost: string; actual_cost: string }>;
  items: {
    code: string; name: string | null; in_budget: boolean; planned_cost: string; actual_cost: string; variance: string; consumption_pct: string | null;
    change_cost?: string; change_price?: string; revised_planned_cost?: string | null; revised_variance?: string | null;
  }[];
  changes?: { approved_count: number; approved_price: string; approved_cost: string; lines_without_cost: number; pending_price: string; extension_days: number } | null;
  revised_contract_value?: string | null; revised_planned_cost?: string | null; revised_planned_margin?: string | null;
  revised_planned_margin_pct?: string | null; revised_consumption_pct?: string | null;
};

export const DOC_CATEGORIES = ["contract", "drawing", "permit", "technical_report", "protocol", "photo", "invoice", "correspondence", "other"] as const;
export type DocCategory = (typeof DOC_CATEGORIES)[number];
export const DOC_CATEGORY_LABEL: Record<DocCategory, string> = {
  contract: "Zmluvy", drawing: "Výkresy a projekt", permit: "Povolenia", technical_report: "Technické správy",
  protocol: "Protokoly", photo: "Fotografie", invoice: "Faktúry", correspondence: "Korešpondencia", other: "Ostatné",
};
export type DocumentVersion = {
  id: string; version_no: number; file_name: string; mime_type: string; size_bytes: number; status: "pending" | "ready" | "failed";
  change_note: string | null; uploaded_at: string | null; created_at: string; created_by: string | null; created_by_name: string | null;
};
export type ProjectDocument = {
  id: string; project_id: string; title: string; category: DocCategory; description: string | null;
  current_version_no: number | null; current_file_name: string | null; current_size_bytes: number | null;
  archived: boolean; version: number; created_at: string; updated_at: string;
};
export type DocumentDetail = ProjectDocument & { versions: DocumentVersion[] };

export type OverviewProject = {
  project_id: string; project_number: string; name: string; status: string; currency: string;
  contract_value: string | null; has_budget: boolean; planned_cost: string | null; actual_cost: string;
  forecast_cost: string; unbudgeted_cost: string; budget_consumption_pct: string | null;
  forecast_margin: string | null; forecast_margin_pct: string | null;
};
export type OverviewTotals = {
  currency: string; project_count: number; contract_value: string | null; planned_cost: string | null;
  actual_cost: string; forecast_cost: string; unbudgeted_cost: string; over_budget_count: number;
  negative_forecast_count: number; forecast_margin: string | null; forecast_margin_pct: string | null;
};
export type CompanyOverview = {
  margin_visible: boolean; totals: OverviewTotals[]; projects: OverviewProject[];
  monthly_costs: { month: string; currency: string; amount: string }[]; month_from: string; month_to: string;
};
