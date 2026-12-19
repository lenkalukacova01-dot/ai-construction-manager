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
