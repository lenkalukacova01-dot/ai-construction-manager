"use server";
import { api, ApiError } from "@/lib/api";
import type { PhotoAnalysis } from "@/lib/types-ai-photo";

/** Akcie AI analýzy fotiek. Oprávnenia (AI, denník, kvalita) overí API a databáza. */
type Result<T> = { ok: true; data: T } | { ok: false; message: string };
const UUID = /^[0-9a-f-]{36}$/;

async function run<T>(ids: string[], f: () => Promise<T>): Promise<Result<T>> {
  if (ids.some((i) => !UUID.test(i))) return { ok: false, message: "Neplatný identifikátor." };
  try {
    return { ok: true, data: await f() };
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.message };
    return { ok: false, message: "Akciu sa nepodarilo vykonať." };
  }
}

export async function analyzePhoto(photoId: string) {
  return run([photoId], () => api<PhotoAnalysis>(`/diary-photos/${photoId}/ai-analysis`, { method: "POST" }));
}

export async function decidePhotoFinding(findingId: string, status: "proposed" | "confirmed" | "rejected") {
  return run([findingId], () => api<PhotoAnalysis>(`/ai-photo-findings/${findingId}`, { method: "PATCH", body: { status } }));
}

export async function issueFromPhotoFinding(findingId: string, body: { title?: string; due_date?: string; responsible_user_id?: string }) {
  const ids = [findingId, ...(body.responsible_user_id ? [body.responsible_user_id] : [])];
  return run(ids, () => api<PhotoAnalysis>(`/ai-photo-findings/${findingId}/issue`, { method: "POST", body }));
}
