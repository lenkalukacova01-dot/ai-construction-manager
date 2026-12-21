"use server";
import { revalidatePath } from "next/cache";
import { api, toFormState, type FormState } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";

const UUID_RE = /^[0-9a-f-]{36}$/;

export async function revokeSession(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const id = String(fd.get("id") ?? "");
  if (!UUID_RE.test(id)) return { ok: false, message: "Neplatné zariadenie." };
  try {
    await api(`/me/sessions/${id}`, { method: "DELETE" });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath("/settings/security");
  return { ok: true, message: "Zariadenie bolo odhlásené." };
}

export async function updateOrgSecurity(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const { membership } = await getActiveMembership();
  const audit = Number(fd.get("audit_retention_months"));
  const ai = Number(fd.get("ai_history_months"));
  const errors: Record<string, string> = {};
  if (!Number.isInteger(audit) || audit < 24 || audit > 120) errors.audit_retention_months = "Zadajte 24 až 120 mesiacov.";
  if (!Number.isInteger(ai) || ai < 1 || ai > 60) errors.ai_history_months = "Zadajte 1 až 60 mesiacov.";
  if (Object.keys(errors).length) return { ok: false, errors };
  try {
    await api(`/organizations/${membership.organization_id}/security`, {
      method: "PATCH",
      body: { mfa_required_for_all: fd.get("mfa_required_for_all") === "on", audit_retention_months: audit, ai_history_months: ai,
        auto_index_documents: fd.get("auto_index_documents") === "on" },
    });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath("/settings/organization");
  return { ok: true, message: "Zabezpečenie firmy bolo uložené." };
}
