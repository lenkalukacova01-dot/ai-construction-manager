"use server";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { api, toFormState, type FormState } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import type { Project, ProjectMember } from "@/lib/types";

const TEXT = ["project_number", "name", "client_name", "investor_name", "site_address", "building_type", "description",
  "start_date", "end_date", "project_manager_id", "site_manager_id", "foreman_id", "status"] as const;

function readProject(fd: FormData, includeEmpty: boolean) {
  const body: Record<string, string | null> = {};
  for (const k of TEXT) {
    if (!fd.has(k)) continue;
    const v = String(fd.get(k) ?? "").trim();
    if (v !== "") body[k] = v;
    else if (includeEmpty && !["project_number", "name", "status"].includes(k)) body[k] = null;
  }
  if (fd.has("contract_value")) {
    const raw = String(fd.get("contract_value") ?? "").replace(/\s/g, "").replace(",", ".");
    if (raw !== "") body.contract_value = raw;
    else if (includeEmpty) body.contract_value = null;
  }
  return body;
}

export async function createProject(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const { membership } = await getActiveMembership();
  let project: Project;
  try {
    project = await api<Project>(`/organizations/${membership.organization_id}/projects`, { method: "POST", body: readProject(fd, false) });
  } catch (e) {
    return toFormState(e);
  }
  redirect(`/projects/${project.id}`);
}

export async function updateProject(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const id = String(fd.get("id"));
  try {
    await api<Project>(`/projects/${id}`, { method: "PATCH", body: { ...readProject(fd, true), version: Number(fd.get("version")) } });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath(`/projects/${id}`);
  return { ok: true, message: "Zmeny boli uložené." };
}

export async function addProjectMember(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const id = String(fd.get("project_id"));
  try {
    await api<ProjectMember>(`/projects/${id}/members`, {
      method: "POST",
      body: { user_id: String(fd.get("user_id") ?? ""), project_role: String(fd.get("project_role") || "member") },
    });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath(`/projects/${id}`);
  return { ok: true, message: "Používateľ bol priradený k stavbe." };
}
