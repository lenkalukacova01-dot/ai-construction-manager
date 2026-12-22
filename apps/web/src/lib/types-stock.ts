import type { CostType } from "./types-economy";

export type Warehouse = {
  id: string; code: string; name: string; address: string | null; project_id: string | null; project_number: string | null;
  currency: string; is_active: boolean; stock_value: string; item_count: number; kind: string; gps_lat: number | null; gps_lng: number | null;
  keeper_employee_id: string | null; keeper_name: string | null; version: number;
};
export type Material = {
  id: string; code: string; name: string; unit: string; cost_type: CostType; min_quantity: string; is_active: boolean;
  total_quantity: string; total_value: string; below_minimum: boolean; item_type: ItemType; category: string | null; manufacturer: string | null;
  catalog_number: string | null; serial_number: string | null; purchase_price: string | null; supplier_id: string | null; supplier_name: string | null;
  project_id: string | null; default_location_id: string | null; technical_params: string | null; note: string | null; requires_approval: boolean;
  qr_token: string | null; photo_id: string | null; version: number;
};
export type StockRow = {
  warehouse_id: string; warehouse_code: string; material_id: string; material_code: string; material_name: string; unit: string;
  quantity: string; value: string; average_cost: string | null;
};
export type MovementKind = "receipt" | "issue" | "adjustment" | "transfer" | "return" | "writeoff" | "complaint";
export type Movement = {
  id: string; seq: number; warehouse_id: string; warehouse_code: string | null; material_id: string; material_code: string | null;
  material_name: string | null; unit: string | null; kind: MovementKind; movement_date: string; quantity: string; amount: string;
  unit_cost: string; currency: string; project_id: string | null; project_number: string | null; budget_code: string | null;
  supplier_name: string | null; document_number: string | null; note: string | null; reverses_id: string | null;
  reversed_by_id: string | null; created_at: string; doc_no: string | null; location_code: string | null; quantity_before: string | null; quantity_after: string | null;
  reason: string | null; person_name: string | null; author_name: string | null; vehicle_id: string | null; vehicle_code: string | null; trip_id: string | null; transfer_id: string | null;
  request_id: string | null; inventory_id: string | null; occurred_at: string | null; confirmed_at: string | null; confirmed_by_name: string | null; can_confirm: boolean; file_ids: string[];
};
export const KIND_LABEL: Record<MovementKind, string> = { receipt: "Príjem", issue: "Výdaj", adjustment: "Inventúra", transfer: "Presun", return: "Vrátenie", writeoff: "Odpis", complaint: "Reklamácia" };

export type ItemType = "consumable" | "tool" | "small_asset" | "packaging";
export const ITEM_TYPE: Record<ItemType, string> = { consumable: "Spotrebný materiál", tool: "Náradie", small_asset: "Drobný inventár", packaging: "Vratný obal" };
export const WAREHOUSE_KIND: Record<string, string> = { main: "Hlavný sklad", site: "Sklad na stavbe", container: "Kontajner", yard: "Vonkajšia plocha", external: "Externý sklad", custody: "Výpožičky" };

export type Zone = { id: string; warehouse_id: string; code: string; name: string; is_active: boolean; version: number };
export type StockLocation = {
  id: string; warehouse_id: string; warehouse_code: string; warehouse_name: string; zone_id: string | null; zone_code: string | null; zone_name: string | null; rack: string | null; code: string;
  note: string | null; is_active: boolean; version: number; qr_token: string; item_count: number;
};
export type Place = { material_id: string; warehouse_id: string; warehouse_code: string; warehouse_name: string; warehouse_kind: string; location_id: string | null; location_code: string | null; quantity: string; currency: string };
export type Holder = { employee_id: string; name: string | null; quantity: string; since: string };
export type StockFile = { id: string; kind: string; title: string | null; file_name: string; mime_type: string; size_bytes: number; created_at: string };

