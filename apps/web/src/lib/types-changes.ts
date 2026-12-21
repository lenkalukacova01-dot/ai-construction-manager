export type CoStatus = "draft" | "submitted" | "approved" | "cancelled";
export type CoReason = "client_request" | "design_change" | "unforeseen_conditions" | "contractor_error" | "legislation" | "other";

export const CO_STATUS_LABEL: Record<CoStatus, string> = { draft: "Návrh", submitted: "Na schválení", approved: "Schválený", cancelled: "Stornovaný" };
export const CO_STATUS_TONE: Record<CoStatus, "neutral" | "warn" | "ok" | "crit"> = { draft: "neutral", submitted: "warn", approved: "ok", cancelled: "crit" };
export const CO_REASON_LABEL: Record<CoReason, string> = {
  client_request: "Požiadavka investora", design_change: "Zmena projektu", unforeseen_conditions: "Nepredvídané podmienky",
  contractor_error: "Chyba zhotoviteľa", legislation: "Zmena predpisov", other: "Iné",
};
export const STEP_STATUS_LABEL: Record<string, string> = { waiting: "Čaká", pending: "Na rade", approved: "Schválené", rejected: "Zamietnuté", cancelled: "Zrušené" };

export type CoLine = { id: string; position: number; description: string; unit: string; quantity: string; unit_price: string; net_amount: string; unit_cost: string | null; cost_amount: string | null; budget_code: string | null; version: number };
export type CoStep = { id: string; round: number; position: number; label: string; role_code: string | null; status: string; decided_by_name: string | null; decided_at: string | null; comment: string | null };
export type ChangeSummary = {
  id: string; project_id: string; number: number; code: string; title: string; reason: CoReason; status: CoStatus; currency: string;
  total_net: string; days_extension: number; client_reference: string | null; submitted_at: string | null; approved_at: string | null;
  current_step: string | null; version: number;
};
export type ChangeDetail = ChangeSummary & {
  description: string | null; rejection_reason: string | null; cancel_reason: string | null; workflow_name: string | null;
  submitted_by_name: string | null; created_by_name: string | null; created_at: string; lines: CoLine[]; steps: CoStep[];
  can_write: boolean; can_decide: boolean;
};
export type ProjectChanges = {
  summary: {
    contract_value: string | null; approved_net: string; pending_net: string; approved_count: number; pending_count: number; draft_count: number;
    approved_days: number; current_value: string | null; original_end: string | null; revised_end: string | null; currency: string;
    approved_cost: string | null; approved_lines_without_cost: number;
  };
  items: ChangeSummary[];
  can_write: boolean;
};
export type PendingApproval = {
  step_id: string; entity_type: string; entity_id: string; project_id: string; project_number: string; project_name: string; number: number;
  code: string; title: string; total_net: string; currency: string; days_extension: number; step_label: string; step_position: number;
  steps_total: number; submitted_at: string | null; submitted_by_name: string | null; version: number;
};
export type Workflow = { id: string; entity_type: string; name: string; min_amount: string; is_active: boolean; version: number; steps: { position: number; role_code: string; label: string }[] };
export type Workflows = { workflows: Workflow[]; roles: { code: string; name: string }[]; can_manage: boolean };
