import type { Weather } from "./types-diary";

export type DiaryBody = {
  entry_date: string | null; work_description: string; weather: Weather | null; temperature_min: string | null; temperature_max: string | null;
  workers_count: number | null; materials: string | null; machinery: string | null; inspections: string | null; events: string | null;
};
export function text(fd: FormData, key: string): string | null {
  const v = String(fd.get(key) ?? "").trim();
  return v === "" ? null : v;
}
function num(fd: FormData, key: string): string | null {
  const raw = String(fd.get(key) ?? "").replace(/[\s\u00a0]/g, "").replace(",", ".");
  return raw === "" ? null : raw;
}
/** Telo záznamu z formulára; rovnaké pre odoslanie na server aj pre zápis uložený v telefóne. */
export function diaryBody(fd: FormData): DiaryBody {
  const workers = String(fd.get("workers_count") ?? "").trim();
  return {
    entry_date: text(fd, "entry_date"), work_description: text(fd, "work_description") ?? "", weather: text(fd, "weather") as Weather | null,
    temperature_min: num(fd, "temperature_min"), temperature_max: num(fd, "temperature_max"),
    workers_count: workers === "" ? null : Number(workers), materials: text(fd, "materials"), machinery: text(fd, "machinery"),
    inspections: text(fd, "inspections"), events: text(fd, "events"),
  };
}
