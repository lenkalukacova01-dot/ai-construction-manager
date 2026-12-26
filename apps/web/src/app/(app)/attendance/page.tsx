import { cardTable, Rows } from "@/components/data-table";
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can, canAny } from "@/lib/permissions";
import { formatDate, formatMoney, formatNumber } from "@/lib/i18n";
import { sumMoney } from "@/lib/money";
import type { Page, Project } from "@/lib/types";
import type { ClosedPeriod, Employee, MonthlySummary, TimeEntry } from "@/lib/types-workforce";
import { Alert, Badge, Card, EmptyState, Input, PageHeader } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { ActionButton } from "@/components/action-button";
import { TimeEntryForm } from "@/components/time-entry-form";
import { TimeEntryTable } from "@/components/time-entry-table";
import { PanelNav, seesPanel } from "@/components/panel-nav";
import { closeMonth } from "../attendance-actions";

export const metadata: Metadata = { title: "Dochádzka" };

function bounds(m: string | undefined) {
  const now = new Date();
  const month = m && /^\d{4}-(0[1-9]|1[0-2])$/.test(m) ? m : `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
  const [y, mo] = month.split("-").map(Number);
  const last = new Date(Date.UTC(y, mo, 0)).getUTCDate();
  const current = month === `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
  return { month, from: `${month}-01`, to: `${month}-${String(last).padStart(2, "0")}`, current };
}

