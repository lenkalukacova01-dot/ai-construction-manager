"use server";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { api, toFormState, type FormState } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import type { ChangeDetail } from "@/lib/types-changes";

const UUID = /^[0-9a-f-]{36}$/;
function id(fd: FormData, key: string): string {
  const v = String(fd.get(key) ?? "");
  if (!UUID.test(v)) throw new Error("Neplatný identifikátor.");
  return v;
}
function text(fd: FormData, key: string): string | null {
  const v = String(fd.get(key) ?? "").trim();
  return v === "" ? null : v;
}
/** Desatinné číslo ako reťazec (slovenská čiarka, medzery, znamienko mínus). */
function num(fd: FormData, key: string): string | null {
  const raw = String(fd.get(key) ?? "").replace(/[\s\u00a0]/g, "").replace("−", "-").replace(",", ".");
  return raw === "" ? null : raw;
}
function int(fd: FormData, key: string): number {
  const n = Number(String(fd.get(key) ?? "0").trim() || "0");
  return Number.isFinite(n) ? Math.trunc(n) : 0;
}
async function run(call: () => Promise<unknown>, message: string): Promise<FormState> {
  try {
    await call();
  } catch (err) {
    return toFormState(err);
  }
  revalidatePath("/", "layout");
  return { ok: true, message };
}
function header(fd: FormData) {
  return {
    title: text(fd, "title") ?? "", reason: text(fd, "reason") ?? "client_request", description: text(fd, "description"),
    client_reference: text(fd, "client_reference"), days_extension: int(fd, "days_extension"),
  };
}

export async function createChange(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const pid = id(fd, "project_id");
  let co: ChangeDetail;
  try {
    co = await api<ChangeDetail>(`/projects/${pid}/changes`, { method: "POST", body: header(fd) });
  } catch (e) {
    return toFormState(e);
  }
  redirect(`/projects/${pid}/changes/${co.id}`);
}

export async function updateChange(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/change-orders/${id(fd, "co_id")}`, { method: "PATCH", body: { ...header(fd), version: Number(fd.get("version")) } }),
    "Zmenový list bol uložený.");
}

export async function addChangeLine(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const sign = fd.get("kind") === "less" ? -1 : 1;
  const qty = num(fd, "quantity");
  const quantity = qty === null ? null : sign < 0 && !qty.startsWith("-") ? `-${qty}` : qty;
  return run(() => api(`/change-orders/${id(fd, "co_id")}/lines`, {
    method: "POST",
    body: { description: text(fd, "description") ?? "", unit: text(fd, "unit") ?? "", quantity, unit_price: num(fd, "unit_price"), unit_cost: num(fd, "unit_cost"),
      budget_code: text(fd, "budget_code") },
  }), "Položka bola pridaná.");
}

export async function deleteChangeLine(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/change-order-lines/${id(fd, "line_id")}`, { method: "DELETE" }), "Položka bola odstránená.");
}

export async function deleteChange(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const pid = id(fd, "project_id");
  try {
    await api(`/change-orders/${id(fd, "co_id")}`, { method: "DELETE" });
  } catch (e) {
    return toFormState(e);
  }
  redirect(`/projects/${pid}/changes`);
}

export async function changeStep(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const step = String(fd.get("step"));
  const coId = id(fd, "co_id");
  const version = Number(fd.get("version"));
  const messages: Record<string, string> = {
    submit: "Zmenový list bol odoslaný na schválenie.", approve: "Krok bol schválený.", reject: "Zmenový list bol vrátený na prepracovanie.",
    cancel: "Zmenový list bol stornovaný.",
  };
  if (!(step in messages)) return { ok: false, message: "Neznámy krok." };
  const call = () => {
    switch (step) {
      case "submit": return api(`/change-orders/${coId}/submit`, { method: "POST", body: { version } });
      case "approve": return api(`/change-orders/${coId}/decide`, { method: "POST", body: { approve: true, comment: text(fd, "reason"), version } });
      case "reject": return api(`/change-orders/${coId}/decide`, { method: "POST", body: { approve: false, comment: text(fd, "reason"), version } });
      default: return api(`/change-orders/${coId}/cancel`, { method: "POST", body: { reason: text(fd, "reason") ?? "", version } });
    }
  };
  return run(call, messages[step]);
}

export async function saveWorkflow(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const { membership } = await getActiveMembership();
  const roles = fd.getAll("step_role").map(String);
  const labels = fd.getAll("step_label").map(String);
  const steps = roles.map((r, i) => ({ role_code: r, label: labels[i]?.trim() || null })).filter((s) => s.role_code);
  if (steps.length === 0) return { ok: false, message: "Pridajte aspoň jeden krok." };
  const body = { name: text(fd, "name") ?? "", min_amount: num(fd, "min_amount") ?? "0", steps, version: fd.get("version") ? Number(fd.get("version")) : null };
  const wid = text(fd, "workflow_id");
  return run(() => wid
    ? api(`/workflows/${id(fd, "workflow_id")}`, { method: "PUT", body })
    : api(`/organizations/${membership.organization_id}/workflows`, { method: "POST", body }), "Postup bol uložený.");
}

export async function toggleWorkflow(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/workflows/${id(fd, "workflow_id")}/active`, { method: "POST", body: { is_active: fd.get("active") === "1" } }),
    "Postup bol zmenený.");
}
