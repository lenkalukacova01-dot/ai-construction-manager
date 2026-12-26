import { cardTable, Rows } from "@/components/data-table";
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import { formatMoney } from "@/lib/i18n";
import type { Member } from "@/lib/types";
import { EMPLOYMENT_LABEL, type Employee } from "@/lib/types-workforce";
import { DOC_TYPE_LABEL, type EmployeeDocument } from "@/lib/types-hr";
import Link from "next/link";
import { formatDate } from "@/lib/i18n";
import { Badge, Card, EmptyState, PageHeader } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { ActionButton } from "@/components/action-button";
import { setEmployeeActive } from "../attendance-actions";
import { EmployeeForm, RateForm } from "./employee-forms";
import { ExportLink } from "@/components/export-link";

export const metadata: Metadata = { title: "Zamestnanci" };

export default async function EmployeesPage({ searchParams }: { searchParams: Promise<{ inactive?: string }> }) {
  const { membership: m } = await getActiveMembership();
  if (!can(m, "employees.read")) notFound();
  const org = m.organization_id;
  const showInactive = (await searchParams).inactive === "1";
  const manage = can(m, "employees.manage");
  const rates = can(m, "employees.rates.read");
  const employees = await api<Employee[]>(`/organizations/${org}/employees`, { query: { include_inactive: showInactive ? "true" : undefined } });
  const members = manage && can(m, "users.read") ? await api<Member[]>(`/organizations/${org}/members`) : [];
  const linked = new Set(employees.map((e) => e.user_id).filter(Boolean));
  const users = members.filter((x) => x.status === "active" && !linked.has(x.user_id))
    .map((x) => ({ id: x.user_id, label: `${x.full_name || x.email} · ${x.role_name}` }))
    .filter((u, i, a) => a.findIndex((v) => v.id === u.id) === i);
  const expiring = can(m, "hr.documents.read") ? await api<EmployeeDocument[]>(`/organizations/${org}/hr/expiring`) : [];
  const missingRate = rates ? employees.filter((e) => e.is_active && !e.hourly_cost).length : 0;

  return (
    <>
      <PageHeader title="Zamestnanci" subtitle="Pracovníci, ktorým sa zapisujú hodiny na stavbách" actions={<ExportLink href="/exports/lists/employees" />} />
      {expiring.length > 0 && (
        <div className="mb-6">
          <Card title={`Doklady s končiacou platnosťou (${expiring.length})`}>
            <ul className="divide-y divide-slate-100 text-sm">
              {expiring.map((d) => (
                <li key={d.id} className="flex flex-wrap items-center justify-between gap-2 py-1.5">
                  <Link href={`/employees/${d.employee_id}`} className="text-accent-700 hover:underline">{d.employee_name} · {d.title}</Link>
                  <span className="text-slate-500">{DOC_TYPE_LABEL[d.doc_type]}</span>
                  <Badge tone={d.expiry === "expired" ? "crit" : "warn"}>⚠ {d.expiry === "expired" ? "Neplatný od" : "Platí do"} {formatDate(d.valid_until)}</Badge>
                </li>
              ))}
            </ul>
          </Card>
        </div>
      )}
      <div className="grid gap-6 xl:grid-cols-3">
        <Card title={`Zoznam (${employees.length})`} className={manage ? "xl:col-span-2" : "xl:col-span-3"}
          actions={<a className="text-sm text-accent-700 hover:underline" href={showInactive ? "?" : "?inactive=1"}>{showInactive ? "Skryť neaktívnych" : "Zobraziť aj neaktívnych"}</a>}>
          {missingRate > 0 && <p className="mb-3 text-sm text-warn-600">Bez hodinovej sadzby: {missingRate}. Ich hodiny nebude možné schváliť, kým sadzbu nenastavíte.</p>}
          {employees.length === 0 ? <EmptyState title="Zatiaľ žiadni zamestnanci" text={manage ? "Pridajte pracovníkov vo formulári." : undefined} /> : (
            <div className="overflow-x-auto">
              <table {...cardTable("w-full min-w-[640px] text-sm", "Meno", "Osobné č.", "!Pozícia", "Vzťah", ...(rates ? ["Sadzba €/h"] : []), ...(manage ? [""] : []))}>
                <thead><tr className="text-left text-xs uppercase text-slate-500">
                  <th className="py-2 pr-3">Meno</th><th className="py-2 pr-3">Osobné č.</th><th className="py-2 pr-3">Pozícia</th>
                  <th className="py-2 pr-3">Vzťah</th>{rates && <th className="py-2 pr-3">Sadzba €/h</th>}{manage && <th />}
                </tr></thead>
                <Rows className="divide-y divide-slate-100">
                  {employees.map((e) => (
                    <tr key={e.id} className={e.is_active ? undefined : "text-slate-400"}>
                      <td className="py-2 pr-3 font-medium"><Link href={`/employees/${e.id}`} className="text-accent-700 hover:underline">{e.last_name} {e.first_name}</Link>
                        {e.user_id && <> <Badge tone="info">má účet</Badge></>}{!e.is_active && <> <Badge>neaktívny</Badge></>}</td>
                      <td className="py-2 pr-3">{e.personal_number ?? "—"}</td>
                      <td className="py-2 pr-3">{e.position ?? "—"}</td>
                      <td className="py-2 pr-3">{EMPLOYMENT_LABEL[e.employment_type]}</td>
                      {rates && <td className="py-1 pr-3">{manage ? <RateForm employeeId={e.id} current={e.hourly_cost} /> : formatMoney(e.hourly_cost)}</td>}
                      {manage && <td className="py-1">
                        <ActionButton action={setEmployeeActive} variant="ghost" pendingText="…"
                          confirm={e.is_active ? "Deaktivovať pracovníka? Nové hodiny mu už nebude možné zapísať." : undefined}
                          fields={{ employee_id: e.id, version: e.version, active: String(!e.is_active) }}>
                          {e.is_active ? "Deaktivovať" : "Aktivovať"}
                        </ActionButton>
                      </td>}
                    </tr>
                  ))}
                </Rows>
              </table>
            </div>
          )}
        </Card>
        {manage && <ActionCard title="Nový zamestnanec"><EmployeeForm orgId={org} users={users} /></ActionCard>}
      </div>
    </>
  );
}
