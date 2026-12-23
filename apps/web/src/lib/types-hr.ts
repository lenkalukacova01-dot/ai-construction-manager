export type EmploymentStatus = "active" | "notice" | "suspended" | "ended";
export const EMPLOYMENT_STATUS_LABEL: Record<EmploymentStatus, string> = {
  active: "Aktívny", notice: "Vo výpovednej lehote", suspended: "Prerušený (napr. materská)", ended: "Skončený",
};
export type DocType = "employment_contract" | "amendment" | "agreement" | "confirmation" | "bozp_training" | "professional_license"
  | "medical_exam" | "ppe" | "equipment_handover" | "qualification" | "other";
export const DOC_TYPE_LABEL: Record<DocType, string> = {
  employment_contract: "Pracovná zmluva", amendment: "Dodatok", agreement: "Dohoda", confirmation: "Potvrdenie",
  bozp_training: "Školenie BOZP", professional_license: "Odborný preukaz", medical_exam: "Lekárska prehliadka",
  ppe: "Osobné ochranné pracovné prostriedky", equipment_handover: "Prevzatie pracovných pomôcok",
  qualification: "Kvalifikácia / certifikát", other: "Iný doklad",
};
export type LeaveType = "vacation" | "doctor" | "unpaid" | "paid_leave" | "sick" | "obstacle" | "other";
export const LEAVE_TYPES: LeaveType[] = ["vacation", "doctor", "unpaid", "paid_leave", "sick", "obstacle", "other"];
export const LEAVE_TYPE_LABEL: Record<LeaveType, string> = {
  vacation: "Dovolenka", doctor: "Lekárske vyšetrenie", unpaid: "Neplatené voľno", paid_leave: "Pracovné (platené) voľno",
  sick: "PN", obstacle: "Prekážka v práci", other: "Iná neprítomnosť",
};
export type LeaveStatus = "pending" | "approved" | "rejected" | "cancelled";
export const LEAVE_STATUS_LABEL: Record<LeaveStatus, string> = {
  pending: "Čaká na schválenie", approved: "Schválená", rejected: "Zamietnutá", cancelled: "Zrušená",
};
export const LEAVE_STATUS_TONE: Record<LeaveStatus, "neutral" | "info" | "ok" | "crit"> = {
  pending: "info", approved: "ok", rejected: "crit", cancelled: "neutral",
};

export type Card = {
  id: string; employee_id: string; department: string | null; supervisor_id: string | null; supervisor_name: string | null;
  hire_date: string | null; termination_date: string | null; employment_status: EmploymentStatus; contract_type: string | null;
  work_fraction: string; weekly_hours: string | null; work_schedule: string | null; qualification: string | null;
  phone: string | null; email: string | null; emergency_contact: string | null; note: string | null; version: number;
};
export type CardView = { card: Card | null; can_manage: boolean };
export type EmployeeDocument = {
  id: string; employee_id: string; employee_name: string | null; doc_type: DocType; title: string; doc_number: string | null;
  issuer: string | null; issued_on: string | null; valid_until: string | null; note: string | null; archived: boolean;
  expiry: "valid" | "expiring" | "expired" | null; days_left: number | null; version: number; files?: DocFile[];
};
export type DocFile = { id: string; file_name: string; mime_type: string; size_bytes: number; uploaded_at: string | null; version: number };
export type DocumentsView = { items: EmployeeDocument[]; can_manage: boolean; warning_days: number };
export type Balance = {
  employee_id: string; year: number; entitlement_days: string | null; carried_over_days: string; used_days: string;
  pending_days: string; remaining_days: string | null; can_manage: boolean;
};
export type LeaveRequest = {
  id: string; employee_id: string; employee_name: string; leave_type: LeaveType; date_from: string; date_to: string;
  half_day: boolean; days: string; note: string | null; status: LeaveStatus; decided_by_name: string | null;
  decided_at: string | null; rejection_reason: string | null; created_at: string; version: number; own: boolean;
  can_edit: boolean; can_cancel: boolean; can_decide: boolean; team_overlap: number; overlap_names: string[];
  recorded_hours: string; balance_after: string | null; question: string | null; answer: string | null;
};
export type Holiday = { id: string; day: string; name: string };
export type HrSettings = { expiry_warning_days: number; can_manage: boolean };
export type AbsenceRow = {
  employee_id: string; personal_number: string | null; last_name: string; first_name: string;
  vacation: string; doctor: string; unpaid: string; paid_leave: string; sick: string; obstacle: string; other: string; total: string;
};
