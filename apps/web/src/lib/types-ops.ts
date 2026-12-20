export type Operations = {
  month: string;
  invoices: null | {
    company_wide: boolean;
    totals: { currency: string; receivables_open: string; receivables_overdue: string; payables_open: string; payables_overdue: string;
      income_month: string; expense_month: string }[];
    drafts_to_approve: number;
    overdue: { id: string; direction: "issued" | "received"; number: string | null; partner_name: string; due_date: string; remaining: string;
      currency: string; project_number: string | null }[];
  };
  stock: null | { value_by_currency: Record<string, string>; low_stock_count: number;
    low_stock: { material_id: string; code: string; name: string; unit: string; quantity: string; min_quantity: string }[] };
  attendance: null | { to_approve_entries: number; to_approve_hours: string };
  diary: null | { unsigned_entries: number; oldest_unsigned: string | null };
  hr?: null | { leave_to_approve: number; absent_today: number; absent_names: string[];
    documents_expired: number | null; documents_expiring: number | null };
};
