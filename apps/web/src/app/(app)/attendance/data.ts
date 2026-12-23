import "server-only";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import type { Page, Project } from "@/lib/types";
import type { Employee } from "@/lib/types-workforce";
import type { Overview } from "@/lib/types-panel";
import { seesPanel } from "@/components/panel-nav";

/** Prístup a údaje spoločné pre stránky dochádzkového panela. */
export async function panelPage() {
  const { membership: m } = await getActiveMembership();
  if (!seesPanel(m)) notFound();
  const org = m.organization_id, base = `/organizations/${org}/attendance/panel`;
  return {
    m, org, base,
    projects: async () => (await api<Page<Project>>(`/organizations/${org}/projects`, { query: { limit: "200" } })).items
      .filter((p) => p.status !== "archived" && p.status !== "completed").map((p) => ({ id: p.id, label: `${p.project_number} · ${p.name}` })),
    employees: async () => (can(m, "employees.read") ? (await api<Employee[]>(`/organizations/${org}/employees`)).map((e) => ({ id: e.id, label: `${e.last_name} ${e.first_name}` })) : []),
    overview: (project?: string) => api<Overview>(`${base}/today`, { query: { project_id: project } }),
  };
}
export const navCounts = (o: Overview) => ({ shifts: o.attention, review: o.review + o.sync_issues, transfers: o.transfers });
export const uuid = (v: string | undefined) => (v && /^[0-9a-f-]{36}$/.test(v) ? v : undefined);
