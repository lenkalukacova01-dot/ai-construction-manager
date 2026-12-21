"use server";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { api, ApiError, toFormState, type FormState } from "@/lib/api";
import type { IncidentDetail, InspectionDetail, IssueDetail, UploadTicket } from "@/lib/types-quality";

const UUID = /^[0-9a-f-]{36}$/;
function id(fd: FormData, key: string): string {
  const v = String(fd.get(key) ?? "");
  if (!UUID.test(v)) throw new Error("Neplatný identifikátor.");
  return v;
}
function optId(fd: FormData, key: string): string | null {
  const v = String(fd.get(key) ?? "");
  return UUID.test(v) ? v : null;
}
function text(fd: FormData, key: string): string | null {
  const v = String(fd.get(key) ?? "").trim();
  return v === "" ? null : v;
}
function lines(fd: FormData, key: string): string[] {
  return String(fd.get(key) ?? "").split(/\r?\n/).map((x) => x.trim()).filter(Boolean);
}
function version(fd: FormData): number {
  return Number(fd.get("version"));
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

// ------------------------------------------------------------ šablóny
export async function createTemplate(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/organizations/${id(fd, "org_id")}/quality/templates`, {
    method: "POST", body: { name: text(fd, "name") ?? "", kind: text(fd, "kind") ?? "other", items: lines(fd, "items") },
  }), "Šablóna bola uložená.");
}

export async function updateTemplate(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/quality-templates/${id(fd, "template_id")}`, {
    method: "PATCH", body: { name: text(fd, "name"), kind: text(fd, "kind"), items: lines(fd, "items"), version: version(fd) },
  }), "Šablóna bola upravená.");
}

export async function archiveTemplate(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const archived = fd.get("archived") === "true";
  return run(() => api(`/quality-templates/${id(fd, "template_id")}`, { method: "PATCH", body: { archived, version: version(fd) } }),
    archived ? "Šablóna bola archivovaná." : "Šablóna bola obnovená.");
}

// ------------------------------------------------------------ kontroly
export async function createInspection(_: FormState | undefined, fd: FormData): Promise<FormState> {
  let ins: InspectionDetail;
  try {
    ins = await api<InspectionDetail>(`/projects/${id(fd, "project_id")}/inspections`, {
      method: "POST",
      body: {
        kind: text(fd, "kind") ?? "other", title: text(fd, "title") ?? "", inspection_date: text(fd, "inspection_date"),
        location: text(fd, "location"), participants: text(fd, "participants"), note: text(fd, "note"),
        template_id: optId(fd, "template_id"), items: lines(fd, "items"),
      },
    });
  } catch (e) {
    return toFormState(e);
  }
  redirect(`/quality/inspections/${ins.id}`);
}

export async function updateInspection(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/inspections/${id(fd, "inspection_id")}`, {
    method: "PATCH",
    body: {
      title: text(fd, "title"), inspection_date: text(fd, "inspection_date"), location: text(fd, "location"),
      participants: text(fd, "participants"), note: text(fd, "note"), version: version(fd),
    },
  }), "Kontrola bola uložená.");
}

export async function deleteInspection(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const project = id(fd, "project_id");
  try {
    await api(`/inspections/${id(fd, "inspection_id")}`, { method: "DELETE" });
  } catch (e) {
    return toFormState(e);
  }
  redirect(`/projects/${project}/quality`);
}

export async function addItem(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/inspections/${id(fd, "inspection_id")}/items`, { method: "POST", body: { text: text(fd, "text") ?? "" } }),
    "Položka bola pridaná.");
}

export async function evaluateItem(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const result = text(fd, "result");
  if (result && !["ok", "nok", "na"].includes(result)) return { ok: false, message: "Neplatný výsledok." };
  const body: Record<string, unknown> = { result, version: version(fd) };
  if (fd.has("note")) body.note = text(fd, "note");
  return run(() => api(`/inspection-items/${id(fd, "item_id")}`, { method: "PATCH", body }), "Uložené.");
}

export async function deleteItem(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/inspection-items/${id(fd, "item_id")}`, { method: "DELETE" }), "Položka bola odstránená.");
}

export async function completeInspection(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/inspections/${id(fd, "inspection_id")}/complete`, { method: "POST", query: { version: String(version(fd)) } }),
    "Kontrola bola uzavretá.");
}

// ------------------------------------------------------------ nedostatky
function issueBody(fd: FormData) {
  return {
    title: text(fd, "title"), description: text(fd, "description"), location: text(fd, "location"), severity: text(fd, "severity"),
    corrective_action: text(fd, "corrective_action"), responsible_user_id: optId(fd, "responsible_user_id"),
    responsible_supplier_id: optId(fd, "responsible_supplier_id"), due_date: text(fd, "due_date"),
  };
}

export async function createIssue(_: FormState | undefined, fd: FormData): Promise<FormState> {
  let iss: IssueDetail;
  try {
    iss = await api<IssueDetail>(`/projects/${id(fd, "project_id")}/issues`, {
      method: "POST", body: { ...issueBody(fd), category: text(fd, "category") ?? "quality" },
    });
  } catch (e) {
    return toFormState(e);
  }
  redirect(`/quality/issues/${iss.id}`);
}