export default async function AttendancePage({ searchParams }: { searchParams: Promise<{ month?: string }> }) {
  const { membership: m } = await getActiveMembership();
  const org = m.organization_id;
  const approver = canAny(m, "attendance.approve.assigned", "attendance.approve.all");
  const payroll = can(m, "attendance.read.all");
  if (!canAny(m, "attendance.read.own", "attendance.read.assigned", "attendance.read.all")) notFound();
  const { month, from, to, current } = bounds((await searchParams).month);

  const me = await api<Employee | null>(`/organizations/${org}/employees/me`);
  const [mine, pending, summary, closed, projects] = await Promise.all([
    me ? api<Page<TimeEntry>>(`/organizations/${org}/time-entries`, { query: { mine: "true", date_from: from, date_to: to, limit: "1000" } }) : null,
    approver ? api<Page<TimeEntry>>(`/organizations/${org}/time-entries`, { query: { status: "submitted", limit: "1000" } }) : null,
    payroll ? api<MonthlySummary>(`/organizations/${org}/attendance/summary`, { query: { month } }) : null,
    api<ClosedPeriod[]>(`/organizations/${org}/attendance/closed-periods`),
    me && can(m, "attendance.write.own") ? api<Page<Project>>(`/organizations/${org}/projects`, { query: { limit: "200" } }) : null,
  ]);
  const toDecide = pending?.items.filter((e) => e.can_decide) ?? [];
  const isClosed = closed.some((c) => c.month.startsWith(month));
  const openProjects = (projects?.items ?? []).filter((p) => p.status !== "archived" && p.status !== "completed");
  const withCost = summary?.rows.some((r) => r.cost_amount !== null) ?? false;

  return (
    <>
      <PageHeader title="Dochádzka" subtitle="Hodiny na stavbách, schvaľovanie a mesačná uzávierka"
        actions={<form className="flex gap-2"><Input type="month" name="month" defaultValue={month} aria-label="Mesiac" className="w-40" />
          <button className="min-h-11 rounded-lg border border-slate-300 px-3 text-sm font-semibold hover:bg-slate-50">Zobraziť</button></form>} />
      {seesPanel(m) && <PanelNav m={m} active="hours" />}
      {isClosed && <div className="mb-4"><Alert tone="info">Mesiac {month} je uzavretý. Hodiny v ňom už nie je možné meniť.</Alert></div>}
      <div className="grid gap-6">
        {approver && (
          <Card title={`Na schválenie (${toDecide.length})`}>
            {toDecide.length === 0 ? <EmptyState title="Nič nečaká na schválenie" text="Nové hodiny sa tu objavia, keď ich pracovníci odošlú." /> : <TimeEntryTable entries={toDecide} showProject />}
          </Card>
        )}

        {me ? (
          <div className="grid gap-6 xl:grid-cols-3">
            <Card title={`Moje hodiny · ${month}`} className={openProjects.length ? "xl:col-span-2" : "xl:col-span-3"}>
              {!mine || mine.items.length === 0 ? <EmptyState title="V tomto mesiaci žiadne hodiny" text="Skúste iný mesiac alebo zapíšte hodiny." /> : <TimeEntryTable entries={mine.items} showProject showEmployee={false} />}
            </Card>
            {openProjects.length > 0 && !isClosed && (
              <ActionCard title="Zapísať moje hodiny">
                <TimeEntryForm projects={openProjects.map((p) => ({ id: p.id, label: `${p.project_number} · ${p.name}` }))}
                  employees={[{ id: me.id, label: `${me.last_name} ${me.first_name}` }]} />
                <p className="mt-3 text-xs text-slate-500">Zapisovať môžete iba na stavby, na ktoré ste pridelený.</p>
              </ActionCard>
            )}
          </div>
        ) : can(m, "attendance.write.own") && !payroll && (
          <Card title="Moje hodiny"><p className="text-sm text-slate-600">Váš účet nie je prepojený so záznamom zamestnanca. Požiadajte HR o prepojenie.</p></Card>
        )}

        {summary && (
          <Card title={`Mesačný prehľad pre mzdy · ${month}`}
            actions={<a className="text-sm font-semibold text-accent-700 hover:underline" href={`/attendance/export?month=${month}`}>Export CSV</a>}>
            {summary.rows.length === 0 ? <EmptyState title="V mesiaci nie sú žiadne hodiny" text="Skúste vybrať iný mesiac." /> : (
              <div className="overflow-x-auto">
                <table {...cardTable("w-full min-w-[760px] text-sm", "Pracovník", "Bežná", "Nadčas", "Nočná", "Víkend", "Sviatok", "Cesta", "+Spolu", "+Neschválené", ...(withCost ? ["Náklad"] : []))}>
                  <thead><tr className="text-left text-xs uppercase text-slate-500">
                    <th className="py-2 pr-3">Pracovník</th><th className="py-2 pr-3 text-right">Bežná</th><th className="py-2 pr-3 text-right">Nadčas</th>
                    <th className="py-2 pr-3 text-right">Nočná</th><th className="py-2 pr-3 text-right">Víkend</th><th className="py-2 pr-3 text-right">Sviatok</th>
                    <th className="py-2 pr-3 text-right">Cesta</th><th className="py-2 pr-3 text-right">Spolu</th><th className="py-2 pr-3 text-right">Neschválené</th>
                    {withCost && <th className="py-2 text-right">Náklad</th>}
                  </tr></thead>
                  <Rows className="divide-y divide-slate-100">
                    {summary.rows.map((r) => (
                      <tr key={r.employee_id}>
                        <td className="py-2 pr-3">{r.last_name} {r.first_name}{r.personal_number && <span className="ml-1 text-xs text-slate-500">({r.personal_number})</span>}</td>
                        {[r.regular, r.overtime, r.night, r.weekend, r.holiday, r.travel].map((v, i) => <td key={i} className="py-2 pr-3 text-right tabular-nums">{formatNumber(v, 2)}</td>)}
                        <td className="py-2 pr-3 text-right font-semibold tabular-nums">{formatNumber(r.total_hours, 2)}</td>
                        <td className="py-2 pr-3 text-right tabular-nums">{Number(r.pending_hours) > 0 ? <Badge tone="warn">{formatNumber(r.pending_hours, 2)}</Badge> : "0"}</td>
                        {withCost && <td className="py-2 text-right tabular-nums">{formatMoney(r.cost_amount)}</td>}
                      </tr>
                    ))}
                  </Rows>
                  <tfoot><tr className="border-t border-slate-200 font-semibold">
                    <td className="py-2 pr-3">Spolu</td><td colSpan={6} />
                    <td data-label="Hodiny" className="py-2 pr-3 text-right tabular-nums">{formatNumber(sumMoney(summary.rows.map((r) => r.total_hours)), 2)}</td>
                    <td data-label="Neschválené" className="py-2 pr-3 text-right tabular-nums">{formatNumber(sumMoney(summary.rows.map((r) => r.pending_hours)), 2)}</td>
                    {withCost && <td data-label="Náklad" className="py-2 text-right tabular-nums">{formatMoney(sumMoney(summary.rows.map((r) => r.cost_amount ?? "0")))}</td>}
                  </tr></tfoot>
                </table>
              </div>
            )}
            {can(m, "attendance.close") && !isClosed && (
              <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-slate-100 pt-4">
                {current ? <p className="text-sm text-slate-500">Uzavrieť je možné až ukončený mesiac.</p> : (
                  <ActionButton action={closeMonth} fields={{ org_id: org, month }}
                    confirm={`Uzavrieť dochádzku za ${month}? Hodiny v tomto mesiaci už nebude možné meniť.`}>Uzavrieť mesiac {month}</ActionButton>
                )}
              </div>
            )}
            {closed.length > 0 && <p className="mt-3 text-xs text-slate-500">Uzavreté mesiace: {closed.map((c) => `${c.month.slice(0, 7)} (${formatDate(c.closed_at)})`).join(", ")}</p>}
          </Card>
        )}
      </div>
    </>
  );
}
