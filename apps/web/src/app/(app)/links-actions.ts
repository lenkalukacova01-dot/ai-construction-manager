"use server";
import { redirect } from "next/navigation";
import { api, toFormState, type FormState } from "@/lib/api";
import { id, num, run, text } from "@/lib/form-data";
import { getActiveMembership } from "@/lib/session";
import type { CalendarLink, ChangeLinks, ImportResult, Statement } from "@/lib/types-links";
import type { OrderDetail } from "@/lib/types-procurement";
import type { Suggestion } from "@/lib/types-stock";

/** Návrh nákupu -> návrh objednávky u jedného dodávateľa. Názvy, jednotky a ceny sa berú zo servera, z formulára iba výber a množstvo. */
export async function orderFromSuggestions(_: FormState | undefined, fd: FormData): Promise<FormState> {
  let order: OrderDetail;
  try {
    const { membership } = await getActiveMembership();
    const supplier = id(fd, "supplier_id");
    const project = text(fd, "project_id");
    if (!project) return { ok: false, message: "Vyberte stavbu.", errors: { project_id: "Vyberte stavbu." } };
    const picked = new Set(fd.getAll("material_id").map(String));
    const rows = (await api<Suggestion[]>(`/organizations/${membership.organization_id}/stock/suggestions`))
      .filter((s) => s.supplier_id === supplier && picked.has(s.material_id));
    if (rows.length === 0) return { ok: false, message: "Označte aspoň jednu položku." };
    order = await api<OrderDetail>(`/projects/${id(fd, "project_id")}/purchase-orders`, {
      method: "POST",
      body: {
        supplier_id: supplier, title: "Doplnenie skladu", delivery_date: text(fd, "delivery_date"),
        lines: rows.map((s) => ({
          material_id: s.material_id, description: s.name, unit: s.unit, quantity: num(fd, `qty_${s.material_id}`) ?? s.suggested, unit_price: s.unit_price ?? "0",
        })),
      },
    });
  } catch (e) {
    return toFormState(e);
  }
  redirect(`/orders/${order.id}`);
}

export async function changeToSchedule(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api<ChangeLinks>(`/change-orders/${id(fd, "co_id")}/schedule`, {
    method: "POST", body: { start_date: text(fd, "start_date"), end_date: text(fd, "end_date") },
  }), "Zmena je v harmonograme.");
}

export async function changeToInvoice(_: FormState | undefined, fd: FormData): Promise<FormState> {
  let links: ChangeLinks;
  try {
    links = await api<ChangeLinks>(`/change-orders/${id(fd, "co_id")}/invoice`, { method: "POST", body: { vat_rate: Number(text(fd, "vat_rate") ?? "23") } });
  } catch (e) {
    return toFormState(e);
  }
  redirect(`/invoices/${links.invoice?.id}`);
}

export type StatementState = FormState & { statement?: Statement };
export async function readStatement(_: StatementState | undefined, fd: FormData): Promise<StatementState> {
  const file = fd.get("file");
  if (!(file instanceof File) || file.size === 0) return { ok: false, message: "Vyberte súbor s výpisom." };
  if (file.size > 4 * 1024 * 1024) return { ok: false, message: "Výpis je väčší ako 4 MB. Stiahnite ho za kratšie obdobie." };
  const { membership } = await getActiveMembership();
  const body = new FormData();
  body.set("file", file);
  try {
    return { ok: true, statement: await api<Statement>(`/organizations/${membership.organization_id}/bank-statement`, { method: "POST", body }) };
  } catch (e) {
    return toFormState(e);
  }
}

export type SaveState = FormState & { result?: ImportResult };
export async function savePayments(rows: { ref: string; invoice_id: string; paid_on: string; amount: string; note: string | null }[]): Promise<SaveState> {
  const { membership } = await getActiveMembership();
  let result: ImportResult | undefined;
  const state = await run(async () => {
    result = await api<ImportResult>(`/organizations/${membership.organization_id}/bank-statement/payments`, { method: "POST", body: { rows } });
  }, "Úhrady sú zapísané.");
  return { ...state, result };
}

export type CalendarState = FormState & { token?: string };
export async function createCalendarLink(_: CalendarState | undefined, fd: FormData): Promise<CalendarState> {
  try {
    const link = await api<CalendarLink>(`/projects/${id(fd, "project_id")}/schedule/calendar-link`, { method: "POST" });
    return { ok: true, token: link.token ?? undefined };
  } catch (e) {
    return toFormState(e);
  }
}
export async function deleteCalendarLink(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/projects/${id(fd, "project_id")}/schedule/calendar-link`, { method: "DELETE" }), "Odber je zrušený.");
}
