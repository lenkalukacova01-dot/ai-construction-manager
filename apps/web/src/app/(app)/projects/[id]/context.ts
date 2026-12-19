import "server-only";
import { cache } from "react";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import type { Membership, Project, ProjectMember } from "@/lib/types";

export type ProjectAccess = {
  project: Project;
  team: ProjectMember[];
  membership: Membership;
  meId: string;
  assigned: boolean;
  /** Zobrazenie v UI; skutočné oprávnenie vždy overí API a databáza (RLS). */
  may: (base: string) => boolean;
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
  return { project, team, membership, meId: me.id, assigned, may };
});
