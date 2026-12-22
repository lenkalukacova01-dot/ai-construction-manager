"use server";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { api, ApiError, toFormState, type FormState } from "@/lib/api";
import { bool, id, run, text, UUID } from "@/lib/form-data";
import type { UploadTicket } from "@/components/direct-upload";
import type { AssetDetail, DiaryPhoto } from "@/lib/types-passport";

const version = (fd: FormData) => Number(fd.get("version"));

export async function savePassport(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/projects/${id(fd, "project_id")}/passport`, {
    method: "PUT",
    body: {
      building_name: text(fd, "building_name") ?? "", address: text(fd, "address"), handover_date: text(fd, "handover_date"), intro: text(fd, "intro"),
      contact_name: text(fd, "contact_name"), contact_phone: text(fd, "contact_phone"), contact_email: text(fd, "contact_email"),
      version: fd.has("version") ? version(fd) : null,
    },
  }), "Pas budovy bol uložený.");
}

export async function publishPassport(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const published = bool(fd, "published");
  return run(() => api(`/projects/${id(fd, "project_id")}/passport/publish`, { method: "POST", body: { published, version: version(fd) } }),
    published ? "Pas je zverejnený, QR kódy fungujú." : "Pas je skrytý, QR kódy nič nezobrazia.");
}

export async function renewCode(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const path = fd.has("asset_id") ? `/passport-assets/${id(fd, "asset_id")}` : `/projects/${id(fd, "project_id")}/passport`;
  return run(() => api(`${path}/code/renew`, { method: "POST" }), "QR kód bol vymenený. Vytlačte nový štítok.");
}

function assetBody(fd: FormData) {
  return {
    kind: text(fd, "kind") ?? "other", name: text(fd, "name") ?? "", location: text(fd, "location"), manufacturer: text(fd, "manufacturer"),
    model: text(fd, "model"), serial_number: text(fd, "serial_number"), installed_on: text(fd, "installed_on"),
    warranty_until: text(fd, "warranty_until"), warranty_note: text(fd, "warranty_note"), first_revision_due: text(fd, "first_revision_due"),
    instructions: text(fd, "instructions"), internal_note: text(fd, "internal_note"),
  };
}

export async function createAsset(_: FormState | undefined, fd: FormData): Promise<FormState> {
  let a: AssetDetail;
  try {
    a = await api<AssetDetail>(`/projects/${id(fd, "project_id")}/passport/assets`, { method: "POST", body: assetBody(fd) });
  } catch (e) {
    return toFormState(e);
  }
  redirect(`/passports/assets/${a.id}`);
}

export async function updateAsset(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/passport-assets/${id(fd, "asset_id")}`, { method: "PATCH", body: { ...assetBody(fd), version: version(fd) } }), "Údaje boli uložené.");
}

export async function archiveAsset(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const archived = bool(fd, "archived");
  return run(() => api(`/passport-assets/${id(fd, "asset_id")}`, { method: "PATCH", body: { archived, version: version(fd) } }),
    archived ? "Zariadenie bolo vyradené z pasu." : "Zariadenie bolo obnovené.");
}

export async function addRevision(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/passport-assets/${id(fd, "asset_id")}/revisions`, {
    method: "POST",
    body: {
      title: text(fd, "title") ?? "", performed_on: text(fd, "performed_on"), performed_by: text(fd, "performed_by"), result: text(fd, "result") ?? "ok",
      next_due: text(fd, "next_due"), note: text(fd, "note"),
    },
  }), "Revízia bola zapísaná.");
}

export async function deleteRevision(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/passport-revisions/${id(fd, "revision_id")}`, { method: "DELETE" }), "Revízia bola odstránená.");
}

export async function updateFile(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/passport-files/${id(fd, "file_id")}`, { method: "PATCH", body: { is_public: bool(fd, "is_public"), version: version(fd) } }), "Uložené.");
}

export async function deleteFile(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/passport-files/${id(fd, "file_id")}`, { method: "DELETE" }), "Súbor bol odobratý z pasu.");
}

type Meta = { category: string; caption: string; isPublic: boolean; revisionId: string | null };
export async function startPassportUpload(assetId: string, meta: Meta, name: string, type: string, size: number):
  Promise<{ ok: true; ticket: UploadTicket } | { ok: false; message: string }> {
  if (!UUID.test(assetId)) return { ok: false, message: "Neplatné zariadenie." };
  try {
    const ticket = await api<UploadTicket>(`/passport-assets/${assetId}/files`, {
      method: "POST",
      body: { file_name: name, mime_type: type || "application/octet-stream", size_bytes: size, category: meta.category, caption: meta.caption || null,
              is_public: meta.isPublic, revision_id: meta.revisionId },
    });
    return { ok: true, ticket };
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.fieldErrors[0]?.message ?? e.message };
    throw e;
  }
}

export async function completePassportUpload(fileId: string): Promise<{ ok: boolean; message?: string }> {
  if (!UUID.test(fileId)) return { ok: false, message: "Neplatný súbor." };
  try {
    await api(`/passport-files/${fileId}/complete`, { method: "POST" });
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.message };
    throw e;
  }
  revalidatePath("/", "layout");
  return { ok: true };
}

export async function findDiaryPhotos(assetId: string, q: string): Promise<{ ok: true; photos: DiaryPhoto[] } | { ok: false; message: string }> {
  if (!UUID.test(assetId)) return { ok: false, message: "Neplatné zariadenie." };
  try {
    return { ok: true, photos: await api<DiaryPhoto[]>(`/passport-assets/${assetId}/diary-photos`, { query: { q: q.slice(0, 100) } }) };
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.message };
    throw e;
  }
}

export async function addDiaryPhotos(assetId: string, photoIds: string[], isPublic: boolean): Promise<{ ok: boolean; message?: string }> {
  if (!UUID.test(assetId) || !photoIds.every((x) => UUID.test(x))) return { ok: false, message: "Neplatný výber." };
  try {
    await api(`/passport-assets/${assetId}/diary-photos`, { method: "POST", body: { photo_ids: photoIds, is_public: isPublic, category: "hidden" } });
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.message };
    throw e;
  }
  revalidatePath("/", "layout");
  return { ok: true };
}
