import { cardTable, Rows } from "@/components/data-table";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can, canAny } from "@/lib/permissions";
import { formatNumber } from "@/lib/i18n";
import type { Employee } from "@/lib/types-workforce";
import type { AbsenceRow, Balance, LeaveRequest } from "@/lib/types-hr";
import { Card, EmptyState, PageHeader } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { LeaveForm } from "@/components/hr-forms";
import { LeaveList } from "@/components/leave-list";

export const metadata: Metadata = { title: "Dovolenky a neprítomnosti" };

const MONTHS = ["január", "február", "marec", "apríl", "máj", "jún", "júl", "august", "september", "október", "november", "december"];
const shift = (m: string, by: number) => {
  const d = new Date(Date.UTC(+m.slice(0, 4), +m.slice(5, 7) - 1 + by, 1));
  return d.toISOString().slice(0, 7);
};

export default async function LeavePage({ searchParams }: { searchParams: Promise<{ month?: string }> }) {
  const { membership: m } = await getActiveMembership();
  const requestOwn = can(m, "leave.request.own");
  const approve = canAny(m, "leave.approve.assigned", "leave.approve.all");
  const readTeam = approve || canAny(m, "leave.read.assigned", "leave.read.all");
  const hrAll = can(m, "leave.read.all");
  if (!requestOwn && !readTeam) notFound();
  const org = m.organization_id;
  const q = (await searchParams).month;
  const month = q && /^\d{4}-(0[1-9]|1[0-2])$/.test(q) ? q : new Date().toISOString().slice(0, 7);
  const year = new Date().getFullYear();

  const me = await api<Employee | null>(`/organizations/${org}/employees/me`);
  const [mine, balance, queue, overview, summary, employees] = await Promise.all([
    me ? api<LeaveRequest[]>(`/organizations/${org}/leave-requests`, { query: { scope: "mine" } }) : Promise.resolve([]),
    me ? api<Balance>(`/employees/${me.id}/leave-balance`, { query: { year: String(year) } }) : Promise.resolve(null),
    approve ? api<LeaveRequest[]>(`/organizations/${org}/leave-requests`, { query: { scope: "approve" } }) : Promise.resolve([]),
    readTeam ? api<LeaveRequest[]>(`/organizations/${org}/leave-requests`, { query: { month } }) : Promise.resolve([]),
    hrAll ? api<{ month: string; rows: AbsenceRow[] }>(`/organizations/${org}/leave/summary`, { query: { month } }) : Promise.resolve(null),
    can(m, "leave.approve.all") && can(m, "employees.read") ? api<Employee[]>(`/organizations/${org}/employees`) : Promise.resolve([]),
  ]);
  const visible = overview.filter((r) => r.status === "approved" || r.status === "pending");
  const monthLabel = `${MONTHS[+month.slice(5, 7) - 1]} ${month.slice(0, 4)}`;

  return (
    <>
      <PageHeader title="Dovolenky a neprítomnosti" subtitle="Žiadosti, schvaľovanie a prehľad kapacít tímu"
        actions={can(m, "hr.settings.manage") ? <Link href="/leave/settings" className="text-sm text-accent-700 hover:underline">Sviatky a nastavenia</Link> : undefined} />
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex flex-col gap-6 xl:col-span-2">
          {approve && (
            <Card title={`Na schválenie (${queue.length})`}>
              {queue.length === 0 ? <p className="text-sm text-slate-500">Žiadna žiadosť nečaká na vaše rozhodnutie.</p> : <LeaveList items={queue} />}
            </Card>
          )}
          {readTeam && (
            <Card title={`Neprítomnosti · ${monthLabel} (${visible.length})`} actions={
              <div className="flex gap-3 text-sm">
                <a className="text-accent-700 hover:underline" href={`?month=${shift(month, -1)}`}>← Predchádzajúci</a>
                <a className="text-accent-700 hover:underline" href={`?month=${shift(month, 1)}`}>Nasledujúci →</a>
              </div>}>
              {visible.length === 0 ? <EmptyState title="Nikto nechýba" text="V tomto mesiaci nie je schválená ani čakajúca neprítomnosť." /> : <LeaveList items={visible} />}
            </Card>
          )}
          {summary && (
            <Card title={`Podklady pre mzdy · ${monthLabel}`} actions={<a className="text-sm text-accent-700 hover:underline" href={`/leave/export?month=${month}`}>Stiahnuť CSV</a>}>
              {summary.rows.length === 0 ? <p className="text-sm text-slate-500">Žiadne schválené neprítomnosti v tomto mesiaci.</p> : (
                <div className="overflow-x-auto">
                  <table {...cardTable("w-full min-w-[640px] text-sm", "Zamestnanec", "+Dovolenka", "Lekár", "PN", "Neplatené", "Platené voľno", "Prekážky a iné", "+Spolu dní")}>
                    <thead><tr className="text-left text-xs text-slate-500">
                      <th className="py-2 pr-3">Zamestnanec</th><th className="py-2 pr-3 text-right">Dovolenka</th><th className="py-2 pr-3 text-right">Lekár</th>
                      <th className="py-2 pr-3 text-right">PN</th><th className="py-2 pr-3 text-right">Neplatené</th><th className="py-2 pr-3 text-right">Platené voľno</th>
                      <th className="py-2 pr-3 text-right">Prekážky a iné</th><th className="py-2 text-right">Spolu dní</th>
                    </tr></thead>
                    <Rows className="divide-y divide-slate-100 tabular-nums">
                      {summary.rows.map((r) => (
                        <tr key={r.employee_id}>
                          <td className="py-2 pr-3">{r.last_name} {r.first_name}{r.personal_number ? <span className="text-slate-400"> · {r.personal_number}</span> : null}</td>
                          {[r.vacation, r.doctor, r.sick, r.unpaid, r.paid_leave].map((v, i) => <td key={i} className="py-2 pr-3 text-right">{formatNumber(v, 1)}</td>)}
                          <td className="py-2 pr-3 text-right">{formatNumber(String(Number(r.obstacle) + Number(r.other)), 1)}</td>
                          <td className="py-2 text-right font-semibold">{formatNumber(r.total, 1)}</td>
                        </tr>
                      ))}
                    </Rows>
                  </table>
                  <p className="mt-2 text-xs text-slate-500">Počítajú sa pracovné dni bez víkendov a firemných sviatkov. Mzdu z podkladov vypočíta mzdová účtovníčka podľa platnej legislatívy.</p>
                </div>
              )}
            </Card>
          )}
          {me && (
            <Card title={`Moje žiadosti (${mine.length})`}>
              {mine.length === 0 ? <p className="text-sm text-slate-500">Zatiaľ ste nepodali žiadnu žiadosť.</p> : <LeaveList items={mine} showEmployee={false} />}
            </Card>
          )}
        </div>
        <div className="flex flex-col gap-6">
          {balance && (
            <Card title={`Moja dovolenka ${year}`}>
              {balance.entitlement_days === null ? <p className="text-sm text-slate-500">Nárok na tento rok zatiaľ nenastavilo HR. Čerpané: {formatNumber(balance.used_days, 1)} dní.</p> : (
                <dl className="grid grid-cols-2 gap-y-1 text-sm">
                  <dt className="text-slate-600">Nárok</dt><dd className="text-right tabular-nums">{formatNumber(balance.entitlement_days, 1)}</dd>
                  <dt className="text-slate-600">Prenesené</dt><dd className="text-right tabular-nums">{formatNumber(balance.carried_over_days, 1)}</dd>
                  <dt className="text-slate-600">Čerpané</dt><dd className="text-right tabular-nums">{formatNumber(balance.used_days, 1)}</dd>
                  <dt className="text-slate-600">Čaká na schválenie</dt><dd className="text-right tabular-nums">{formatNumber(balance.pending_days, 1)}</dd>
                  <dt className="font-semibold">Zostáva</dt><dd className="text-right font-semibold tabular-nums">{formatNumber(balance.remaining_days, 1)}</dd>
                </dl>
              )}
            </Card>
          )}
          {(requestOwn && me) || employees.length > 0 ? (
            <ActionCard title="Nová žiadosť">
              <LeaveForm orgId={org} employees={employees.filter((e) => e.is_active && e.id !== me?.id).map((e) => ({ id: e.id, name: `${e.last_name} ${e.first_name}` }))} />
            </ActionCard>
          ) : requestOwn ? (
            <Card title="Nová žiadosť"><p className="text-sm text-slate-500">K vášmu účtu nie je priradený záznam zamestnanca. Požiadajte HR o jeho prepojenie.</p></Card>
          ) : null}
        </div>
      </div>
    </>
  );
}
