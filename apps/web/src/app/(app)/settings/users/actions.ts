"use server";
import { revalidatePath } from "next/cache";
import { api, toFormState, type FormState } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import type { InvitationCreatedResponse } from "./types";

export async function inviteUser(_: FormState | undefined, fd: FormData): Promise<FormState & { acceptUrl?: string; inviteId?: string }> {
  const { membership } = await getActiveMembership();
  try {
    const res = await api<InvitationCreatedResponse>(`/organizations/${membership.organization_id}/invitations`, {
      method: "POST",
      body: { email: String(fd.get("email") ?? "").trim(), role_id: String(fd.get("role_id") ?? "") },
    });
    revalidatePath("/settings/users");
    return { ok: true, message: `Pozvánka pre ${res.email} bola vytvorená. Pošlite ju hneď, odkaz sa neskôr už nezobrazí.`, acceptUrl: res.accept_url, inviteId: res.id };
  } catch (e) {
    return toFormState(e);
  }
}

export async function revokeInvitation(fd: FormData) {
  const { membership } = await getActiveMembership();
  await api(`/organizations/${membership.organization_id}/invitations/${String(fd.get("id"))}/revoke`, { method: "POST" });
  revalidatePath("/settings/users");
}

export async function updateMember(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const { membership } = await getActiveMembership();
  const body: Record<string, unknown> = { version: Number(fd.get("version")) };
  const status = String(fd.get("status") ?? "");
  const roleId = String(fd.get("role_id") ?? "");
  const reason = String(fd.get("status_reason") ?? "").trim();
  if (status) body.status = status;
  if (roleId) body.role_id = roleId;
  if (reason) body.status_reason = reason;
  try {
    await api(`/organizations/${membership.organization_id}/members/${String(fd.get("membership_id"))}`, { method: "PATCH", body });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath("/settings/users");
  return { ok: true, message: "Uložené." };
}
