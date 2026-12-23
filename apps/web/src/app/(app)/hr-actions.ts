"use server";
import { revalidatePath } from "next/cache";
import { api, ApiError, toFormState, type FormState } from "@/lib/api";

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
function num(fd: FormData, key: string): string | null {
  const raw = String(fd.get(key) ?? "").replace(/[\s\u00a0%]/g, "").replace(",", ".");
  return raw === "" ? null : raw;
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

export async function saveCard(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const version = String(fd.get("version") ?? "");
  const fraction = num(fd, "work_fraction_pct");
  return run(() => api(`/employees/${id(fd, "employee_id")}/card`, {
    method: "PUT",
    body: {
      department: text(fd, "department"), supervisor_id: text(fd, "supervisor_id"), hire_date: text(fd, "hire_date"),
      termination_date: text(fd, "termination_date"), employment_status: text(fd, "employment_status") ?? "active",
      contract_type: text(fd, "contract_type"),
      // Úväzok sa zadáva v percentách (100 % = plný), API ho dostane ako podiel 0–1 presne cez reťazec.
      work_fraction: fraction === null ? "1" : (Number(fraction) / 100).toFixed(3),
      weekly_hours: num(fd, "weekly_hours"), work_schedule: text(fd, "work_schedule"), qualification: text(fd, "qualification"),
      phone: text(fd, "phone"), email: text(fd, "email"), emergency_contact: text(fd, "emergency_contact"), note: text(fd, "note"),
      ...(version ? { version: Number(version) } : {}),
    },
  }), "Personálna karta bola uložená.");
}

export async function addDocument(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/employees/${id(fd, "employee_id")}/documents`, {
    method: "POST",
    body: {
      doc_type: text(fd, "doc_type") ?? "other", title: text(fd, "title") ?? "", doc_number: text(fd, "doc_number"),
      issuer: text(fd, "issuer"), issued_on: text(fd, "issued_on"), valid_until: text(fd, "valid_until"), note: text(fd, "note"),
    },
  }), "Doklad bol pridaný.");
}

export async function archiveDocument(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/employee-documents/${id(fd, "document_id")}`, {
    method: "PATCH", body: { archived: fd.get("archived") === "true", version: Number(fd.get("version")) },
  }), "Doklad bol upravený.");
}

export async function saveBalance(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/employees/${id(fd, "employee_id")}/leave-balance`, {
    method: "PUT",
    body: { year: Number(fd.get("year")), entitlement_days: num(fd, "entitlement_days") ?? "", carried_over_days: num(fd, "carried_over_days") ?? "0" },
  }), "Nárok na dovolenku bol uložený.");
}

export async function requestLeave(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const half = fd.get("half_day") === "on";
  const from = text(fd, "date_from");
  const employee = text(fd, "employee_id");
  return run(() => api(`/organizations/${id(fd, "org_id")}/leave-requests`, {
    method: "POST",
    body: {
      leave_type: text(fd, "leave_type") ?? "vacation", date_from: from, date_to: half ? from : text(fd, "date_to"), half_day: half,
      note: text(fd, "note"), ...(employee ? { employee_id: id(fd, "employee_id") } : {}),
    },
  }), "Žiadosť bola odoslaná na schválenie.");
}

export async function cancelLeave(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/leave-requests/${id(fd, "leave_id")}/cancel`, { method: "POST", body: { version: Number(fd.get("version")) } }),
    "Žiadosť bola zrušená.");
}

export async function decideLeave(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const approve = fd.get("approve") === "true";
  return run(() => api(`/leave-requests/${id(fd, "leave_id")}/decide`, {
    method: "POST", body: { approve, reason: text(fd, "reason") },
  }), approve ? "Neprítomnosť bola schválená." : "Žiadosť bola zamietnutá.");
}

export async function askLeave(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/leave-requests/${id(fd, "leave_id")}/question`, { method: "POST", body: { question: text(fd, "reason") ?? "" } }),
    "Otázka bola odoslaná, žiadosť ďalej čaká.");
}
export async function answerLeave(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/leave-requests/${id(fd, "leave_id")}/answer`, { method: "POST", body: { answer: text(fd, "answer") ?? "" } }),
    "Odpoveď bola odoslaná.");
}

export async function saveHrSettings(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/organizations/${id(fd, "org_id")}/hr/settings`, {
    method: "PUT", body: { expiry_warning_days: Number(fd.get("expiry_warning_days")) },
  }), "Nastavenie bolo uložené.");
}

export async function addHoliday(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/organizations/${id(fd, "org_id")}/holidays`, {
    method: "POST", body: { day: text(fd, "day"), name: text(fd, "name") ?? "" },
  }), "Sviatok bol pridaný.");
}

export async function deleteHoliday(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/holidays/${id(fd, "holiday_id")}`, { method: "DELETE" }), "Sviatok bol odstránený.");
}

export async function suggestHolidays(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/organizations/${id(fd, "org_id")}/holidays/suggest`, { method: "POST", query: { year: String(fd.get("year")) } }),
    "Štátne sviatky boli doplnené. Skontrolujte ich, prosím, podľa aktuálneho zákona.");
}

// ------------------------------------------------------------ skeny dokladov
export type FileTicket = { file_id: string; upload_url: string; method: string; headers: Record<string, string>; expires_in: number };

export async function startHrFileUpload(documentId: string, fileName: string, mimeType: string, size: number):
  Promise<{ ok: true; ticket: FileTicket } | { ok: false; message: string }> {
  if (!UUID.test(documentId)) return { ok: false, message: "Neplatný doklad." };
  try {
    const ticket = await api<FileTicket>(`/employee-documents/${documentId}/files`, {
      method: "POST", body: { file_name: fileName, mime_type: mimeType || "application/octet-stream", size_bytes: size },
    });
    return { ok: true, ticket };
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.fieldErrors[0]?.message ?? e.message };
    throw e;
  }
}

export async function completeHrFileUpload(fileId: string): Promise<{ ok: boolean; message?: string }> {
  if (!UUID.test(fileId)) return { ok: false, message: "Neplatný súbor." };
  try {
    await api(`/employee-document-files/${fileId}/complete`, { method: "POST" });
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.message };
    throw e;
  }
  revalidatePath("/", "layout");
  return { ok: true };
}

export async function archiveHrFile(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/employee-document-files/${id(fd, "file_id")}/archive`, { method: "POST", body: { version: Number(fd.get("version")) } }),
    "Sken bol odstránený.");
}

export async function saveNotificationPrefs(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/organizations/${id(fd, "org_id")}/notification-prefs`, {
    method: "PUT",
    body: { email_leave: fd.get("email_leave") === "on", email_hr_expiry: fd.get("email_hr_expiry") === "on", email_purchase: fd.get("email_purchase") === "on",
      email_quality: fd.get("email_quality") === "on", email_chat: fd.get("email_chat") === "on",
      email_tasks: fd.get("email_tasks") === "on", email_finance: fd.get("email_finance") === "on", email_sites: fd.get("email_sites") === "on", daily_digest: fd.get("daily_digest") === "on",
      push_enabled: fd.get("push_enabled") === "on" },
  }), "Nastavenia upozornení boli uložené.");
}
