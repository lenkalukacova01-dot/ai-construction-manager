"use server";
import { revalidatePath } from "next/cache";
import { api, toFormState, type FormState } from "@/lib/api";
import type { Schedule } from "@/lib/types-schedule";

const UUID = /^[0-9a-f-]{36}$/;
function id(fd: FormData, key: string): string {
  const v = String(fd.get(key) ?? "");
  if (!UUID.test(v)) throw new Error("Neplatný identifikátor.");
  return v;
}
function optId(fd: FormData, key: string): string | null {
  const v = String(fd.get(key) ?? "");
  return v === "" ? null : id(fd, key);
}
function text(fd: FormData, key: string): string | null {
  const v = String(fd.get(key) ?? "").trim();
  return v === "" ? null : v;
}
function num(fd: FormData, key: string): string | null {
  const raw = String(fd.get(key) ?? "").replace(/[\s\u00a0%]/g, "").replace(",", ".");
  return raw === "" ? null : raw;
}

/** Spoločný obal: zavolá API, obnoví stránku harmonogramu, chybu vráti do formulára. */
async function run(fd: FormData, call: (projectId: string) => Promise<unknown>, message: string): Promise<FormState> {
  const projectId = id(fd, "project_id");
  try {
    await call(projectId);
  } catch (err) {
    return toFormState(err);
  }
  revalidatePath(`/projects/${projectId}/schedule`);
  return { ok: true, message };
}

export async function createPhase(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(fd, (p) => api(`/projects/${p}/schedule/phases`, { method: "POST", body: { name: text(fd, "name") ?? "" } }), "Etapa bola pridaná.");
}

export async function deletePhase(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(fd, () => api(`/schedule-phases/${id(fd, "phase_id")}`, { method: "DELETE" }), "Etapa bola zmazaná.");
}

export async function createActivity(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const milestone = fd.get("is_milestone") === "on";
  const start = text(fd, "start_date");
  return run(fd, (p) => api<Schedule>(`/projects/${p}/schedule/activities`, {
    method: "POST",
    body: {
      name: text(fd, "name") ?? "", code: text(fd, "code"), phase_id: optId(fd, "phase_id"), start_date: start,
      end_date: milestone ? start : text(fd, "end_date"), responsible_id: optId(fd, "responsible_id"), team: text(fd, "team"),
      planned_hours: num(fd, "planned_hours"), budget_code: text(fd, "budget_code"), is_milestone: milestone,
    },
  }), "Činnosť bola pridaná.");
}

/** Úprava plnenia, stavu a (pre vedenie) termínov jednej činnosti. Posielajú sa iba vyplnené polia. */
export async function updateActivity(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const body: Record<string, unknown> = { version: Number(fd.get("version")) };
  for (const k of ["status", "start_date", "end_date"]) if (fd.has(k) && text(fd, k)) body[k] = text(fd, k);
  if (fd.has("progress_pct") && num(fd, "progress_pct") !== null) body.progress_pct = num(fd, "progress_pct");
  return run(fd, () => api(`/schedule-activities/${id(fd, "activity_id")}`, { method: "PATCH", body }), "Činnosť bola uložená.");
}

export async function deleteActivity(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(fd, () => api(`/schedule-activities/${id(fd, "activity_id")}`, { method: "DELETE" }), "Činnosť bola zmazaná.");
}

export async function createDependency(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const lag = String(fd.get("lag_days") ?? "").trim();
  return run(fd, (p) => api(`/projects/${p}/schedule/dependencies`, {
    method: "POST",
    body: { predecessor_id: id(fd, "predecessor_id"), successor_id: id(fd, "successor_id"), lag_days: lag === "" ? 0 : Number(lag) },
  }), "Nadväznosť bola pridaná.");
}

export async function deleteDependency(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(fd, () => api(`/schedule-dependencies/${id(fd, "dependency_id")}`, { method: "DELETE" }), "Nadväznosť bola zmazaná.");
}

export async function setBaseline(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(fd, (p) => api(`/projects/${p}/schedule/baseline`, { method: "POST" }), "Základný plán bol uložený.");
}

export async function reschedule(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(fd, (p) => api(`/projects/${p}/schedule/reschedule`, { method: "POST" }), "Termíny boli posunuté podľa nadväzností.");
}
