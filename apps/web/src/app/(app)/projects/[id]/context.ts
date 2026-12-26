import "server-only";
import { cache } from "react";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import { PROJECT_PAGES, type ProjectPage } from "@/lib/project-nav";
import type { Membership, Project, ProjectMember } from "@/lib/types";

export type ProjectAccess = {
  project: Project;
  team: ProjectMember[];
  membership: Membership;
  meId: string;
  assigned: boolean;
  /** Zobrazenie v UI; skutočné oprávnenie vždy overí API a databáza (RLS). */
  may: (base: string) => boolean;
  /** Podstránky stavby, ktoré používateľ smie vidieť. */
  pages: ProjectPage[];
};

/** Načíta projekt a pomocníka na oprávnenia v rozsahu projektu (.all alebo .assigned + pridelenie). */
export const loadProject = cache(async (id: string): Promise<ProjectAccess> => {
  if (!/^[0-9a-f-]{36}$/.test(id)) notFound();
  const { me, membership } = await getActiveMembership();
  let project: Project;
  try {
    project = await api<Project>(`/projects/${id}`);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
  const team = await api<ProjectMember[]>(`/projects/${id}/members`);
  const assigned = team.some((m) => m.user_id === me.id);
  const may = (base: string) => can(membership, `${base}.all`) || (can(membership, `${base}.assigned`) && assigned);
  const own = (base: string) => can(membership, base) && assigned;
  const visible: Record<ProjectPage, boolean> = {
    budget: may("budget.read"), costs: may("cost.read"), logistics: may("cost.read"), invoices: may("invoice.read"), orders: may("purchase.read"),
    changes: may("change.read"), economics: may("controlling.read"), forecast: may("schedule.read") || may("controlling.read"),
    schedule: may("schedule.read"), "what-if": may("schedule.read"), diary: may("diary.read"), tasks: may("tasks.read") || own("tasks.own"),
    attendance: may("attendance.read") || own("attendance.read.own"), documents: may("document.read"), bim: may("document.read"),
    passport: may("passport.read"), portal: may("diary.share"), quality: may("quality.read"),
    safety: may("safety.read") || may("safety.report") || may("safety.manage"),
  };
  const pages = (Object.keys(PROJECT_PAGES) as ProjectPage[]).filter((p) => visible[p]);
  return { project, team, membership, meId: me.id, assigned, may, pages };
});
