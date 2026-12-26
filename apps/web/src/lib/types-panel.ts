import type { LogoAnimation } from "./types";

export type EventKind = "in" | "out" | "break_start" | "break_end" | "transfer";
export type WorkState = "out" | "in" | "break";
export type PanelEmployee = {
  id: string; first_name: string; last_name: string; assigned: boolean; state: WorkState; since: string | null; project_id: string | null; has_pin: boolean;
};
export type PanelProject = { id: string; name: string; number: string; address?: string | null; manager?: string | null };
export type PanelState = {
  device_id: string; device_name: string; public_key: string; server_time: string; timezone: string; organization: string;
  project: PanelProject; projects: PanelProject[]; photo: boolean; photo_on_transfer: boolean; photo_retention_days: number;
  photo_purpose: string | null; privacy_notice: string | null; employees: PanelEmployee[];
};
export type PanelLogo = { version: string | null; animation?: LogoAnimation; image?: string | null };
export type PanelLeave = {
  id: string; leave_type: string; date_from: string; date_to: string; half_day: boolean; days: number; status: "pending" | "approved" | "rejected" | "cancelled";
  rejection_reason: string | null; question: string | null; answer: string | null; decided_by: string | null;
};
export type PanelTransfer = { id: string; to_project: string; starts_on: string; ends_on: string | null; status: PanelLeave["status"]; rejection_reason: string | null };
export type PanelShift = {
  id: string; work_date: string; started_at: string | null; ended_at: string | null; status: "open" | "closed" | "attention"; issue: string | null;
  minutes: number; break_minutes: number; projects: string | null;
};
export type PanelMy = {
  status: "ok"; month: string; state: WorkState; since: string | null; project_id: string | null; shifts: PanelShift[]; review: number; leaves: PanelLeave[];
  transfers: PanelTransfer[]; holidays: { day: string; name: string }[]; vacation: { year: number; entitlement: number; used: number; pending: number } | null;
};
/** Bežné odpovede tabletu, ktoré nie sú úspechom. */
export type PanelRefusal = { status: "wrong_pin" | "locked" | "no_pin" | "refused"; message: string; code?: string; other_project?: boolean };
export type PanelEventResult = {
  status: "ok"; event_id: string; kind: EventKind; occurred_at: string; photo: boolean; project_name: string; minutes: number | null; missing_out?: string;
};

export const LEAVE_TYPES: [string, string][] = [
  ["vacation", "Dovolenka"], ["doctor", "Lekár"], ["sick", "PN"], ["paid_leave", "Platené voľno"], ["unpaid", "Neplatené voľno"],
  ["obstacle", "Prekážka v práci"], ["other", "Iné"],
];

// ------------------------------------------------------------ kancelária
export const KIND_LABEL: Record<EventKind, string> = {
  in: "Príchod", out: "Odchod", break_start: "Začiatok prestávky", break_end: "Koniec prestávky", transfer: "Presun na inú stavbu",
};
export const ISSUE_LABEL: Record<string, string> = {
  missing_out: "Chýba odchod", missing_in: "Chýba príchod", duplicate_in: "Dva príchody za sebou", locked: "Hodiny sú už schválené",
  closed_month: "Mesiac je uzavretý", over_limit: "Viac ako 24 h za deň", no_shift: "Bez príchodu", break_order: "Prestávka nesedí",
};
export const ISSUE_HELP: Record<string, string> = {
  missing_out: "Doplňte čas odchodu. Dovtedy sa hodiny nepočítajú.",
  missing_in: "Doplňte čas príchodu. Dovtedy sa hodiny nepočítajú.",
  duplicate_in: "Zneplatnite ten príchod, ktorý neplatí.",
  locked: "Z tabletu prišla zmena až po schválení hodín. Vráťte hodiny v Dochádzke na opravu a potom smenu prepočítajte.",
  closed_month: "Záznam prišiel až po uzávierke mesiaca, hodiny sa doň nezapísali.",
  over_limit: "Pracovník by mal za deň viac ako 24 hodín. Skontrolujte ručne zapísané hodiny v ten istý deň a smenu prepočítajte.",
};
export const REVIEW_LABEL: Record<string, string> = { pin: "PIN sa nepotvrdil", old: "Odoslané po viac ako 7 dňoch" };

