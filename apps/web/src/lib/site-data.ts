import "server-only";
import { api } from "./api";
import type { DiaryEntry, DiaryEntryDetail, Photo } from "./types-diary";
import type { Schedule } from "./types-schedule";

export type SiteInfo = { schedule: Schedule | null; diary: DiaryEntry | null; photo: Photo | null; canDiary: boolean };

/** Harmonogram a posledný denník stavby. Čo používateľ nesmie vidieť alebo čo sa nepodarí načítať, jednoducho chýba. */
export async function loadSite(id: string): Promise<SiteInfo> {
  const [schedule, diary] = await Promise.all([
    api<Schedule>(`/projects/${id}/schedule`).catch(() => null),
    api<DiaryEntry[]>(`/projects/${id}/diary`, { query: { limit: "1" } }).catch(() => null),
  ]);
  const last = diary?.[0] ?? null;
  const detail = last ? await api<DiaryEntryDetail>(`/diary/${last.id}`).catch(() => null) : null;
  return { schedule, diary: last, photo: detail?.photos.findLast((p) => p.url) ?? null, canDiary: diary !== null };
}
