import "server-only";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can, canAny } from "@/lib/permissions";
import type { Option } from "@/lib/types-fleet";
import type { StockLocation, Warehouse } from "@/lib/types-stock";

export type StockOptions = { people: { id: string; name: string }[]; projects: { id: string; project_number: string; name: string }[]; categories: string[]; manufacturers: string[] };

/** Firma a oprávnenia skladu (skutočné oprávnenie vždy overí API a databáza). */
export async function stockAccess(...permissions: string[]) {
  const { membership } = await getActiveMembership();
  if (!can(membership, "stock.read") || (permissions.length && !canAny(membership, ...permissions))) notFound();
  return { membership, orgId: membership.organization_id, manage: can(membership, "stock.manage"), approve: can(membership, "stock.approve") };
}
export const warehouses = (orgId: string) => api<Warehouse[]>(`/organizations/${orgId}/warehouses`);
export const locations = (orgId: string) => api<StockLocation[]>(`/organizations/${orgId}/stock/locations`);
export const stockOptions = (orgId: string) => api<StockOptions>(`/organizations/${orgId}/stock/options`);
export const whOptions = (rows: Warehouse[], custody = false): Option[] => rows.filter((w) => custody || w.kind !== "custody").map((w) => ({ id: w.id, label: `${w.code} · ${w.name}` }));
export const projOptions = (o: StockOptions): Option[] => o.projects.map((p) => ({ id: p.id, label: `${p.project_number} · ${p.name}` }));
export const peopleOptions = (o: StockOptions): Option[] => o.people.map((p) => ({ id: p.id, label: p.name }));
