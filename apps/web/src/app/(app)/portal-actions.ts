"use server";
import { api, toFormState, type FormState } from "@/lib/api";
import { bool, id, run, text, UUID } from "@/lib/form-data";

const base = (fd: FormData) => `/projects/${id(fd, "project_id")}/portal`;

export async function savePortal(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(base(fd), {
    method: "PUT",
    body: {
      message: text(fd, "message"), contact_name: text(fd, "contact_name"), contact_phone: text(fd, "contact_phone"), contact_email: text(fd, "contact_email"),
      show_activities: fd.get("detail") !== "milestones", version: Number(fd.get("version") ?? 0),
    },
  }), "Uložené.");
}

export async function addPortalPhotos(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const ids = fd.getAll("photo_id").map(String).filter((x) => UUID.test(x));
  if (ids.length === 0) return { ok: false, message: "Označte aspoň jednu fotku." };
  return run(() => api(`${base(fd)}/photos`, { method: "POST", body: { photo_ids: ids } }), "Fotky sú v portáli.");
}
export async function addPortalDocument(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`${base(fd)}/documents`, { method: "POST", body: { document_id: id(fd, "document_id") } }), "Dokument je v portáli.");
}
export async function addPortalChange(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`${base(fd)}/changes`, { method: "POST", body: { change_id: id(fd, "change_id") } }), "Zmenový list čaká v portáli na podpis.");
}
export async function removePortalItem(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/portal-items/${id(fd, "item_id")}`, { method: "DELETE" }), "Odobraté.");
}

export type PortalLinkState = FormState & { linkId?: string; token?: string };
export async function createPortalLink(_: PortalLinkState | undefined, fd: FormData): Promise<PortalLinkState> {
  let link: { id: string; token: string } | undefined;
  try {
    const state = await run(async () => {
      link = await api(`${base(fd)}/links`, { method: "POST", body: { label: text(fd, "label") ?? "", can_sign: bool(fd, "can_sign"), valid_days: Number(fd.get("valid_days") ?? 365) } });
    }, "Odkaz je vytvorený. Pošlite ho teraz, neskôr sa už nezobrazí.");
    return { ...state, linkId: link?.id, token: link?.token };
  } catch (e) {
    return toFormState(e);
  }
}
export async function revokePortalLink(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/portal-links/${id(fd, "link_id")}/revoke`, { method: "POST" }), "Odkaz je zrušený.");
}

// ---------------------------------------------------------------- portál subdodávateľa
const supplierBase = (fd: FormData) => `/projects/${id(fd, "project_id")}/supplier-portal/${id(fd, "supplier_id")}`;

export async function addSupplierDocument(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`${supplierBase(fd)}/items`, { method: "POST", body: { document_id: id(fd, "document_id") } }), "Dokument je v portáli.");
}
export async function addSupplierActivity(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`${supplierBase(fd)}/items`, { method: "POST", body: { activity_id: id(fd, "activity_id") } }), "Činnosť je v portáli.");
}
export async function removeSupplierItem(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/supplier-portal-items/${id(fd, "item_id")}`, { method: "DELETE" }), "Odobraté.");
}
export async function createSupplierLink(_: PortalLinkState | undefined, fd: FormData): Promise<PortalLinkState> {
  let link: { id: string; token: string } | undefined;
  try {
    const state = await run(async () => {
      link = await api(`${supplierBase(fd)}/links`, { method: "POST", body: { label: text(fd, "label") ?? "", show_orders: bool(fd, "show_orders"), valid_days: Number(fd.get("valid_days") ?? 180) } });
    }, "Odkaz je vytvorený. Pošlite ho teraz, neskôr sa už nezobrazí.");
    return { ...state, linkId: link?.id, token: link?.token };
  } catch (e) {
    return toFormState(e);
  }
}
