"use server";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { api, toFormState, type FormState } from "@/lib/api";
import type { DiaryEntry } from "@/lib/types-diary";

const UUID = /^[0-9a-f-]{36}$/;
function id(fd: FormData, key: string): string {
  const v = String(fd.get(key) ?? "");
  if (!UUID.test(v)) throw new Error("Neplatný identifikátor.");
  return v;
}
function text(fd: FormData, key: string): string | null {
  const v = String(fd.get(key) ?? "").trim();
  return v === "" ? null : v;
}
function num(fd: FormData, key: string): string | null {
  const raw = String(fd.get(key) ?? "").replace(/[\s\u00a0]/g, "").replace(",", ".");
  return raw === "" ? null : raw;
}
function diaryBody(fd: FormData) {
  const workers = String(fd.get("workers_count") ?? "").trim();
  return {
    entry_date: text(fd, "entry_date"), work_description: text(fd, "work_description") ?? "", weather: text(fd, "weather"),
    temperature_min: num(fd, "temperature_min"), temperature_max: num(fd, "temperature_max"),
    workers_count: workers === "" ? null : Number(workers), materials: text(fd, "materials"), machinery: text(fd, "machinery"),
    inspections: text(fd, "inspections"), events: text(fd, "events"),
  };
}

export async function createDiaryEntry(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  let e: DiaryEntry;
  try {
    e = await api<DiaryEntry>(`/projects/${projectId}/diary`, { method: "POST", body: diaryBody(fd) });
  } catch (err) {
    return toFormState(err);
  }
  redirect(`/projects/${projectId}/diary/${e.id}`);
}

export async function updateDiaryEntry(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  const entryId = id(fd, "entry_id");
  try {
    await api(`/diary/${entryId}`, { method: "PATCH", body: { ...diaryBody(fd), version: Number(fd.get("version")) } });
  } catch (err) {
    return toFormState(err);
  }
  revalidatePath(`/projects/${projectId}/diary`, "layout");
  return { ok: true, message: "Záznam bol uložený." };
}

export async function signDiaryEntry(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  try {
    await api(`/diary/${id(fd, "entry_id")}/sign`, { method: "POST", body: { version: Number(fd.get("version")) } });
  } catch (err) {
    return toFormState(err);
  }
  revalidatePath(`/projects/${projectId}/diary`, "layout");
  return { ok: true, message: "Záznam je podpísaný a uzamknutý." };
}

export async function deleteDiaryEntry(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  try {
    await api(`/diary/${id(fd, "entry_id")}`, { method: "DELETE" });
  } catch (err) {
    return toFormState(err);
  }
  redirect(`/projects/${projectId}/diary`);
}

export async function addAddendum(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  try {
    await api(`/diary/${id(fd, "entry_id")}/addenda`, { method: "POST", body: { text: text(fd, "text") ?? "" } });
  } catch (err) {
    return toFormState(err);
  }
  revalidatePath(`/projects/${projectId}/diary`, "layout");
  return { ok: true, message: "Doplnok bol zapísaný." };
}

// ------------------------------------------------------------------ úlohy
export async function createTask(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  const assignee = String(fd.get("assignee_id") ?? "");
  try {
    await api(`/projects/${projectId}/tasks`, {
      method: "POST",
      body: {
        title: text(fd, "title") ?? "", description: text(fd, "description"), due_date: text(fd, "due_date"),
        priority: text(fd, "priority") ?? "normal", assignee_id: UUID.test(assignee) ? assignee : null,
      },
    });
  } catch (err) {
    return toFormState(err);
  }
  revalidatePath("/", "layout");
  return { ok: true, message: "Úloha bola zadaná." };
}

export async function setTaskStatus(_: FormState | undefined, fd: FormData): Promise<FormState> {
  try {
    await api(`/tasks/${id(fd, "task_id")}`, { method: "PATCH", body: { status: text(fd, "status"), version: Number(fd.get("version")) } });
  } catch (err) {
    return toFormState(err);
  }
  revalidatePath("/", "layout");
  return { ok: true };
}

export async function deleteTask(_: FormState | undefined, fd: FormData): Promise<FormState> {
  try {
    await api(`/tasks/${id(fd, "task_id")}`, { method: "DELETE" });
  } catch (err) {
    return toFormState(err);
  }
  revalidatePath("/", "layout");
  return { ok: true };
}
