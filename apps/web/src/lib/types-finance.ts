import type { CostType } from "./types-economy";

export type Direction = "received" | "issued";
export type InvoiceStatus = "draft" | "approved" | "cancelled";
export type VatMode = "standard" | "reverse_charge" | "exempt";
export type PaymentState = "none" | "unpaid" | "partial" | "paid";

export type Invoice = {
  id: string; project_id: string; project_number: string | null; project_name: string | null;
  direction: Direction; number: string | null; partner_name: string; partner_ico: string | null; partner_dic: string | null;
  partner_ic_dph: string | null; partner_address: string | null; issue_date: string; tax_point_date: string; due_date: string; currency: string; vat_mode: VatMode;
  variable_symbol: string | null; note: string | null; status: InvoiceStatus; approved_at: string | null; cancel_reason: string | null;
  total_net: string; total_vat: string; total_gross: string; paid_amount: string; remaining: string; payment_state: PaymentState;
  overdue: boolean; version: number; can_edit: boolean; can_approve: boolean;
  purchase_order_id?: string | null; purchase_order_number?: string | null;
};
export type InvoiceLine = {
  id: string; position: number; description: string; quantity: string; unit: string; unit_price: string; vat_rate: string;
  budget_code: string | null; cost_type: CostType; net_amount: string;
};
export type InvoicePayment = { id: string; paid_on: string; amount: string; method: string; note: string | null; created_at: string };
export type InvoiceDetail = Invoice & {
  lines: InvoiceLine[]; payments: InvoicePayment[]; vat_summary: { vat_rate: string; net: string; vat: string }[];
  marks: { signature: string | null; stamp: string | null; created_at: string; created_by_name: string | null } | null;
  can_mark: boolean; stamp_available: boolean;
};
export type CashFlowRow = {
  month: string; currency: string; income_actual: string; expense_actual: string; income_expected: string; expense_expected: string;
};
export type CashFlow = { rows: CashFlowRow[]; receivables_overdue: Record<string, string>; payables_overdue: Record<string, string> };

export const DIRECTION_LABEL: Record<Direction, string> = { received: "Prijatá", issued: "Vydaná" };
export const STATUS_LABEL: Record<InvoiceStatus, string> = { draft: "Návrh", approved: "Schválená", cancelled: "Stornovaná" };
export const VAT_MODE_LABEL: Record<VatMode, string> = {
  standard: "Štandardná DPH", reverse_charge: "Prenesenie daňovej povinnosti", exempt: "Oslobodené od DPH",
};
export const PAYMENT_STATE_LABEL: Record<PaymentState, string> = { none: "—", unpaid: "Neuhradená", partial: "Čiastočne", paid: "Uhradená" };
export const METHOD_LABEL: Record<string, string> = { bank: "Prevod", cash: "Hotovosť", card: "Karta", offset: "Zápočet" };
export const VAT_RATES = ["23", "19", "5", "0"] as const;
