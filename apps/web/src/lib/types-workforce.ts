export const WORK_TYPES = ["regular", "overtime", "night", "weekend", "holiday", "travel"] as const;
export type WorkType = (typeof WORK_TYPES)[number];
export const WORK_TYPE_LABEL: Record<WorkType, string> = {
  regular: "Bežná práca", overtime: "Nadčas", night: "Nočná", weekend: "Víkend", holiday: "Sviatok", travel: "Cesta",
};
export type EntryStatus = "draft" | "submitted" | "approved" | "rejected";
export const ENTRY_STATUS_LABEL: Record<EntryStatus, string> = {
  draft: "Návrh", submitted: "Na schválenie", approved: "Schválené", rejected: "Zamietnuté",
};
export const ENTRY_STATUS_TONE: Record<EntryStatus, "neutral" | "info" | "ok" | "crit"> = {
  draft: "neutral", submitted: "info", approved: "ok", rejected: "crit",
};
export const EMPLOYMENT_LABEL = { employee: "Zamestnanec", contractor: "Živnostník", agency: "Agentúrny" } as const;
export type EmploymentType = keyof typeof EMPLOYMENT_LABEL;

export type Employee = {
  id: string; organization_id: string; user_id: string | null; first_name: string; last_name: string;
  personal_number: string | null; position: string | null; employment_type: EmploymentType; is_active: boolean;
  version: number; hourly_cost: string | null;
};
export type TimeEntry = {
  id: string; project_id: string; project_number: string | null; project_name: string | null; employee_id: string;
  employee_name: string | null; work_date: string; hours: string; work_type: WorkType; budget_code: string | null;
  note: string | null; status: EntryStatus; submitted_at: string | null; approved_at: string | null;
  rejection_reason: string | null; version: number; can_edit: boolean; can_decide: boolean;
};
export type SummaryRow = {
  employee_id: string; first_name: string; last_name: string; personal_number: string | null;
  regular: string; overtime: string; night: string; weekend: string; holiday: string; travel: string;
  total_hours: string; pending_hours: string; cost_amount: string | null;
};
export type MonthlySummary = { month: string; closed: boolean; rows: SummaryRow[] };
export type ClosedPeriod = { month: string; closed_at: string };
