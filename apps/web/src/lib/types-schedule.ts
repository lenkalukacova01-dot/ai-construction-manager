export type ActivityStatus = "new" | "ready" | "waiting_material" | "in_progress" | "paused" | "review" | "done" | "approved";

export const ACTIVITY_STATUSES: ActivityStatus[] = ["new", "ready", "waiting_material", "in_progress", "paused", "review", "done", "approved"];
export const ACTIVITY_STATUS_LABEL: Record<ActivityStatus, string> = {
  new: "Nová", ready: "Pripravená", waiting_material: "Čaká na materiál", in_progress: "Prebieha",
  paused: "Pozastavená", review: "Na kontrole", done: "Dokončená", approved: "Schválená",
};
export const ACTIVITY_STATUS_TONE: Record<ActivityStatus, "neutral" | "ok" | "warn" | "crit" | "info"> = {
  new: "neutral", ready: "info", waiting_material: "warn", in_progress: "info", paused: "warn", review: "info", done: "ok", approved: "ok",
};

export type Phase = { id: string; name: string; position: number; version: number };
export type Dependency = { id: string; predecessor_id: string; successor_id: string; lag_days: number };
export type Activity = {
  id: string; phase_id: string | null; code: string | null; name: string; description: string | null;
  start_date: string; end_date: string; duration_days: number; responsible_id: string | null; responsible_name: string | null;
  team: string | null; planned_hours: string | null; progress_pct: string; status: ActivityStatus; budget_code: string | null;
  is_milestone: boolean; baseline_start: string | null; baseline_end: string | null; actual_start: string | null; actual_end: string | null;
  version: number; can_edit: boolean;
  early_start: string | null; early_finish: string | null; late_start: string | null; late_finish: string | null;
  total_float: number | null; critical: boolean; conflict: boolean; delay_days: number | null; overdue: boolean; open_tasks: number;
};
export type Schedule = {
  project_id: string; can_manage: boolean; phases: Phase[]; activities: Activity[]; dependencies: Dependency[];
  project_start: string | null; project_finish: string | null; critical_path: string[]; conflicts: number; overdue: number;
  progress_pct: string | null;
  contract_end: string | null; extension_days: number; revised_end: string | null; finish_vs_deadline_days: number | null;
};
