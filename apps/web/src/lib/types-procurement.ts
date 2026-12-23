export type SupplierKind = "supplier" | "subcontractor" | "both";
export const SUPPLIER_KIND_LABEL: Record<SupplierKind, string> = {
  supplier: "Dodávateľ", subcontractor: "Subdodávateľ", both: "Dodávateľ aj subdodávateľ",
};
export type PoStatus = "draft" | "submitted" | "approved" | "partially_received" | "received" | "closed" | "cancelled";
export const PO_STATUSES: PoStatus[] = ["draft", "submitted", "approved", "partially_received", "received", "closed", "cancelled"];
export const PO_STATUS_LABEL: Record<PoStatus, string> = {
  draft: "Návrh", submitted: "Čaká na schválenie", approved: "Schválená", partially_received: "Čiastočne dodaná",
  received: "Dodaná", closed: "Uzavretá", cancelled: "Stornovaná",
};
export const PO_STATUS_TONE: Record<PoStatus, "neutral" | "info" | "ok" | "warn" | "crit"> = {
  draft: "neutral", submitted: "info", approved: "ok", partially_received: "warn", received: "ok", closed: "neutral", cancelled: "crit",
};

export type Supplier = {
  id: string; kind: SupplierKind; name: string; ico: string | null; dic: string | null; ic_dph: string | null; address: string | null;
  contact_person: string | null; email: string | null; phone: string | null; iban: string | null; trades: string | null;
  note: string | null; is_active: boolean; version: number; rating: string | null; evaluations: number; orders: number; can_manage: boolean;
};
export type Evaluation = {
  id: string; project_id: string | null; project_number: string | null; price_score: number; quality_score: number;
  deadline_score: number; communication_score: number; average: string; comment: string | null; author_name: string | null;
  created_at: string; own: boolean;
};
export type OrderSummary = {
  id: string; project_id: string; project_number: string | null; project_name: string | null; supplier_id: string; supplier_name: string;
  number: string | null; title: string; status: PoStatus; currency: string; delivery_date: string | null; total_net: string;
  total_vat: string; total_gross: string; submitted_by_name: string | null; approved_by_name: string | null; approved_at: string | null;
  rejection_reason: string | null; created_at: string; version: number; can_approve: boolean;
};
export type SupplierDetail = Supplier & { evaluation_list: Evaluation[]; order_list: OrderSummary[] };
export type ProcurementSettings = { approval_limit: string | null; allow_self_approval: boolean; can_manage: boolean };
export type OrderLine = {
  id: string; position: number; material_id: string | null; material_code: string | null; description: string; unit: string;
  quantity: string; unit_price: string; vat_rate: string; net_amount: string; budget_code: string | null; received_qty: string; version: number;
};
export type Receipt = {
  id: string; line_id: string; description: string; quantity: string; unit: string; received_on: string; delivery_note: string | null;
  warehouse_name: string | null; stock_movement_id: string | null; author_name: string | null; created_at: string;
};
export type LinkedInvoice = { id: string; number: string | null; status: string; issue_date: string; total_net: string; total_gross: string };
export type OrderDetail = OrderSummary & {
  delivery_address: string | null; note: string | null; cancel_reason: string | null; lines: OrderLine[]; receipts: Receipt[];
  invoices: LinkedInvoice[]; invoiced_net: string; invoice_difference: string; received_value: string;
  can_edit: boolean; can_submit: boolean; can_cancel: boolean; can_receive: boolean; can_close: boolean;
};
export type ProjectProcurement = {
  currency: string; ordered_net: string; invoiced_net: string; committed_net: string; waiting_approval: number; orders: OrderSummary[];
};

/** Faktúry k objednávke vrátane návrhov (bez stornovaných), aby kontrola upozornila ešte pred schválením. */
export function orderCheck(o: OrderDetail) {
  const cents = (v: string) => Math.round(Number(v) * 100);
  const invoiced = o.invoices.filter((i) => i.status !== "cancelled").reduce((sum, i) => sum + cents(i.total_net), 0);
  return { invoiced: invoiced / 100, overOrder: (invoiced - cents(o.total_net)) / 100, overReceived: (invoiced - cents(o.received_value)) / 100 };
}
