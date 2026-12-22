import "server-only";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can, canAny } from "@/lib/permissions";
import type { Employee } from "@/lib/types-workforce";
import type { Page, Project } from "@/lib/types";
import type { Option, Vehicle } from "@/lib/types-fleet";

/** Firma + kontrola prístupu k časti vozového parku (skutočné oprávnenie vždy overí API a databáza). */
export async function fleetAccess(...permissions: string[]) {
  const { membership } = await getActiveMembership();
  if (permissions.length && !canAny(membership, ...permissions)) notFound();
  return { membership, orgId: membership.organization_id, manage: can(membership, "fleet.manage") };
}
export async function projectOptions(orgId: string): Promise<Option[]> {
  const r = await api<Page<Project>>(`/organizations/${orgId}/projects`, { query: { limit: "200" } });
  return r.items.filter((p) => p.status !== "archived").map((p) => ({ id: p.id, label: `${p.project_number} · ${p.name}` }));
}
export async function employeeOptions(orgId: string, allowed: boolean): Promise<Option[]> {
  if (!allowed) return [];
  const r = await api<Employee[] | { items: Employee[] }>(`/organizations/${orgId}/employees`);
  return (Array.isArray(r) ? r : r.items).filter((e) => e.is_active).map((e) => ({ id: e.id, label: `${e.last_name} ${e.first_name}` }));
}
export async function vehicleOptions(orgId: string, own = false): Promise<Option[]> {
  const r = await api<Vehicle[]>(`/organizations/${orgId}/fleet/vehicles`, { query: { own: own ? "true" : undefined } });
  return r.map((v) => ({ id: v.id, label: `${v.code} · ${v.name}${v.plate ? ` (${v.plate})` : ""}` }));
}
export const DATE = /^\d{4}-\d{2}-\d{2}$/;
/** Obdobie z adresy; predvolene posledných 30 dní. */
export function period(sp: Record<string, string | undefined>, days = 30) {
  const iso = (d: Date) => new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Bratislava" }).format(d);
  const to = DATE.test(sp.to ?? "") ? sp.to! : iso(new Date());
  const from = DATE.test(sp.from ?? "") ? sp.from! : iso(new Date(new Date(to).getTime() - (days - 1) * 86_400_000));
  return { from, to };
}