export async function updateIssue(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/issues/${id(fd, "issue_id")}`, { method: "PATCH", body: { ...issueBody(fd), version: version(fd) } }),
    "Nedostatok bol upravený.");
}

export async function issueStep(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const step = String(fd.get("step"));
  const issue = id(fd, "issue_id");
  const v = version(fd);
  switch (step) {
    case "resolve":
      return run(() => api(`/issues/${issue}/resolve`, { method: "POST", body: { note: text(fd, "note") ?? "", version: v } }),
        "Odstránenie bolo nahlásené na overenie.");
    case "accept":
      return run(() => api(`/issues/${issue}/verify`, { method: "POST", body: { accept: true, version: v } }), "Odstránenie bolo overené.");
    case "reject":
      return run(() => api(`/issues/${issue}/verify`, { method: "POST", body: { accept: false, reason: text(fd, "reason"), version: v } }),
        "Nedostatok bol vrátený na dopracovanie.");
    case "cancel":
      return run(() => api(`/issues/${issue}/cancel`, { method: "POST", body: { reason: text(fd, "reason") ?? "", version: v } }),
        "Nedostatok bol zrušený.");
    default:
      return { ok: false, message: "Neznámy krok." };
  }
}

// ------------------------------------------------------------ BOZP
export async function createTraining(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const employees = fd.getAll("employee_ids").map(String).filter((v) => UUID.test(v));
  if (employees.length === 0) return { ok: false, message: "Vyberte aspoň jedného účastníka.", errors: { employee_ids: "Vyberte účastníkov." } };
  return run(() => api(`/projects/${id(fd, "project_id")}/safety-trainings`, {
    method: "POST",
    body: {
      training_date: text(fd, "training_date"), topic: text(fd, "topic") ?? "", trainer: text(fd, "trainer") ?? "",
      valid_until: text(fd, "valid_until"), note: text(fd, "note"), employee_ids: employees,
    },
  }), "Školenie bolo zapísané. Účastníkom pribudol personálny doklad.");
}

/** Miestny čas z formulára (datetime-local) prevedie na ISO s časovou zónou Bratislavy. */
function localToIso(v: string | null): string | null {
  if (!v) return null;
  const d = new Date(v);
  if (Number.isNaN(d.getTime())) return null;
  const tz = new Intl.DateTimeFormat("en-US", { timeZone: "Europe/Bratislava", timeZoneName: "longOffset" }).formatToParts(d)
    .find((p) => p.type === "timeZoneName")?.value.replace("GMT", "") || "+00:00";
  return `${v.length === 16 ? v + ":00" : v}${tz === "" ? "+00:00" : tz}`;
}

export async function createIncident(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const kind = text(fd, "kind") ?? "other";
  let inc: IncidentDetail;
  try {
    inc = await api<IncidentDetail>(`/projects/${id(fd, "project_id")}/safety-incidents`, {
      method: "POST",
      body: {
        kind, occurred_at: localToIso(text(fd, "occurred_at")), location: text(fd, "location"), description: text(fd, "description") ?? "",
        severity: text(fd, "severity") ?? "medium", immediate_action: text(fd, "immediate_action"),
        injured_employee_id: kind === "injury" ? optId(fd, "injured_employee_id") : null,
        injury_description: kind === "injury" ? text(fd, "injury_description") : null,
      },
    });
  } catch (e) {
    return toFormState(e);
  }
  redirect(`/quality/incidents/${inc.id}`);
}

export async function updateIncident(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/safety-incidents/${id(fd, "incident_id")}`, {
    method: "PATCH",
    body: {
      location: text(fd, "location"), description: text(fd, "description"), severity: text(fd, "severity"),
      immediate_action: text(fd, "immediate_action"), version: version(fd),
    },
  }), "Záznam bol upravený.");
}

export async function closeIncident(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/safety-incidents/${id(fd, "incident_id")}/close`, {
    method: "POST", body: { measure: text(fd, "measure") ?? "", version: version(fd) },
  }), "Záznam bol uzavretý.");
}

// ------------------------------------------------------------ prílohy
export async function startQualityUpload(target: "issue" | "incident", targetId: string, fileName: string, mimeType: string, size: number):
  Promise<{ ok: true; ticket: UploadTicket } | { ok: false; message: string }> {
  if (!UUID.test(targetId)) return { ok: false, message: "Neplatný záznam." };
  const path = target === "issue" ? `/issues/${targetId}/attachments` : `/safety-incidents/${targetId}/attachments`;
  try {
    const ticket = await api<UploadTicket>(path, {
      method: "POST", body: { file_name: fileName, mime_type: mimeType || "application/octet-stream", size_bytes: size },
    });
    return { ok: true, ticket };
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.fieldErrors[0]?.message ?? e.message };
    throw e;
  }
}

export async function completeQualityUpload(fileId: string): Promise<{ ok: boolean; message?: string }> {
  if (!UUID.test(fileId)) return { ok: false, message: "Neplatný súbor." };
  try {
    await api(`/quality-attachments/${fileId}/complete`, { method: "POST" });
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.message };
    throw e;
  }
  revalidatePath("/", "layout");
  return { ok: true };
}
