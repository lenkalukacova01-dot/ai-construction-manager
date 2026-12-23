import type { Metadata } from "next";
import Link from "next/link";
import { formatDate, formatDateTime } from "@/lib/i18n";
import { LEAVE_TYPE_LABEL, type LeaveType } from "@/lib/types-hr";
import { Badge, Card, EmptyState, PageHeader, Select } from "@/components/ui";
import { Stat, Table, Td } from "@/components/data-table";
import { clock, PanelNav } from "@/components/panel-nav";
import { navCounts, panelPage, uuid } from "../data";

export const metadata: Metadata = { title: "Dnes na stavbách" };

export default async function TodayPage({ searchParams }: { searchParams: Promise<{ project?: string }> }) {
  const { m, projects, overview } = await panelPage();
  const project = uuid((await searchParams).project);
  const [o, all, list] = await Promise.all([overview(project), project ? overview() : null, projects()]);
  const sites = [...new Map(o.present.map((p) => [p.project_id, p.project_name]))];
  return (
    <>
      <PageHeader title="Dnes na stavbách" subtitle={`Podľa tabletov, stav k ${formatDateTime(o.generated_at)}`}
        actions={<form className="flex min-w-0 flex-wrap gap-2"><Select name="project" defaultValue={project ?? ""} aria-label="Stavba" className="w-56"><option value="">Všetky stavby</option>
          {list.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}</Select>
          <button className="min-h-11 rounded-lg border border-slate-300 px-3 text-sm font-semibold hover:bg-slate-50">Zobraziť</button></form>} />
      <PanelNav m={m} active="today" counts={navCounts(all ?? o)} />
      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Práve v práci" value={o.present.filter((p) => !p.on_break_since).length} tone="ok" />
        <Stat label="Na prestávke" value={o.present.filter((p) => p.on_break_since).length} />
        <Stat label="Už odišli" value={o.finished} />
        <Stat label="Pridelení bez príchodu" value={o.expected_missing.length} tone={o.expected_missing.length ? "warn" : undefined} />
      </div>
      {o.attention + o.review + o.sync_issues > 0 && (
        <p className="mb-6 rounded-lg bg-orange-50 px-4 py-3 text-sm text-warn-600 ring-1 ring-orange-200">Treba skontrolovať:{" "}
          {o.attention > 0 && <Link className="font-semibold underline" href="/attendance/shifts?attention=1">smeny s chybou ({o.attention})</Link>}
          {o.attention > 0 && o.review + o.sync_issues > 0 && ", "}
          {o.review + o.sync_issues > 0 && <Link className="font-semibold underline" href="/attendance/review">sporné záznamy ({o.review + o.sync_issues})</Link>}</p>
      )}
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex min-w-0 flex-col gap-6 xl:col-span-2">
          {sites.length === 0 && <Card title="V práci"><EmptyState title="Práve nie je nikto v práci" text="Keď sa niekto prihlási na tablete, objaví sa tu." /></Card>}
          {sites.map(([id, name]) => {
            const people = o.present.filter((p) => p.project_id === id);
            return (
              <Card key={id} title={`${name} (${people.length})`}>
                <Table head={["Pracovník", "Príchod", "Stav"]} min={420}>
                  {people.map((p) => <tr key={p.shift_id}>
                    <Td><Link className="font-medium text-accent-700 hover:underline" href={`/attendance/shifts/${p.shift_id}`}>{p.employee_name}</Link>{p.position && <span className="block text-xs text-slate-500">{p.position}</span>}</Td>
                    <Td className="tabular-nums">{clock(p.started_at)}</Td>
                    <Td>{p.on_break_since ? <Badge tone="warn">Prestávka od {clock(p.on_break_since)}</Badge> : <Badge tone="ok">V práci</Badge>}</Td>
                  </tr>)}
                </Table>
              </Card>
            );
          })}
        </div>
        <div className="flex min-w-0 flex-col gap-6">
          <Card title="Pridelení bez príchodu">{o.expected_missing.length === 0 ? <p className="text-sm text-slate-500">Nikto nechýba.</p>
            : <ul className="flex flex-col gap-1.5 text-sm">{o.expected_missing.map((n) => <li key={n}>{n}</li>)}</ul>}</Card>
          <Card title="Dnes neprítomní">{o.absent.length === 0 ? <p className="text-sm text-slate-500">Nikto nemá schválené voľno.</p>
            : <ul className="flex flex-col gap-1.5 text-sm">{o.absent.map((a) => <li key={a.employee_id + a.leave_type}>{a.employee_name} · {LEAVE_TYPE_LABEL[a.leave_type as LeaveType] ?? "Voľno"} do {formatDate(a.date_to)}</li>)}</ul>}</Card>
        </div>
      </div>
    </>
  );
}
