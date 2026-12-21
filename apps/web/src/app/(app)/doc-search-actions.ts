"use server";
import { revalidatePath } from "next/cache";
import { api, toFormState, type FormState } from "@/lib/api";
import type { AskResult, IndexInfo, ProjectIndexResult } from "@/lib/types-search-server";

const UUID = /^[0-9a-f-]{36}$/;

export async function indexDocument(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const id = String(fd.get("document_id") ?? "");
  const ocr = String(fd.get("ocr") ?? "auto");
  if (!UUID.test(id)) return { ok: false, message: "Neplatný dokument." };
  if (!["auto", "local", "ai", "none"].includes(ocr)) return { ok: false, message: "Neplatný spôsob OCR." };
  let r: IndexInfo;
  try {
    r = await api<IndexInfo>(`/documents/${id}/text-index?ocr=${ocr}`, { method: "POST" });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath("/", "layout");
  if (r.status !== "ok") return { ok: false, message: r.message ?? "Text sa nepodarilo prečítať." };
  return { ok: true, message: "Text dokumentu bol prečítaný." };
}

export async function indexProject(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const id = String(fd.get("project_id") ?? "");
  if (!UUID.test(id)) return { ok: false, message: "Neplatná stavba." };
  let r: ProjectIndexResult;
  try {
    r = await api<ProjectIndexResult>(`/projects/${id}/documents/text-index`, { method: "POST" });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath("/", "layout");
  return { ok: true, message: `Prečítaných dokumentov: ${r.indexed.length}.${r.remaining ? ` Zostáva ${r.remaining} – kliknite znova.` : ""}` };
}

export type AskState = FormState & { result?: AskResult };

export async function askDocuments(_: AskState | undefined, fd: FormData): Promise<AskState> {
  const id = String(fd.get("project_id") ?? "");
  const question = String(fd.get("question") ?? "").trim();
  if (!UUID.test(id)) return { ok: false, message: "Neplatná stavba." };
  if (question.length < 3) return { ok: false, errors: { question: "Napíšte otázku (aspoň 3 znaky)." } };
  try {
    const result = await api<AskResult>(`/projects/${id}/documents/ask`, { method: "POST", body: { question } });
    return { ok: true, result };
  } catch (e) {
    return toFormState(e);
  }
}
