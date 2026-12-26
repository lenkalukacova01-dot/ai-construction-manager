import type { Metadata } from "next";
import Link from "next/link";
import { api } from "@/lib/api";
import { formatNumber } from "@/lib/i18n";
import { can } from "@/lib/permissions";
import { CATEGORY, TECH, TECH_TONE, type Vehicle } from "@/lib/types-fleet";
import { Table, Td } from "@/components/data-table";
import { Badge, Card, EmptyState } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { employeeOptions, fleetAccess, projectOptions } from "../data";
import { FInput, FSelect, Filters } from "../filters";
import { VehicleForm } from "../forms";
import { ExportLink } from "@/components/export-link";

export const metadata: Metadata = { title: "Vozidlá a stroje" };

export default async function VehiclesPage({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const { membership, orgId, manage } = await fleetAccess("fleet.read.all", "fleet.read.assigned");
  const sp = await searchParams;
  const [vehicles, projects, employees] = await Promise.all([
    api<Vehicle[]>(`/organizations/${orgId}/fleet/vehicles`, { query: { q: sp.q, category: sp.category, project_id: sp.project, include_inactive: sp.inactive === "1" ? "true" : undefined } }),
    projectOptions(orgId), employeeOptions(orgId, manage && can(membership, "employees.read")),
  ]);
  return (
    <>
      <Filters><FInput name="q" label="Hľadať" defaultValue={sp.q} placeholder="číslo, názov, EČV" /><FSelect name="category" label="Kategória" value={sp.category} options={CATEGORY} all="všetky" />
        <FSelect name="project" label="Stavba" value={sp.project} options={projects} all="všetky" /><FSelect name="inactive" label="Vyradené" value={sp.inactive} options={{ "1": "zobraziť aj vyradené" }} all="skryť" /></Filters>
      <Card title={`Vozidlá a stroje (${vehicles.length})`} actions={<ExportLink href="/exports/lists/fleet">Vozidlá, tankovania, náklady a servis v Exceli</ExportLink>}>
        {vehicles.length === 0 ? <EmptyState title="Nič sa nenašlo" text={manage ? "Pridajte vozidlo formulárom nižšie." : undefined} /> : (
          <Table head={["Číslo", "Názov", "!Kategória", "Vodič", "!Stavba", ">Stav km", ">Mth", "!Stav"]} min={820} title={1}>
            {vehicles.map((v) => (
              <tr key={v.id} className={v.is_active ? undefined : "opacity-50"}>
                <Td className="font-mono text-xs">{v.code}</Td><Td><Link href={`/fleet/${v.id}`} className="font-semibold text-accent-700 hover:underline">{v.name}</Link><span className="block text-xs text-slate-500">{[v.plate, v.manufacturer, v.model].filter(Boolean).join(" · ")}</span></Td>
                <Td>{CATEGORY[v.category]}</Td><Td>{v.driver_name ?? "—"}</Td><Td>{v.project_number ? `${v.project_number} · ${v.project_name}` : "—"}</Td>
                <Td r>{formatNumber(v.odometer_km, 0)}</Td><Td r>{formatNumber(v.engine_hours, 0)}</Td><Td>{v.is_active ? <Badge tone={TECH_TONE[v.tech_state]}>{TECH[v.tech_state]}</Badge> : <Badge>Vyradené</Badge>}</Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      {manage && <ActionCard title="Nové vozidlo alebo stroj" className="mt-6"><VehicleForm employees={employees} /></ActionCard>}
    </>
  );
}