export type PanelSettings = {
  photo_enabled: boolean; photo_on_transfer: boolean; photo_retention_days: number; photo_purpose: string | null; photo_legal_basis: string | null;
  photo_confirmed_by_name: string | null; photo_confirmed_at: string | null; privacy_notice: string | null; rounding_minutes: number; auto_break_minutes: number;
  auto_break_after_hours: string; overtime_after_hours: string | null; max_shift_hours: number; roster_scope: "all" | "assigned"; can_manage: boolean;
};
export type PhotoRow = {
  event_id: string; employee_id: string; employee_name: string; kind: EventKind; occurred_at: string; project_name: string; size_bytes: number; delete_after: string;
};
export type PhotoList = { items: PhotoRow[]; total: number; total_bytes: number; retention_days: number; can_delete: boolean };
export type Device = {
  id: string; name: string; project_id: string; project_name: string; is_active: boolean; paired_at: string | null; last_seen_at: string | null;
  pending_events: number; can_manage: boolean;
};
export type PinRow = {
  employee_id: string; employee_name: string; position: string | null; set_at: string | null; locked_until: string | null; changed_by_employee: boolean; projects: string | null; can_reveal: boolean;
  phone: string | null; email: string | null; shared_at: string | null; shared_via: "sms" | "email" | null;
};
export type PinShare = { to: string; text: string; link: string; qr: string | null };
export type Overview = {
  generated_at: string; finished: number; attention: number; review: number; sync_issues: number; transfers: number; can_correct: boolean;
  present: { shift_id: string; employee_id: string; employee_name: string; position: string | null; project_id: string; project_name: string; started_at: string; on_break_since: string | null }[];
  absent: { employee_id: string; employee_name: string; leave_type: string; date_to: string }[]; expected_missing: string[];
};
export type ShiftEvent = {
  id: string; kind: EventKind; occurred_at: string; project_name: string; to_project_name: string | null; device_name: string | null; source: "panel" | "correction";
  is_offline: boolean; pin_status: string; status: "valid" | "review" | "void"; review_reason: string | null; issue: string | null;
  photo_status: "none" | "expected" | "missing" | "stored" | "deleted"; author_name: string | null;
};
export type Shift = {
  id: string; employee_id: string; employee_name: string; work_date: string; started_at: string | null; ended_at: string | null; status: "open" | "closed" | "attention";
  issue: string | null; minutes: number; break_minutes: number; projects: string; project_id: string; approved: boolean; corrected: boolean; can_correct: boolean;
};
export type ShiftDetail = Shift & {
  events: ShiftEvent[]; can_see_photos: boolean;
  corrections: { created_at: string; action: "add" | "void" | "move" | "confirm"; kind: EventKind; old_time: string | null; new_time: string | null; reason: string; author_name: string | null }[];
};
export type ReviewEvent = ShiftEvent & { employee_id: string; employee_name: string; project_id: string; can_correct: boolean };
export type SyncIssue = { id: string; message: string; project_name: string; device_name: string; kind: EventKind | null; occurred_at: string | null; created_at: string };
export type Transfer = {
  id: string; employee_id: string; employee_name: string; from_project_name: string | null; to_project_name: string; starts_on: string; ends_on: string | null; reason: string | null;
  status: PanelLeave["status"]; rejection_reason: string | null; decided_by_name: string | null; decided_at: string | null; created_at: string; from_tablet: boolean; can_decide: boolean; can_notify: boolean;
};
export type Assignment = { employee_id: string; employee_name: string; project_id: string; project_name: string; valid_from: string; valid_to: string | null };

/** 510 -> „8 h 30 min“ */
export const hm = (min: number) => (min < 60 ? `${min} min` : `${Math.floor(min / 60)} h${min % 60 ? ` ${min % 60} min` : ""}`);
