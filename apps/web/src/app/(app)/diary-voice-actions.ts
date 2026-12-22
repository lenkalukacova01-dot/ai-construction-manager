"use server";
import { revalidatePath } from "next/cache";
import { api, ApiError } from "@/lib/api";
import type { VoiceLanguage, VoiceProposal, VoiceSave, VoiceTarget } from "@/lib/types-diary-voice";

/** Denník hlasom. Oprávnenia, súhlas s AI aj pravidlá denníka overí API a databáza. */
type Result<T> = { ok: true; data: T } | { ok: false; message: string; status?: number };
const UUID = /^[0-9a-f-]{36}$/;

async function run<T>(projectId: string, f: () => Promise<T>): Promise<Result<T>> {
  if (!UUID.test(projectId)) return { ok: false, message: "Neplatná stavba." };
  try {
    return { ok: true, data: await f() };
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.fieldErrors[0]?.message ?? e.message, status: e.status };
    return { ok: false, message: "Akciu sa nepodarilo vykonať. Skúste to znova." };
  }
}

export async function transcribeDictation(projectId: string, fd: FormData) {
  return run(projectId, () => api<{ text: string }>(`/projects/${projectId}/diary/voice/transcribe`, { method: "POST", body: fd }));
}

export async function proposeDictation(projectId: string, body: { text: string; language: VoiceLanguage; entry_date: string }) {
  return run(projectId, () => api<VoiceProposal>(`/projects/${projectId}/diary/voice/propose`, { method: "POST", body }));
}

export async function dictationTarget(projectId: string, day: string) {
  return run(projectId, () => api<VoiceTarget>(`/projects/${projectId}/diary/voice/target`, { query: { day } }));
}

export async function saveDictation(projectId: string, body: VoiceSave) {
  const r = await run(projectId, () => api<{ entry_id: string; mode: string; tasks_created: number }>(`/projects/${projectId}/diary/voice/save`, { method: "POST", body }));
  if (r.ok) revalidatePath("/", "layout");
  return r;
}
