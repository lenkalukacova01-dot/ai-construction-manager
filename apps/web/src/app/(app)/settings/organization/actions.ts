"use server";
import { revalidatePath } from "next/cache";
import { api, toFormState, type FormState } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";

const FIELDS = ["name", "dic", "ic_dph", "street", "city", "postal_code", "contact_person", "email", "phone", "bank_iban", "bank_swift"];

export async function updateOrganization(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const { membership } = await getActiveMembership();
  const body: Record<string, unknown> = { version: Number(fd.get("version")) };
  for (const f of FIELDS) {
    const v = String(fd.get(f) ?? "").trim();
    body[f] = v === "" ? (f === "name" ? undefined : null) : ["ic_dph", "bank_swift"].includes(f) ? v.toUpperCase() : v;
  }
  try {
    await api(`/organizations/${membership.organization_id}`, { method: "PATCH", body });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath("/settings/organization");
  return { ok: true, message: "Údaje firmy boli uložené." };
}

export async function uploadLogo(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const { membership } = await getActiveMembership();
  const file = fd.get("logo");
  if (!(file instanceof File) || file.size === 0) return { ok: false, message: "Vyberte súbor s logom." };
  if (file.size > 4 * 1024 * 1024) return { ok: false, message: "Logo môže mať najviac 4 MB." };
  const body = new FormData();
  body.set("file", file, file.name || "logo");
  try {
    await api(`/organizations/${membership.organization_id}/logo`, { method: "PUT", body });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath("/", "layout");
  return { ok: true, message: "Logo bolo uložené. Zobrazí sa v hlavičke aplikácie a v PDF reportoch." };
}

export async function deleteLogo(): Promise<FormState> {
  const { membership } = await getActiveMembership();
  try {
    await api(`/organizations/${membership.organization_id}/logo`, { method: "DELETE" });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath("/", "layout");
  return { ok: true, message: "Logo bolo odstránené." };
}

export async function uploadStamp(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const { membership } = await getActiveMembership();
  const file = fd.get("stamp");
  if (!(file instanceof File) || file.size === 0) return { ok: false, message: "Vyberte súbor s pečiatkou." };
  if (file.size > 4 * 1024 * 1024) return { ok: false, message: "Pečiatka môže mať najviac 4 MB." };
  const body = new FormData();
  body.set("file", file, file.name || "peciatka");
  try {
    await api(`/organizations/${membership.organization_id}/stamp`, { method: "PUT", body });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath("/settings/organization");
  return { ok: true, message: "Pečiatka bola uložená. Môžete ju pridať na vystavené faktúry." };
}

export async function deleteStamp(): Promise<FormState> {
  const { membership } = await getActiveMembership();
  try {
    await api(`/organizations/${membership.organization_id}/stamp`, { method: "DELETE" });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath("/settings/organization");
  return { ok: true, message: "Pečiatka bola odstránená." };
}
