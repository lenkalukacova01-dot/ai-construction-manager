"use server";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import type { BimModel, BimTarget } from "@/lib/types-bim";

/** Akcie BIM modelu. Oprávnenia (dokumenty, rozpočet, harmonogram) overí API a databáza. */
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

export async function processBimModel(projectId: string, versionId: string) {
  const r = await run([projectId, versionId], () => api<BimModel>(`/document-versions/${versionId}/bim`, { method: "POST" }));
  if (!r.ok) return r;
  revalidatePath(`/projects/${projectId}/bim`);
  redirect(`/projects/${projectId}/bim/${r.data.id}`);
}

export async function deleteBimModel(projectId: string, modelId: string) {
  const r = await run([projectId, modelId], () => api<null>(`/bim-models/${modelId}`, { method: "DELETE" }));
  if (!r.ok) return r;
  revalidatePath(`/projects/${projectId}/bim`);
  redirect(`/projects/${projectId}/bim`);
}

export async function searchBimTargets(modelId: string, kind: "budget" | "activity", q: string) {
  return run([modelId], () => api<BimTarget[]>(`/bim-models/${modelId}/link-targets`, { query: { kind, q: q.slice(0, 100) || undefined } }));
}

export async function linkBimElements(projectId: string, modelId: string, body: {
  element_ids: string[]; budget_item_id?: string; activity_id?: string; basis?: string;
}) {
  const ids = [projectId, modelId, ...body.element_ids, ...(body.budget_item_id ? [body.budget_item_id] : []), ...(body.activity_id ? [body.activity_id] : [])];
  const r = await run(ids, () => api<{ created: number; already: number; basis: string | null }>(`/bim-models/${modelId}/links`, { method: "POST", body }));
  if (r.ok) revalidatePath(`/projects/${projectId}/bim/${modelId}`);
  return r;
}

export async function unlinkBimElement(projectId: string, modelId: string, linkId: string) {
  const r = await run([projectId, modelId, linkId], () => api<null>(`/bim-links/${linkId}`, { method: "DELETE" }));
  if (r.ok) revalidatePath(`/projects/${projectId}/bim/${modelId}`);
  return r;
}

export async function carryBimLinks(projectId: string, modelId: string, fromModelId: string) {
  const r = await run([projectId, modelId, fromModelId], () =>
    api<{ copied: number; already: number; missing_elements: number }>(`/bim-models/${modelId}/carry-links`, { method: "POST", body: { from_model_id: fromModelId } }));
  if (r.ok) revalidatePath(`/projects/${projectId}/bim/${modelId}`);
  return r;
}
