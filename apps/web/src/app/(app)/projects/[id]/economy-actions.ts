"use server";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { api, ApiError, toFormState, type FormState } from "@/lib/api";
import type { Budget, BudgetItem, Cost, DocumentVersion } from "@/lib/types-economy";

const UUID = /^[0-9a-f-]{36}$/;
function id(fd: FormData, key: string): string {
  const v = String(fd.get(key) ?? "");
  if (!UUID.test(v)) throw new Error("Neplatný identifikátor.");
  return v;
}
/** Slovenský zápis čísla (medzery, desatinná čiarka) -> reťazec pre API. Čísla sa nikdy neprevádzajú na float. */
function num(fd: FormData, key: string): string | undefined {
  const raw = String(fd.get(key) ?? "").replace(/[\s\u00a0]/g, "").replace(",", ".");
  return raw === "" ? undefined : raw;
}
function text(fd: FormData, key: string): string | undefined {
  const v = String(fd.get(key) ?? "").trim();
  return v === "" ? undefined : v;
}

// ------------------------------------------------------------------ rozpočet
export async function createBudget(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  let b: Budget;
  try {
    const copy = String(fd.get("copy_from_id") ?? "");
    b = await api<Budget>(`/projects/${projectId}/budgets`, {
      method: "POST", body: { name: text(fd, "name") ?? "", ...(UUID.test(copy) ? { copy_from_id: copy } : {}) },
    });
  } catch (e) {
    return toFormState(e);
  }
  redirect(`/projects/${projectId}/budget/${b.id}`);
}

export async function approveBudget(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  const budgetId = id(fd, "budget_id");
  try {
    await api(`/budgets/${budgetId}/approve`, { method: "POST", body: { version: Number(fd.get("version")) } });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath(`/projects/${projectId}`, "layout");
  return { ok: true, message: "Rozpočet bol schválený a je platný." };
}

export async function deleteBudget(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  try {
    await api(`/budgets/${id(fd, "budget_id")}`, { method: "DELETE" });
  } catch (e) {
    return toFormState(e);
  }
  redirect(`/projects/${projectId}/budget`);
}

export async function addBudgetItem(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  const budgetId = id(fd, "budget_id");
  try {
    await api<BudgetItem>(`/budgets/${budgetId}/items`, {
      method: "POST",
      body: {
        code: text(fd, "code") ?? "", name: text(fd, "name") ?? "", unit: text(fd, "unit") ?? "",
        quantity: num(fd, "quantity") ?? "", unit_cost: num(fd, "unit_cost") ?? "0", unit_price: num(fd, "unit_price") ?? "0",
        cost_type: text(fd, "cost_type") ?? "other", section: text(fd, "section"),
      },
    });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath(`/projects/${projectId}/budget/${budgetId}`);
  return { ok: true, message: "Položka bola pridaná." };
}

export async function deleteBudgetItem(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  const budgetId = id(fd, "budget_id");
  try {
    await api(`/budget-items/${id(fd, "item_id")}`, { method: "DELETE" });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath(`/projects/${projectId}/budget/${budgetId}`);
  return { ok: true };
}

export async function importBudgetItems(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  const budgetId = id(fd, "budget_id");
  const file = fd.get("file");
  if (!(file instanceof File) || file.size === 0) return { ok: false, message: "Vyberte súbor CSV alebo XLSX." };
  if (file.size > 5 * 1024 * 1024) return { ok: false, message: "Súbor je väčší ako 5 MB." };
  const body = new FormData();
  body.set("file", file, file.name);
  const mode = fd.get("mode") === "replace" ? "replace" : "append";
  let res: { imported: number };
  try {
    res = await api<{ imported: number }>(`/budgets/${budgetId}/import`, { method: "POST", body, query: { mode } });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath(`/projects/${projectId}/budget/${budgetId}`);
  return { ok: true, message: `Importovaných položiek: ${res.imported}.` };
}

// ------------------------------------------------------------------ náklady
export async function createCost(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  try {
    await api<Cost>(`/projects/${projectId}/costs`, {
      method: "POST",
      body: {
        entry_date: text(fd, "entry_date") ?? "", cost_type: text(fd, "cost_type") ?? "", amount: num(fd, "amount") ?? "",
        description: text(fd, "description") ?? "", budget_code: text(fd, "budget_code"),
        supplier_name: text(fd, "supplier_name"), document_number: text(fd, "document_number"),
      },
    });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath(`/projects/${projectId}`, "layout");
  return { ok: true, message: "Náklad bol zapísaný." };
}

export async function setCostArchived(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  try {
    await api<Cost>(`/costs/${id(fd, "cost_id")}`, {
      method: "PATCH", body: { archived: fd.get("archived") === "true", version: Number(fd.get("version")) },
    });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath(`/projects/${projectId}`, "layout");
  return { ok: true };
}

// ------------------------------------------------------------------ dokumenty
export type UploadTicket = {
  document_id: string; version_id: string; version_no: number; upload_url: string; method: string;
  headers: Record<string, string>; expires_in: number;
};

export async function startDocumentUpload(input: {
  projectId: string; documentId?: string; title?: string; category: string; fileName: string; mimeType: string;
  size: number; changeNote?: string;
}): Promise<{ ok: true; ticket: UploadTicket } | { ok: false; message: string }> {
  if (!UUID.test(input.projectId) || (input.documentId && !UUID.test(input.documentId))) return { ok: false, message: "Neplatný projekt." };
  try {
    const ticket = await api<UploadTicket>(`/projects/${input.projectId}/documents/uploads`, {
      method: "POST",
      body: {
        document_id: input.documentId ?? null, title: input.title || null, category: input.category,
        file_name: input.fileName, mime_type: input.mimeType || "application/octet-stream", size_bytes: input.size,
        change_note: input.changeNote || null,
      },
    });
    return { ok: true, ticket };
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.fieldErrors[0]?.message ?? e.message };
    throw e;
  }
}

export async function completeDocumentUpload(projectId: string, versionId: string): Promise<{ ok: boolean; message?: string }> {
  if (!UUID.test(projectId) || !UUID.test(versionId)) return { ok: false, message: "Neplatná verzia." };
  try {
    await api<DocumentVersion>(`/document-versions/${versionId}/complete`, { method: "POST" });
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.message };
    throw e;
  }
  revalidatePath(`/projects/${projectId}/documents`, "layout");
  return { ok: true };
}

export async function setDocumentArchived(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  try {
    await api(`/documents/${id(fd, "document_id")}`, {
      method: "PATCH", body: { archived: fd.get("archived") === "true", version: Number(fd.get("version")) },
    });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath(`/projects/${projectId}/documents`, "layout");
  return { ok: true, message: "Dokument bol archivovaný." };
}