export type InventoryStatus = "planned" | "counting" | "review" | "approved" | "cancelled";
export const INVENTORY_STATUS: Record<InventoryStatus, string> = { planned: "Naplánovaná", counting: "Prebieha počítanie", review: "Čaká na schválenie", approved: "Schválená", cancelled: "Zrušená" };
export const INVENTORY_SCOPE: Record<string, string> = { full: "Celý sklad", category: "Kategória", items: "Vybrané položky", zone: "Zóna", location: "Pozícia" };
export const LINE_STATE: Record<string, string> = { match: "sedí", shortage: "manko", surplus: "prebytok", not_found: "nenájdené", unchecked: "neskontrolované", counted: "spočítané" };
export type Inventory = {
  id: string; name: string; kind: "regular" | "extraordinary"; scope: string; scope_category: string | null; scope_materials: string[] | null; scope_zone_id: string | null; scope_location_id: string | null;
  warehouse_id: string; warehouse_code: string; warehouse_name: string; currency: string; starts_on: string; deadline: string; blind: boolean; repeat_months: number | null; note: string | null; status: InventoryStatus;
  started_at: string | null; submitted_at: string | null; submitted_by_name: string | null; decided_at: string | null; decided_by_name: string | null; decision_note: string | null; version: number; can_count: boolean;
  workers: { id: string; name: string | null }[]; overdue: boolean;
};
export type InventoryLine = {
  id: string; material_id: string; code: string; name: string; unit: string; category: string | null; location_id: string | null; location_code: string | null; expected: string | null; counted: string | null;
  counted_at: string | null; counted_by_name: string | null; recount: boolean; diff: string | null; diff_value: string | null; state: string; count_entries: number;
};
export type InventoryDetail = Inventory & {
  lines: InventoryLine[];
  summary: { total: number; match: number; shortage: number; surplus: number; not_found: number; unchecked: number; counted: number; shortage_value: string | number; surplus_value: string | number };
};
export type StockRequest = {
  id: string; kind: OperationKind; status: string; quantity: string; material_code: string; material_name: string; unit: string; material_id: string; warehouse_code: string; project: string | null; reason: string | null;
  note: string | null; approval_reason: string | null; doc_no: string | null; source: string; created_at: string; author_name: string | null; mine: boolean; decided_at: string | null; decided_by_name: string | null;
  decision_note: string | null; estimated_value: string; stock_quantity: string | null; file_ids: string[];
};
export type StockAlert = { kind: string; severity: "critical" | "warning" | "info"; title: string; detail: string; link: string; value: string | null };
export const ALERT_KIND: Record<string, string> = {
  out_of_stock: "Vypredané", below_minimum: "Pod minimom", unusual: "Neobvyklý výdaj", inventory_difference: "Inventúrny rozdiel", unused: "Dlho nepoužité", no_location: "Bez pozície",
  inventory_missed: "Zmeškaná inventúra", unconfirmed: "Nepotvrdené prevzatie", pending_approval: "Čaká na schválenie",
};
export type Suggestion = {
  material_id: string; code: string; name: string; unit: string; supplier_id: string | null; supplier_name: string | null; quantity: string; min_quantity: string; daily_avg: string; days_left: number | null;
  on_order: string; planned_need: string; suggested: string; unit_price: string | null;
};
export type StockSettings = {
  approval_value: string | null; approve_writeoff: boolean; approve_complaint: boolean; separate_approver: boolean; inventory_diff_value: string; unusual_factor: string; unused_days: number;
  confirm_days: number | null; horizon_days: number; version: number;
};

export type OperationKind = "receive" | "issue" | "transfer" | "return" | "writeoff" | "complaint" | "lend" | "lend_return";
export const OPERATION: Record<OperationKind, string> = {
  receive: "Príjem na sklad", issue: "Výdaj na stavbu", transfer: "Presun", return: "Vrátenie zo stavby", writeoff: "Odpis", complaint: "Reklamácia", lend: "Vypožičanie osobe", lend_return: "Vrátenie výpožičky",
};
export type CatalogMaterial = {
  id: string; token: string; code: string; name: string; unit: string; item_type: ItemType; category: string | null; catalog_number: string | null; min_quantity: string; default_location_id: string | null;
  purchase_price: string | null; photo_id: string | null; last_movement: string | null;
};
export type Catalog = {
  generated_at: string; permissions: string[]; materials: CatalogMaterial[]; warehouses: { id: string; code: string; name: string; kind: string }[];
  locations: { id: string; warehouse_id: string; code: string; rack: string | null; token: string }[];
  places: { material_id: string; warehouse_id: string; location_id: string | null; quantity: string }[];
  projects: { id: string; project_number: string; name: string }[]; people: { id: string; name: string }[]; vehicles: { id: string; code: string; name: string }[];
  inventories: { id: string; name: string; warehouse_id: string; scope: string; scope_location_id: string | null; blind: boolean; deadline: string }[];
};
/** Telo operácie pre API; `id` vytvára klient a chráni pred dvojitým zápisom. */
export type Operation = {
  id: string; kind: OperationKind; warehouse_id: string; material_id: string; quantity: string; location_id?: string; to_warehouse_id?: string; to_location_id?: string; project_id?: string; budget_code?: string;
  unit_price?: string; date?: string; occurred_at?: string; person_employee_id?: string; vehicle_id?: string; supplier_name?: string; document_number?: string; reason?: string; note?: string; source?: "web" | "scan" | "offline";
};
export type OperationResult = { ok: boolean; message: string; tone?: "ok" | "warn" };
