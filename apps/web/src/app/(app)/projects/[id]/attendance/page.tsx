import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { can } from "@/lib/permissions";
import type { Page } from "@/lib/types";
import type { Budget, BudgetDetail } from "@/lib/types-economy";
import type { Employee, TimeEntry } from "@/lib/types-workforce";
import { Card, EmptyState, Input, Select } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { TimeEntryForm } from "@/components/time-entry-form";
import { TimeEntryTable } from "@/components/time-entry-table";
import { loadProject } from "../context";

export const metadata: Metadata = { title: "Dochádzka stavby" };

function monthBounds(m: string | undefined): { month: string; from: string; to: string } {
  const now = new Date();
  const month = m && /^\d{4}-(0[1-9]|1[0-2])$/.test(m) ? m : `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
  const [y, mo] = month.split("-").map(Number);
  const last = new Date(Date.UTC(y, mo, 0)).getUTCDate();
  return { month, from: `${month}-01`, to: `${month}-${String(last).padStart(2, "0")}` };
}

export default async function ProjectAttendancePage({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ month?: string; status?: string }> }) {
  const { id } = await params;
  const sp = await searchParams;
  const { project, may, membership, assigned } = await loadProject(id);
  const team = may("attendance.read");
  const own = can(membership, "attendance.read.own") && assigned;
  if (!team && !own) notFound();
  const org = membership.organization_id;
  const { month, from, to } = monthBounds(sp.month);
  const status = ["draft", "submitted", "approved", "rejected"].includes(sp.status ?? "") ? sp.status : undefined;
  const entries = await api<Page<TimeEntry>>(`/organizations/${org}/time-entries`, {
    query: { project_id: id, date_from: from, date_to: to, status, limit: "1000" },
  });

  // Komu môže používateľ zapisovať: tímu (zoznam zamestnancov) alebo iba sebe.
  let employees: { id: string; label: string }[] = [];
  if (may("attendance.write") && can(membership, "employees.read")) {
    employees = (await api<Employee[]>(`/organizations/${org}/employees`)).map((e) => ({ id: e.id, label: `${e.last_name} ${e.first_name}${e.position ? " · " + e.position : ""}` }));
  } else if (can(membership, "attendance.write.own") && assigned) {
    const me = await api<Employee | null>(`/organizations/${org}/employees/me`);
    if (me) employees = [{ id: me.id, label: `${me.last_name} ${me.first_name}` }];
  }
  let codes: { code: string; name: string }[] = [];
  if (employees.length > 0 && may("budget.read")) {
    const approved = (await api<Budget[]>(`/projects/${id}/budgets`)).find((b) => b.status === "approved");
    if (approved) codes = (await api<BudgetDetail>(`/budgets/${approved.id}`)).items.map((i) => ({ code: i.code, name: i.name }));
  }
  const canWrite = employees.length > 0 && project.status !== "archived";

  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <Card title="Odpracované hodiny" className={canWrite ? "xl:col-span-2" : "xl:col-span-3"}
        actions={
          <form className="flex flex-wrap gap-2">
            <Input type="month" name="month" defaultValue={month} aria-label="Mesiac" className="w-40" />
            <Select name="status" defaultValue={status ?? ""} aria-label="Stav" className="w-40">
              <option value="">Všetky stavy</option><option value="draft">Návrh</option><option value="submitted">Na schválenie</option>
              <option value="approved">Schválené</option><option value="rejected">Zamietnuté</option>
            </Select>
            <button className="min-h-11 rounded-lg border border-slate-300 px-3 text-sm font-semibold hover:bg-slate-50">Zobraziť</button>
          </form>
        }>
        {entries.items.length === 0
          ? <EmptyState title="V tomto mesiaci žiadne hodiny" text={canWrite ? "Zapíšte hodiny vo formulári. Schválené hodiny sa automaticky premietnu do nákladov stavby." : undefined} />
          : <TimeEntryTable entries={entries.items} showEmployee={team} />}
      </Card>
      {canWrite && <ActionCard title="Zapísať hodiny"><TimeEntryForm projects={[{ id, label: project.name }]} employees={employees} codes={codes} /></ActionCard>}
      {!canWrite && employees.length === 0 && can(membership, "attendance.write.own") && (
        <Card title="Zápis hodín" className="xl:col-span-3"><p className="text-sm text-slate-600">Váš účet zatiaľ nie je prepojený so záznamom zamestnanca. Požiadajte HR o prepojenie.</p></Card>
      )}
    </div>
  );
}
