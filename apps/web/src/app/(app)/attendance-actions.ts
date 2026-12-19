"use server";
import { revalidatePath } from "next/cache";
import { api, toFormState, type FormState } from "@/lib/api";

const UUID = /^[0-9a-f-]{36}$/;
function id(fd: FormData, key: string): string {
  const v = String(fd.get(key) ?? "");
  if (!UUID.test(v)) throw new Error("Neplatný identifikátor.");
  return v;
}
function text(fd: FormData, key: string): string | undefined {
  const v = String(fd.get(key) ?? "").trim();
  return v === "" ? undefined : v;
}
/** Hodiny a sumy ako reťazec (desatinná čiarka -> bodka), nikdy nie float. */
function num(fd: FormData, key: string): string | undefined {
  const raw = String(fd.get(key) ?? "").replace(/[\s\u00a0]/g, "").replace(",", ".");
  return raw === "" ? undefined : raw;
}
function done(message: string): FormState {
  revalidatePath("/", "layout");
  return { ok: true, message };
}

export async function logHours(_: FormState | undefined, fd: FormData): Promise<FormState> {
  try {
    await api(`/projects/${id(fd, "project_id")}/time-entries`, {
      method: "POST",
      body: {
        employee_id: id(fd, "employee_id"), work_date: text(fd, "work_date") ?? "", hours: num(fd, "hours") ?? "",
        work_type: text(fd, "work_type") ?? "regular", budget_code: text(fd, "budget_code"), note: text(fd, "note"),
      },
    });
  } catch (e) {
    return toFormState(e);
  }
  return done("Hodiny boli zapísané ako návrh. Nezabudnite ich odoslať na schválenie.");
}

/** Hromadná akcia nad označenými záznamami: odoslať, schváliť, zamietnuť, zmazať. */
export async function entriesAction(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const ids = fd.getAll("ids").map(String).filter((v) => UUID.test(v));
  const op = String(fd.get("op") ?? "");
  if (ids.length === 0) return { ok: false, message: "Označte aspoň jeden záznam." };
  try {
    if (op === "submit") {
      const r = await api<{ affected: number }>("/time-entries/submit", { method: "POST", body: { ids } });
      return done(r.affected ? `Na schválenie odoslaných záznamov: ${r.affected}.` : "Označené záznamy už boli odoslané.");
    }
    if (op === "approve" || op === "reject") {
      const r = await api<{ affected: number }>("/time-entries/decide", {
        method: "POST", body: { ids, approve: op === "approve", reason: op === "reject" ? text(fd, "reason") ?? "" : null },
      });
      return done(op === "approve" ? `Schválených záznamov: ${r.affected}. Náklady sa premietli do ekonomiky stavby.` : `Zamietnutých záznamov: ${r.affected}.`);
    }
    if (op === "delete") {
      for (const entry of ids) await api(`/time-entries/${entry}`, { method: "DELETE" });
      return done(`Zmazaných záznamov: ${ids.length}.`);
    }
  } catch (e) {
    revalidatePath("/", "layout");
    return toFormState(e);
  }
  return { ok: false, message: "Neznáma akcia." };
}

export async function reopenEntry(_: FormState | undefined, fd: FormData): Promise<FormState> {
  try {
    await api(`/time-entries/${id(fd, "entry_id")}/reopen`, { method: "POST" });
  } catch (e) {
    return toFormState(e);
  }
  return done("Hodiny boli vrátené na opravu a ich náklad stornovaný.");
}

export async function closeMonth(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const month = String(fd.get("month") ?? "");
  try {
    await api(`/organizations/${id(fd, "org_id")}/attendance/close`, { method: "POST", body: { month } });
  } catch (e) {
    return toFormState(e);
  }
  return done(`Mesiac ${month} je uzavretý. Hodiny v ňom už nie je možné meniť.`);
}

// ------------------------------------------------------------------ zamestnanci
export async function createEmployee(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const user = String(fd.get("user_id") ?? "");
  try {
    await api(`/organizations/${id(fd, "org_id")}/employees`, {
      method: "POST",
      body: {
        first_name: text(fd, "first_name") ?? "", last_name: text(fd, "last_name") ?? "",
        personal_number: text(fd, "personal_number"), position: text(fd, "position"),
        employment_type: text(fd, "employment_type") ?? "employee", ...(UUID.test(user) ? { user_id: user } : {}),
      },
    });
  } catch (e) {
    return toFormState(e);
  }
  return done("Zamestnanec bol pridaný.");
}

export async function setEmployeeActive(_: FormState | undefined, fd: FormData): Promise<FormState> {
  try {
    await api(`/employees/${id(fd, "employee_id")}`, {
      method: "PATCH", body: { is_active: fd.get("active") === "true", version: Number(fd.get("version")) },
    });
  } catch (e) {
    return toFormState(e);
  }
  return done("Zmena bola uložená.");
}

export async function setHourlyCost(_: FormState | undefined, fd: FormData): Promise<FormState> {
  try {
    await api(`/employees/${id(fd, "employee_id")}/hourly-cost`, { method: "PUT", body: { hourly_cost: num(fd, "hourly_cost") ?? "" } });
  } catch (e) {
    return toFormState(e);
  }
  return done("Hodinová sadzba bola uložená. Platí pre hodiny schválené od teraz.");
}
