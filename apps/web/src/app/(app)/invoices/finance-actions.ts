"use server";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { api, toFormState, type FormState } from "@/lib/api";
import type { InvoiceDetail } from "@/lib/types-finance";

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
function refresh(invoiceId: string, projectId?: string) {
  revalidatePath(`/invoices/${invoiceId}`);
  revalidatePath("/invoices");
  if (projectId) revalidatePath(`/projects/${projectId}`, "layout");
}

export async function createInvoice(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  const direction = text(fd, "direction") ?? "received";
  let inv: InvoiceDetail;
  try {
    inv = await api<InvoiceDetail>(`/projects/${projectId}/invoices`, {
      method: "POST",
      body: {
        direction, number: direction === "received" ? text(fd, "number") : undefined, partner_name: text(fd, "partner_name") ?? "",
        partner_ico: text(fd, "partner_ico"), partner_dic: text(fd, "partner_dic"), partner_ic_dph: text(fd, "partner_ic_dph")?.toUpperCase(),
        partner_address: text(fd, "partner_address"),
        issue_date: text(fd, "issue_date"), tax_point_date: text(fd, "tax_point_date"), due_date: text(fd, "due_date"),
        vat_mode: text(fd, "vat_mode") ?? "standard", variable_symbol: text(fd, "variable_symbol"), note: text(fd, "note"),
        ...(text(fd, "purchase_order_id") ? { purchase_order_id: id(fd, "purchase_order_id") } : {}),
      },
    });
  } catch (e) {
    return toFormState(e);
  }
  redirect(`/invoices/${inv.id}`);
}

export async function addInvoiceLine(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const invoiceId = id(fd, "invoice_id");
  try {
    await api(`/invoices/${invoiceId}/lines`, {
      method: "POST",
      body: {
        description: text(fd, "description") ?? "", quantity: num(fd, "quantity") ?? "", unit: text(fd, "unit") ?? "ks",
        unit_price: num(fd, "unit_price") ?? "", vat_rate: text(fd, "vat_rate") ?? "23", budget_code: text(fd, "budget_code"),
        cost_type: text(fd, "cost_type") ?? "material",
      },
    });
  } catch (e) {
    return toFormState(e);
  }
  refresh(invoiceId);
  return { ok: true, message: "Riadok bol pridaný." };
}

export async function deleteInvoiceLine(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const invoiceId = id(fd, "invoice_id");
  try {
    await api(`/invoice-lines/${id(fd, "line_id")}`, { method: "DELETE" });
  } catch (e) {
    return toFormState(e);
  }
  refresh(invoiceId);
  return { ok: true };
}

export async function approveInvoice(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const invoiceId = id(fd, "invoice_id");
  try {
    await api(`/invoices/${invoiceId}/approve`, { method: "POST", body: { version: Number(fd.get("version")) } });
  } catch (e) {
    return toFormState(e);
  }
  refresh(invoiceId, id(fd, "project_id"));
  return { ok: true, message: "Faktúra bola schválená." };
}

export async function cancelInvoice(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const invoiceId = id(fd, "invoice_id");
  try {
    await api(`/invoices/${invoiceId}/cancel`, { method: "POST", body: { reason: text(fd, "reason") ?? "" } });
  } catch (e) {
    return toFormState(e);
  }
  refresh(invoiceId, id(fd, "project_id"));
  return { ok: true, message: "Faktúra bola stornovaná." };
}

export async function updateInvoiceAddress(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const invoiceId = id(fd, "invoice_id");
  try {
    await api(`/invoices/${invoiceId}`, { method: "PATCH", body: { version: Number(fd.get("version")), partner_address: text(fd, "partner_address") ?? "" } });
  } catch (e) {
    return toFormState(e);
  }
  refresh(invoiceId);
  return { ok: true, message: "Adresa bola uložená." };
}

export async function markInvoice(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const invoiceId = id(fd, "invoice_id");
  try {
    await api(`/invoices/${invoiceId}/marks`, { method: "POST", body: { signature: text(fd, "signature"), use_stamp: fd.get("use_stamp") === "on" } });
  } catch (e) {
    return toFormState(e);
  }
  refresh(invoiceId);
  return { ok: true, message: "Pečiatka a podpis sú na faktúre." };
}

export async function unmarkInvoice(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const invoiceId = id(fd, "invoice_id");
  try {
    await api(`/invoices/${invoiceId}/marks`, { method: "DELETE" });
  } catch (e) {
    return toFormState(e);
  }
  refresh(invoiceId);
  return { ok: true };
}

export async function deleteInvoice(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const invoiceId = id(fd, "invoice_id");
  const projectId = id(fd, "project_id");
  try {
    await api(`/invoices/${invoiceId}`, { method: "DELETE" });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath("/invoices");
  redirect(`/projects/${projectId}/invoices`);
}

export async function addPayment(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const invoiceId = id(fd, "invoice_id");
  try {
    await api(`/invoices/${invoiceId}/payments`, {
      method: "POST",
      body: { paid_on: text(fd, "paid_on"), amount: num(fd, "amount") ?? "", method: text(fd, "method") ?? "bank", note: text(fd, "note") },
    });
  } catch (e) {
    return toFormState(e);
  }
  refresh(invoiceId);
  return { ok: true, message: "Úhrada bola zapísaná." };
}

export async function deletePayment(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const invoiceId = id(fd, "invoice_id");
  try {
    await api(`/payments/${id(fd, "payment_id")}`, { method: "DELETE" });
  } catch (e) {
    return toFormState(e);
  }
  refresh(invoiceId);
  return { ok: true };
}
