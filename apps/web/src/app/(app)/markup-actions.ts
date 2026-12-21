"use server";
import { api, ApiError } from "@/lib/api";
import type { Geometry, Markup, MarkupKind, MarkupShare, MarkupShareCreated } from "@/lib/types-markup";

/** Akcie editora značiek. Oprávnenia a platnosť údajov vždy overí API a databáza. */
type Result<T> = { ok: true; data: T } | { ok: false; message: string };
const UUID = /^[0-9a-f-]{36}$/;

function check(...ids: string[]) {
  for (const i of ids) if (!UUID.test(i)) throw new ApiError(400, "Neplatný identifikátor.");
}

async function run<T>(f: () => Promise<T>): Promise<Result<T>> {
  try {
    return { ok: true, data: await f() };
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.fieldErrors[0]?.message ?? e.message };
    return { ok: false, message: "Akciu sa nepodarilo vykonať." };
  }
}

export async function createMarkup(versionId: string, body: { page: number; kind: MarkupKind; geometry: Geometry; color: string; text?: string | null }) {
  return run(() => { check(versionId); return api<Markup>(`/document-versions/${versionId}/markups`, { method: "POST", body }); });
}

export async function updateMarkup(id: string, body: { geometry?: Geometry; color?: string; text?: string | null; status?: "open" | "resolved"; version: number }) {
  return run(() => { check(id); return api<Markup>(`/markups/${id}`, { method: "PATCH", body }); });
}

export async function deleteMarkup(id: string) {
  return run(async () => { check(id); await api(`/markups/${id}`, { method: "DELETE" }); return true; });
}

export async function startMarkupPhoto(id: string, mimeType: string, size: number) {
  return run(() => {
    check(id);
    return api<{ upload_url: string; method: string; headers: Record<string, string> }>(`/markups/${id}/photo`, {
      method: "POST", body: { mime_type: mimeType, size_bytes: size },
    });
  });
}

export async function completeMarkupPhoto(id: string) {
  return run(() => { check(id); return api<Markup>(`/markups/${id}/photo/complete`, { method: "POST" }); });
}

export async function carryMarkups(versionId: string, fromVersionId: string, includeResolved: boolean) {
  return run(() => {
    check(versionId, fromVersionId);
    return api<{ copied: number; skipped: number; from_version_no: number }>(`/document-versions/${versionId}/markups/carry`, {
      method: "POST", body: { from_version_id: fromVersionId, include_resolved: includeResolved },
    });
  });
}

export async function issueFromMarkup(id: string, body: { title: string; category: "quality" | "safety"; severity: string }) {
  return run(() => { check(id); return api<Markup>(`/markups/${id}/issue`, { method: "POST", body }); });
}

export async function taskFromMarkup(id: string, body: { title: string; priority: string; assignee_id?: string | null }) {
  return run(() => { check(id); return api<Markup>(`/markups/${id}/task`, { method: "POST", body }); });
}

export async function createMarkupShare(versionId: string, body: {
  label: string; valid_days: number; page: number | null; message: string | null; emails: string[]; user_ids: string[];
}) {
  return run(() => { check(versionId, ...body.user_ids); return api<MarkupShareCreated>(`/document-versions/${versionId}/markup-shares`, { method: "POST", body }); });
}

export async function revokeMarkupShare(id: string) {
  return run(() => { check(id); return api<MarkupShare>(`/markup-shares/${id}/revoke`, { method: "POST" }); });
}
