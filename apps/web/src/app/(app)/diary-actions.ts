"use server";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { api, ApiError, toFormState, type FormState } from "@/lib/api";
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
  if (!text(fd, "signature")) return { ok: false, message: "Podpíšte sa do vyznačeného poľa." };
  try {
    await api(`/diary/${id(fd, "entry_id")}/sign`, { method: "POST", body: { version: Number(fd.get("version")), signature: text(fd, "signature") } });
  } catch (err) {
    return toFormState(err);
  }
  revalidatePath(`/projects/${projectId}/diary`, "layout");
  return { ok: true, message: "Záznam je podpísaný a uzamknutý." };
}

export async function correctDiaryEntry(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  if (!text(fd, "signature")) return { ok: false, message: "Podpíšte sa do vyznačeného poľa." };
  try {
    await api(`/diary/${id(fd, "entry_id")}/correct`, {
      method: "POST", body: { ...diaryBody(fd), version: Number(fd.get("version")), reason: text(fd, "reason") ?? "", signature: text(fd, "signature") },
    });
  } catch (err) {
    return toFormState(err);
  }
  revalidatePath(`/projects/${projectId}/diary`, "layout");
  return { ok: true, message: "Oprava je podpísaná a uložená." };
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

// ------------------------------------------------------------------ fotky
type PhotoTicket = { photo_id: string; upload_url: string; method: string; headers: Record<string, string>; expires_in: number };

export async function startPhotoUpload(input: { entryId: string; fileName: string; mimeType: string; size: number; caption?: string }):
  Promise<{ ok: true; ticket: PhotoTicket } | { ok: false; message: string }> {
  if (!UUID.test(input.entryId)) return { ok: false, message: "Neplatný záznam." };
  try {
    const ticket = await api<PhotoTicket>(`/diary/${input.entryId}/photos/uploads`, {
      method: "POST", body: { file_name: input.fileName, mime_type: input.mimeType, size_bytes: input.size, caption: input.caption || null },
    });
    return { ok: true, ticket };
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.fieldErrors[0]?.message ?? e.message };
    throw e;
  }
}

export async function completePhotoUpload(projectId: string, photoId: string): Promise<{ ok: boolean; message?: string }> {
  if (!UUID.test(projectId) || !UUID.test(photoId)) return { ok: false, message: "Neplatná fotka." };
  try {
    await api(`/diary-photos/${photoId}/complete`, { method: "POST" });
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.message };
    throw e;
  }
  revalidatePath(`/projects/${projectId}/diary`, "layout");
  return { ok: true };
}

export async function deletePhoto(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  try {
    await api(`/diary-photos/${id(fd, "photo_id")}`, { method: "DELETE" });
  } catch (err) {
    return toFormState(err);
  }
  revalidatePath(`/projects/${projectId}/diary`, "layout");
  return { ok: true };
}

// ------------------------------------------------------------------ zdieľanie
export type ShareResult = FormState & { token?: string; shareId?: string };

export async function createShare(_: ShareResult | undefined, fd: FormData): Promise<ShareResult> {
  const projectId = id(fd, "project_id");
  try {
    const r = await api<{ id: string; token: string }>(`/projects/${projectId}/diary/shares`, {
      method: "POST",
      body: {
        label: text(fd, "label") ?? "", date_from: text(fd, "date_from"), date_to: text(fd, "date_to"),
        include_photos: fd.get("include_photos") === "on", valid_days: Number(fd.get("valid_days") ?? 30),
      },
    });
    revalidatePath(`/projects/${projectId}/diary`);
    return { ok: true, message: "Odkaz bol vytvorený. Pošlite alebo skopírujte ho teraz, neskôr sa už nezobrazí.", token: r.token, shareId: r.id };
  } catch (err) {
    return toFormState(err);
  }
}

export async function revokeShare(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  try {
    await api(`/diary-shares/${id(fd, "share_id")}/revoke`, { method: "POST" });
  } catch (err) {
    return toFormState(err);
  }
  revalidatePath(`/projects/${projectId}/diary`);
  return { ok: true, message: "Odkaz bol zrušený." };
}
