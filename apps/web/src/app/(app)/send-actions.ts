"use server";
import { api, type FormState } from "@/lib/api";
import { bool, id, run, text, UUID } from "@/lib/form-data";
import type { SendKind, SendOptions, SendResult } from "@/lib/types-outbound";

const KINDS: SendKind[] = ["invoice", "purchase_order", "invitation", "diary_share", "change_order", "quality_issue", "project_report", "timesheet", "transfer", "portal_link"];
export type SendState = FormState & { result?: SendResult; channel?: string };

export async function loadSend(kind: SendKind, subjectId: string, period?: string): Promise<SendOptions | null> {
  if (!KINDS.includes(kind) || !UUID.test(subjectId)) return null;
  return api<SendOptions>(`/send/${kind}/${subjectId}`, { query: { period } }).catch(() => null);
}

export async function sendOut(_: SendState | undefined, fd: FormData): Promise<SendState> {
  const kind = KINDS.find((k) => k === fd.get("kind"));
  if (!kind) return { ok: false, message: "Neplatný druh dokumentu." };
  const channel = text(fd, "channel") ?? "";
  let result: SendResult | undefined;
  const state = await run(async () => {
    result = await api<SendResult>(`/send/${kind}/${id(fd, "subject_id")}`, {
      method: "POST",
      body: {
        channel, to: channel === "link" ? null : text(fd, "to"), name: text(fd, "name"), subject: channel === "email" ? text(fd, "subject") : null,
        message: text(fd, "message") ?? "", token: text(fd, "token"), period: text(fd, "period"), save_contact: bool(fd, "save_contact"),
      },
    });
  }, "");
  return { ...state, result, channel };
}

export async function addContact(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/organizations/${id(fd, "org_id")}/contacts`, { method: "POST", body: { project_id: text(fd, "project_id"), ...contact(fd) } }), "Kontakt je uložený.");
}
export async function updateContact(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/contacts/${id(fd, "contact_id")}`, { method: "PUT", body: { ...contact(fd), version: Number(fd.get("version")) } }), "Kontakt je uložený.");
}
export async function removeContact(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/contacts/${id(fd, "contact_id")}`, { method: "DELETE" }), "Kontakt je zmazaný.");
}
function contact(fd: FormData) {
  return { kind: text(fd, "kind") ?? "other", name: text(fd, "name") ?? "", company: text(fd, "company"), email: text(fd, "email"), phone: text(fd, "phone"), note: text(fd, "note") };
}
