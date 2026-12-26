"use server";
import { revalidatePath } from "next/cache";
import { api, toFormState, type FormState } from "@/lib/api";
import { LOGO_ANIMATIONS } from "@/lib/types";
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
  const picked = file instanceof File && file.size > 0 ? file : null;
  const animation = LOGO_ANIMATIONS.find((a) => a === fd.get("animation"));
  if (!picked && !membership.logo_path) return { ok: false, message: "Vyberte súbor s logom." };
  if (picked && !["image/png", "image/webp"].includes(picked.type)) return { ok: false, message: "Logo musí byť vo formáte PNG alebo WebP." };
  if (picked && picked.size > 2 * 1024 * 1024) return { ok: false, message: "Logo môže mať najviac 2 MB." };
  const path = `/organizations/${membership.organization_id}/logo`;
  try {
    if (picked) {
      const body = new FormData();
      body.set("file", picked, picked.name || "logo");
      await api(path, { method: "PUT", body });
    }
    if (animation) await api(path, { method: "PATCH", body: { animation } });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath("/", "layout");
  return { ok: true, message: picked ? "Logo bolo uložené. Zobrazí sa v hlavičke, pri prihlásení na tomto zariadení a v PDF reportoch." : "Animácia loga bola uložená." };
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
