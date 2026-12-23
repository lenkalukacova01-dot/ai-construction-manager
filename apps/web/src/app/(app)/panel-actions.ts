"use server";
import { api, toFormState, type FormState } from "@/lib/api";
import type { PinShare } from "@/lib/types-panel";
import { bool, UUID, id, localDateTime, num, run, text } from "@/lib/form-data";

const P = "/attendance/panel";
type PinValue = { employee_id: string; pin: string };
export async function correctEvent(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const action = text(fd, "action"), kind = text(fd, "kind");
  const body: Record<string, unknown> = { action, reason: text(fd, "reason") ?? "" };
  if (action === "add") {
    Object.assign(body, { employee_id: id(fd, "employee_id"), project_id: id(fd, "project_id"), kind, occurred_at: localDateTime(fd, "occurred_at") });
    if (kind === "transfer") body.to_project_id = text(fd, "to_project_id");
  } else {
    body.event_id = id(fd, "event_id");
    if (action === "move") body.occurred_at = localDateTime(fd, "occurred_at");
  }
  return run(() => api(`${P}/corrections`, { method: "POST", body }), "Oprava je zapísaná a hodiny sú prepočítané.");
}
export async function recalculateShift(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`${P}/shifts/${id(fd, "shift_id")}/recalculate`, { method: "POST" }), "Smena je prepočítaná.");
}
export async function resolveSyncIssue(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`${P}/sync-issues/${id(fd, "issue_id")}/resolve`, { method: "POST" }), "Záznam je vybavený.");
}
export async function createTransfer(_: FormState | undefined, fd: FormData): Promise<FormState> {
  let status = "";
  return run(async () => {
    status = (await api<{ status: string }>(`/organizations/${id(fd, "org_id")}${P}/transfers`, {
      method: "POST", body: { employee_id: id(fd, "employee_id"), to_project_id: id(fd, "to_project_id"), starts_on: text(fd, "starts_on"), ends_on: text(fd, "ends_on"), reason: text(fd, "reason") },
    })).status;
  }, () => (status === "approved" ? "Pracovník je preložený." : "Žiadosť čaká na vedúceho cieľovej stavby."));
}
export async function decideTransfer(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const approve = fd.get("approve") === "true";
  return run(() => api(`${P}/transfers/${id(fd, "transfer_id")}/decide`, { method: "POST", body: { approve, reason: text(fd, "reason") } }),
    approve ? "Preloženie je schválené." : "Preloženie je zamietnuté.");
}
export type SecretState = FormState & { secret?: string };
/** Kód aj PIN sa zobrazia iba raz, v odpovedi na túto akciu. */
async function secret(call: () => Promise<string>, message: string): Promise<SecretState> {
  let value = "";
  const state = await run(async () => { value = await call(); }, message);
  return state.ok ? { ...state, secret: value } : state;
}
export async function addTablet(_: SecretState | undefined, fd: FormData): Promise<SecretState> {
  return secret(async () => (await api<{ code: string }>(`/organizations/${id(fd, "org_id")}${P}/devices`, {
    method: "POST", body: { project_id: id(fd, "project_id"), name: text(fd, "name") ?? "" },
  })).code, "Tablet je pridaný. Kód platí 15 minút a dá sa použiť raz.");
}
export async function newTabletCode(_: SecretState | undefined, fd: FormData): Promise<SecretState> {
  return secret(async () => (await api<{ code: string }>(`${P}/devices/${id(fd, "device_id")}/code`, { method: "POST" })).code,
    "Kód platí 15 minút a dá sa použiť raz.");
}
export async function updateTablet(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`${P}/devices/${id(fd, "device_id")}`, {
    method: "PATCH", body: fd.get("revoke") === "true" ? { revoke: true } : { name: text(fd, "name"), project_id: id(fd, "project_id") },
  }), "Tablet je upravený.");
}
export async function issuePin(_: SecretState | undefined, fd: FormData): Promise<SecretState> {
  return secret(async () => (await api<{ pin: string }>(`/employees/${id(fd, "employee_id")}/attendance-pin`, { method: "POST" })).pin,
    "Povedzte ho pracovníkovi osobne.");
}
/** Hodnota alebo správa o chybe; na akcie volané priamo z tlačidla. */
async function attempt<T>(call: () => Promise<T>): Promise<{ data?: T; message?: string }> {
  try {
    return { data: await call() };
  } catch (e) {
    return { message: toFormState(e).message };
  }
}
export async function revealPin(employeeId: string) {
  if (!UUID.test(employeeId)) return { message: "Neplatný pracovník." };
  return attempt(async () => [await api<PinValue>(`/employees/${employeeId}/attendance-pin/reveal`, { method: "POST" })]);
}
export async function revealAllPins(orgId: string) {
  if (!UUID.test(orgId)) return { message: "Neplatná firma." };
  return attempt(() => api<PinValue[]>(`/organizations/${orgId}${P}/pins/reveal`, { method: "POST" }));
}
export async function issueMissingPins(_: FormState | undefined, fd: FormData): Promise<FormState> {
  let n = 0;
  return run(async () => { n = (await api<{ issued: number }>(`/organizations/${id(fd, "org_id")}${P}/pins/issue-missing`, { method: "POST" })).issued; }, () => `Vydané PIN kódy: ${n}.`);
}
export type ShareState = FormState & { share?: PinShare; channel?: string };
export async function sharePin(_: ShareState | undefined, fd: FormData): Promise<ShareState> {
  let share: PinShare | undefined;
  const channel = text(fd, "channel") ?? "";
  const state = await run(async () => {
    share = await api<PinShare>(`/employees/${id(fd, "employee_id")}/attendance-pin/share`, { method: "POST", body: { channel, to: text(fd, "to") ?? "" } });
  }, "");
  return { ...state, share, channel };
}
export async function deletePhotos(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const ids = fd.getAll("ids").map(String).filter((v) => UUID.test(v));
  if (ids.length === 0) return { ok: false, message: "Označte aspoň jednu fotku." };
  let r = { deleted: 0, failed: 0 };
  const state = await run(async () => {
    r = await api<typeof r>(`/organizations/${id(fd, "org_id")}${P}/photos/delete`, { method: "POST", body: { event_ids: ids } });
  }, () => `Zmazané fotky: ${r.deleted}. Záznamy dochádzky ostali.`);
  return state.ok && r.failed ? { ok: false, message: `Zmazané fotky: ${r.deleted}. Úložisko nezmazalo ${r.failed}, skúste to znova.` } : state;
}
export async function savePanelSettings(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/organizations/${id(fd, "org_id")}${P}/settings`, {
    method: "PUT", body: {
      photo_enabled: bool(fd, "photo_enabled"), photo_on_transfer: bool(fd, "photo_on_transfer"), photo_confirm: bool(fd, "photo_confirm"),
      photo_retention_days: Number(num(fd, "photo_retention_days") ?? 90), photo_purpose: text(fd, "photo_purpose"), photo_legal_basis: text(fd, "photo_legal_basis"),
      privacy_notice: text(fd, "privacy_notice"), rounding_minutes: Number(num(fd, "rounding_minutes") ?? 0), auto_break_minutes: Number(num(fd, "auto_break_minutes") ?? 0),
      auto_break_after_hours: num(fd, "auto_break_after_hours") ?? "6", overtime_after_hours: num(fd, "overtime_after_hours"),
      max_shift_hours: Number(num(fd, "max_shift_hours") ?? 16), roster_scope: text(fd, "roster_scope") ?? "all",
    },
  }), "Nastavenie je uložené.");
}
