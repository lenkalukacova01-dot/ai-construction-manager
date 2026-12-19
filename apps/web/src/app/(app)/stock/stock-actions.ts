"use server";
import { revalidatePath } from "next/cache";
import { api, toFormState, type FormState } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";

const UUID = /^[0-9a-f-]{36}$/;
function id(fd: FormData, key: string): string {
  const v = String(fd.get(key) ?? "");
  if (!UUID.test(v)) throw new Error("Neplatný identifikátor.");
  return v;
}
/** Slovenský zápis čísla -> reťazec pre API (nikdy float). */
function num(fd: FormData, key: string): string | undefined {
  const raw = String(fd.get(key) ?? "").replace(/[\s\u00a0]/g, "").replace(",", ".");
  return raw === "" ? undefined : raw;
}
function text(fd: FormData, key: string): string | undefined {
  const v = String(fd.get(key) ?? "").trim();
  return v === "" ? undefined : v;
}
async function run(fn: () => Promise<unknown>, message: string): Promise<FormState> {
  try {
    await fn();
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath("/stock");
  return { ok: true, message };
}

export async function createWarehouse(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const { membership } = await getActiveMembership();
  return run(() => api(`/organizations/${membership.organization_id}/warehouses`, {
    method: "POST", body: { code: text(fd, "code") ?? "", name: text(fd, "name") ?? "", address: text(fd, "address") },
  }), "Sklad bol založený.");
}

export async function createMaterial(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const { membership } = await getActiveMembership();
  return run(() => api(`/organizations/${membership.organization_id}/materials`, {
    method: "POST",
    body: { code: text(fd, "code") ?? "", name: text(fd, "name") ?? "", unit: text(fd, "unit") ?? "",
      cost_type: text(fd, "cost_type") ?? "material", min_quantity: num(fd, "min_quantity") ?? "0" },
  }), "Materiál bol pridaný do katalógu.");
}

export async function receiveStock(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/warehouses/${id(fd, "warehouse_id")}/receipts`, {
    method: "POST",
    body: { material_id: id(fd, "material_id"), quantity: num(fd, "quantity") ?? "", unit_price: num(fd, "unit_price") ?? "",
      movement_date: text(fd, "movement_date"), supplier_name: text(fd, "supplier_name"), document_number: text(fd, "document_number"),
      note: text(fd, "note") },
  }), "Príjem bol zapísaný.");
}

export async function issueStock(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  const r = await run(() => api(`/warehouses/${id(fd, "warehouse_id")}/issues`, {
    method: "POST",
    body: { material_id: id(fd, "material_id"), quantity: num(fd, "quantity") ?? "", project_id: projectId,
      budget_code: text(fd, "budget_code"), movement_date: text(fd, "movement_date"), note: text(fd, "note") },
  }), "Výdaj bol zapísaný a náklad sa premietol do stavby.");
  if (r.ok) revalidatePath(`/projects/${projectId}`, "layout");
  return r;
}

export async function adjustStock(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/warehouses/${id(fd, "warehouse_id")}/adjustments`, {
    method: "POST",
    body: { material_id: id(fd, "material_id"), counted_quantity: num(fd, "counted_quantity") ?? "", unit_price: num(fd, "unit_price"),
      movement_date: text(fd, "movement_date"), note: text(fd, "note") ?? "" },
  }), "Inventúrny rozdiel bol zapísaný.");
}

export async function reverseMovement(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/stock-movements/${id(fd, "movement_id")}/reverse`, {
    method: "POST", body: { reason: text(fd, "reason") ?? "" },
  }), "Pohyb bol stornovaný.");
}
