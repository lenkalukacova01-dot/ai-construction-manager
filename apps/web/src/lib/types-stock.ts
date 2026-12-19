import type { CostType } from "./types-economy";

export type Warehouse = {
  id: string; code: string; name: string; address: string | null; project_id: string | null; project_number: string | null;
  currency: string; is_active: boolean; stock_value: string; version: number;
};
export type Material = {
  id: string; code: string; name: string; unit: string; cost_type: CostType; min_quantity: string; is_active: boolean;
  total_quantity: string; total_value: string; below_minimum: boolean; version: number;
};
export type StockRow = {
  warehouse_id: string; warehouse_code: string; material_id: string; material_code: string; material_name: string; unit: string;
  quantity: string; value: string; average_cost: string | null;
};
export type MovementKind = "receipt" | "issue" | "adjustment";
export type Movement = {
  id: string; seq: number; warehouse_id: string; warehouse_code: string | null; material_id: string; material_code: string | null;
  material_name: string | null; unit: string | null; kind: MovementKind; movement_date: string; quantity: string; amount: string;
  unit_cost: string; currency: string; project_id: string | null; project_number: string | null; budget_code: string | null;
  supplier_name: string | null; document_number: string | null; note: string | null; reverses_id: string | null;
  reversed_by_id: string | null; created_at: string;
};
export const KIND_LABEL: Record<MovementKind, string> = { receipt: "Príjem", issue: "Výdaj", adjustment: "Inventúra" };
