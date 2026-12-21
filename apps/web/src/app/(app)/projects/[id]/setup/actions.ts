"use server";
import { revalidatePath } from "next/cache";
import { api, ApiError } from "@/lib/api";

const UUID = /^[0-9a-f-]{36}$/;

export type SetupApply = {
  project_version: number;
  categories: { document_id: string; version: number; category: string }[];
  budget_document_ids: string[];
  client_name?: string | null;
  site_address?: string | null;
};

/** Prečíta text ešte nespracovaných dokumentov (po dávkach). Vráti, koľko ostáva. */
export async function readProjectTexts(projectId: string): Promise<{ ok: boolean; remaining: number; message?: string }> {
  if (!UUID.test(projectId)) return { ok: false, remaining: 0, message: "Neplatný projekt." };
  try {
    const r = await api<{ remaining: number }>(`/projects/${projectId}/documents/text-index`, { method: "POST" });
    revalidatePath(`/projects/${projectId}/setup`);
    return { ok: true, remaining: r.remaining };
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, remaining: 0, message: e.message };
    throw e;
  }
}

export async function applySetup(projectId: string, body: SetupApply): Promise<{ ok: boolean; message: string }> {
  if (!UUID.test(projectId)) return { ok: false, message: "Neplatný projekt." };
  try {
    const r = await api<{ categories: number; budgets: string[]; project_updated: boolean }>(
      `/projects/${projectId}/setup/apply`, { method: "POST", body });
    revalidatePath(`/projects/${projectId}`, "layout");
    const parts = [
      r.categories ? `zaradené dokumenty: ${r.categories}` : null,
      r.budgets.length ? `vytvorený návrh rozpočtu (${r.budgets.length}) – skontrolujte a schváľte ho v záložke Rozpočet` : null,
      r.project_updated ? "doplnené údaje stavby" : null,
    ].filter(Boolean);
    return { ok: true, message: parts.length ? `Hotovo: ${parts.join(", ")}.` : "Nič nebolo vybraté." };
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.message };
    throw e;
  }
}
