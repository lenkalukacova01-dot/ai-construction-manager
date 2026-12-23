import { formatDate } from "./i18n";
import type { DocCategory } from "./types-economy";
import type { Severity } from "./types-quality";

export type PortalSettings = { message: string | null; contact_name: string | null; contact_phone: string | null; contact_email: string | null; show_activities: boolean; version: number };
export type PortalPhoto = { id: string; caption: string | null; taken_on: string; url: string | null };
export type PortalDocument = { id: string; document_id: string; title: string; category: DocCategory; version_no: number; current_version_no: number };
export type PortalChange = {
  item_id: string; change_id: string; code: string; title: string; total_net: string; currency: string; days_extension: number; added_at: string;
  response: "approved" | "rejected" | null; response_name: string | null; response_note: string | null; responded_at: string | null; can_respond: boolean;
};
export type PortalLink = { id: string; label: string; can_sign: boolean; expires_at: string; active: boolean; access_count: number; last_accessed_at: string | null };
export type Portal = {
  settings: PortalSettings; photos: PortalPhoto[]; documents: PortalDocument[]; changes: PortalChange[]; links: PortalLink[];
  more_photos: PortalPhoto[]; more_documents: { id: string; title: string; category: DocCategory }[]; more_changes: { id: string; code: string; title: string }[];
  activities: number; can_sign_links: boolean;
};

export type PublicActivity = { id: string; name: string; start_date: string; end_date: string; progress_pct: number; is_milestone: boolean; done: boolean };
export type PublicPhase = { id: string | null; name: string; start_date: string; end_date: string; progress_pct: number; activities: PublicActivity[] };
export type PublicChange = {
  id: string; code: string; title: string; total_net: string; currency: string; days_extension: number;
  response: string | null; response_name: string | null; responded_at: string | null; can_respond: boolean;
};
export type PublicPortal = {
  organization: string; name: string; address: string | null; message: string | null; contact_name: string | null; contact_phone: string | null; contact_email: string | null;
  can_sign: boolean; expires_at: string; start_date: string | null; end_date: string | null; progress_pct: number | null; phases: PublicPhase[];
  photos: { id: string; caption: string | null; taken_on: string }[];
  documents: { id: string; title: string; category: DocCategory; version_no: number; uploaded_at: string; size_bytes: number }[];
  changes: PublicChange[];
};

export function daysText(n: number): string {
  if (n === 0) return "bez zmeny termínu";
  const a = Math.abs(n);
  return `${n > 0 ? "predĺženie" : "skrátenie"} o ${a} ${a === 1 ? "deň" : a < 5 ? "dni" : "dní"}`;
}

export type SupplierPortal = {
  suppliers: { id: string; name: string; trades: string | null; links: number; open_issues: number; orders: number }[]; supplier_id: string | null;
  documents: SupplierDocument[]; activities: SupplierActivity[]; more_documents: SupplierDocument[]; more_activities: SupplierActivity[];
  links: { id: string; label: string; show_orders: boolean; expires_at: string; active: boolean; access_count: number; last_accessed_at: string | null }[];
  answers: { id: string; subject_type: "purchase_order" | "quality_issue"; subject_id: string; title: string; response: AnswerKind; response_date: string | null; name: string; note: string | null; created_at: string }[];
  can_show_orders: boolean;
};
export type SupplierDocument = { id: string; title: string; category: DocCategory; version_no: number };
export type SupplierActivity = { id: string; name: string; start_date: string; end_date: string };
export type AnswerKind = "confirmed" | "other_date" | "done";
export type LastAnswer = { response: AnswerKind; response_date: string | null; name: string; note: string | null; created_at: string };
export type PublicIssue = {
  id: string; title: string; description: string | null; location: string | null; severity: Severity; corrective_action: string | null; due_date: string | null;
  status: "open" | "resolved"; reopen_reason: string | null; answer: LastAnswer | null; photos: string[];
};
export type PublicOrder = {
  id: string; number: string; title: string; status: string; delivery_date: string | null; delivery_address: string | null; total_net: string; currency: string;
  can_respond: boolean; answer: LastAnswer | null; lines: { description: string; unit: string; quantity: string; net_amount: string }[];
};
export type PublicSupplierPortal = {
  organization: string; name: string; address: string | null; supplier: string; contact_name: string | null; contact_phone: string | null; contact_email: string | null;
  show_orders: boolean; expires_at: string; issues: PublicIssue[]; activities: PublicActivity[]; documents: PublicPortal["documents"]; orders: PublicOrder[];
};

export function answerText(a: { response: AnswerKind; response_date: string | null }, order: boolean): string {
  if (a.response === "done") return "hlási odstránenie";
  return a.response === "confirmed" ? `potvrdený termín ${formatDate(a.response_date)}` : `${order ? "navrhnutý termín" : "odstráni do"} ${formatDate(a.response_date)}`;
}
