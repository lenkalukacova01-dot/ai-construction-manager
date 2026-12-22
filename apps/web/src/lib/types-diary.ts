export const WEATHER = ["sunny", "cloudy", "rain", "storm", "snow", "fog", "wind", "frost"] as const;
export type Weather = (typeof WEATHER)[number];
export const WEATHER_LABEL: Record<Weather, string> = {
  sunny: "Jasno", cloudy: "Oblačno", rain: "Dážď", storm: "Búrka", snow: "Sneh", fog: "Hmla", wind: "Veterno", frost: "Mráz",
};
export type DiaryEntry = {
  id: string; project_id: string; entry_date: string; weather: Weather | null; temperature_min: string | null;
  temperature_max: string | null; workers_count: number | null; work_description: string; materials: string | null;
  machinery: string | null; inspections: string | null; events: string | null; status: "draft" | "signed";
  signed_at: string | null; signed_by_name: string | null; author_name: string | null; addenda_count: number; version: number;
  can_edit: boolean; can_sign: boolean; can_add_addendum: boolean;
  correctable_until: string | null; can_correct: boolean;
};
export type Addendum = { id: string; text: string; created_at: string; author_name: string | null };
export type Photo = { id: string; file_name: string; caption: string | null; created_at: string; author_name: string | null; after_signing: boolean; url: string | null };
export type DiaryEntryDetail = DiaryEntry & { addenda: Addendum[]; photos: Photo[]; signature: string | null; revisions: DiaryRevision[] };
/** Znenie záznamu pred opravou. */
export type DiaryRevision = {
  id: string; signature: string | null; signed_at: string; signed_by_name: string | null; reason: string; created_at: string; created_by_name: string | null;
  content: Pick<DiaryEntry, "entry_date" | "weather" | "workers_count" | "work_description" | "materials" | "machinery" | "inspections" | "events">
    & { temperature_min: number | null; temperature_max: number | null };
};
export type Share = {
  id: string; label: string; date_from: string | null; date_to: string | null; include_photos: boolean; expires_at: string;
  revoked_at: string | null; access_count: number; last_accessed_at: string | null; created_at: string;
  created_by_name: string | null; active: boolean;
};

export const TASK_STATUSES = ["open", "in_progress", "done", "cancelled"] as const;
export type TaskStatus = (typeof TASK_STATUSES)[number];
export const TASK_STATUS_LABEL: Record<TaskStatus, string> = { open: "Nová", in_progress: "Rieši sa", done: "Hotová", cancelled: "Zrušená" };
export const TASK_STATUS_TONE: Record<TaskStatus, "neutral" | "info" | "ok" | "crit"> = { open: "neutral", in_progress: "info", done: "ok", cancelled: "neutral" };
export const PRIORITIES = ["low", "normal", "high", "urgent"] as const;
export type Priority = (typeof PRIORITIES)[number];
export const PRIORITY_LABEL: Record<Priority, string> = { low: "Nízka", normal: "Bežná", high: "Vysoká", urgent: "Urgentná" };
export type Task = {
  id: string; project_id: string; project_number: string | null; project_name: string | null; title: string;
  description: string | null; assignee_id: string | null; assignee_name: string | null; due_date: string | null;
  priority: Priority; status: TaskStatus; completed_at: string | null; overdue: boolean; version: number; can_manage: boolean;
};
