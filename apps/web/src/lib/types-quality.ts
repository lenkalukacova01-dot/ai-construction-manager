type Tone = "neutral" | "info" | "ok" | "warn" | "crit";

export type InspectionKind = "inspection_day" | "material_entry" | "structure" | "covered_work" | "safety" | "handover" | "other";
export const INSPECTION_KIND_LABEL: Record<InspectionKind, string> = {
  inspection_day: "Kontrolný deň", material_entry: "Vstupná kontrola materiálu", structure: "Kontrola konštrukcie",
  covered_work: "Zakrývané práce", safety: "Kontrola BOZP", handover: "Odovzdanie / prevzatie", other: "Iná kontrola",
};
export const INSPECTION_KINDS = Object.keys(INSPECTION_KIND_LABEL) as InspectionKind[];

export type ItemResult = "ok" | "nok" | "na";
export const ITEM_RESULT_LABEL: Record<ItemResult, string> = { ok: "Vyhovuje", nok: "Nevyhovuje", na: "Netýka sa" };
export const ITEM_RESULT_TONE: Record<ItemResult, Tone> = { ok: "ok", nok: "crit", na: "neutral" };

export type IssueStatus = "open" | "resolved" | "verified" | "cancelled";
export const ISSUE_STATUS_LABEL: Record<IssueStatus, string> = {
  open: "Otvorený", resolved: "Čaká na overenie", verified: "Overený", cancelled: "Zrušený",
};
export const ISSUE_STATUS_TONE: Record<IssueStatus, Tone> = { open: "warn", resolved: "info", verified: "ok", cancelled: "neutral" };

export type Severity = "low" | "medium" | "high" | "critical";
export const SEVERITY_LABEL: Record<Severity, string> = { low: "Nízka", medium: "Stredná", high: "Vysoká", critical: "Kritická" };
export const SEVERITY_TONE: Record<Severity, Tone> = { low: "neutral", medium: "info", high: "warn", critical: "crit" };
export const SEVERITIES = Object.keys(SEVERITY_LABEL) as Severity[];

export type IncidentKind = "hazard" | "near_miss" | "injury" | "ppe_violation" | "other";
export const INCIDENT_KIND_LABEL: Record<IncidentKind, string> = {
  hazard: "Nebezpečenstvo", near_miss: "Skoronehoda", injury: "Úraz", ppe_violation: "Porušenie OOPP", other: "Iná udalosť",
};
export const INCIDENT_KINDS = Object.keys(INCIDENT_KIND_LABEL) as IncidentKind[];

export type Template = { id: string; name: string; kind: InspectionKind; items: string[]; archived: boolean; version: number };

export type Item = { id: string; position: number; text: string; result: ItemResult | null; note: string | null; version: number; issue_id: string | null };
export type InspectionSummary = {
  id: string; project_id: string; project_number: string | null; kind: InspectionKind; title: string; inspection_date: string;
  location: string | null; status: "draft" | "completed"; result: "ok" | "with_issues" | null; items_total: number; items_nok: number;
  created_by_name: string | null; completed_by_name: string | null; completed_at: string | null; version: number;
};
export type InspectionDetail = InspectionSummary & {
  participants: string | null; note: string | null; template_id: string | null; items: Item[]; can_edit: boolean;
};

export type Attachment = { id: string; file_name: string; mime_type: string; size_bytes: number; uploaded_at: string | null; author_name: string | null };

export type Issue = {
  id: string; project_id: string; project_number: string | null; project_name: string | null; inspection_id: string | null;
  inspection_title: string | null; category: "quality" | "safety"; title: string; description: string | null; location: string | null;
  severity: Severity; corrective_action: string | null; responsible_user_id: string | null; responsible_name: string | null;
  responsible_supplier_id: string | null; responsible_supplier_name: string | null; due_date: string | null; overdue: boolean;
  status: IssueStatus; resolution_note: string | null; resolved_at: string | null; resolved_by_name: string | null;
  verified_at: string | null; verified_by_name: string | null; reopen_reason: string | null; reopen_count: number;
  cancel_reason: string | null; created_by_name: string | null; created_at: string; version: number;
};
export type IssueDetail = Issue & {
  attachments: Attachment[]; can_edit: boolean; can_resolve: boolean; can_verify: boolean; can_cancel: boolean; can_attach: boolean;
};

export type Training = {
  id: string; project_id: string; training_date: string; topic: string; trainer: string; valid_until: string | null; note: string | null;
  attendees: { employee_id: string; name: string }[]; created_by_name: string | null;
};
export type Incident = {
  id: string; project_id: string; project_number: string | null; kind: IncidentKind; occurred_at: string; location: string | null;
  description: string; severity: Severity; immediate_action: string | null; status: "open" | "closed"; closing_measure: string | null;
  closed_at: string | null; closed_by_name: string | null; reported_by_name: string | null; created_at: string; version: number;
};
export type IncidentDetail = Incident & {
  injured_employee_id: string | null; injured_name: string | null; injury_description: string | null; injury_visible: boolean;
  attachments: Attachment[]; can_edit: boolean; can_close: boolean; can_attach: boolean;
};

export type ProjectQuality = {
  inspections: InspectionSummary[]; issues: Issue[]; open_issues: number; overdue_issues: number; critical_issues: number;
  can_write: boolean; can_verify: boolean;
};
export type ProjectSafety = { trainings: Training[]; incidents: Incident[]; open_incidents: number; can_manage: boolean; can_report: boolean };
export type QualityOverview = {
  my_issues: Issue[]; open_issues: number; overdue_issues: number; critical_issues: number; waiting_verification: number;
  open_incidents: number; issues: Issue[]; incidents: Incident[];
};
export type UploadTicket = { file_id: string; upload_url: string; method: string; headers: Record<string, string>; expires_in: number };

/** Oprávnenia, pri ktorých má používateľ v menu položku Kvalita a BOZP. */
export const QUALITY_NAV_PERMISSIONS = [
  "quality.read.assigned", "quality.read.all", "safety.read.assigned", "safety.read.all", "safety.report.assigned",
];
