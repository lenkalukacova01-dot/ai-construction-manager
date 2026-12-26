import type { Metadata } from "next";
import Link from "next/link";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/i18n";
import { hm, ISSUE_LABEL, type Shift } from "@/lib/types-panel";
import { Badge, Card, EmptyState, Input, PageHeader, Select } from "@/components/ui";
import { Table, Td } from "@/components/data-table";
import { clock, PanelNav } from "@/components/panel-nav";
import { AddEventForm } from "@/components/panel-forms";
import { navCounts, panelPage, uuid } from "../data";

export const metadata: Metadata = { title: "Smeny z tabletov" };
const DAY = /^\d{4}-\d{2}-\d{2}$/;

export default async function ShiftsPage({ searchParams }: { searchParams: Promise<{ from?: string; to?: string; project?: string; employee?: string; attention?: string }> }) {
  const { m, base, projects, employees, overview } = await panelPage();
  const q = await searchParams;
  const attention = q.attention === "1", project = uuid(q.project), employee = uuid(q.employee);
  const today = new Date().toLocaleDateString("en-CA", { timeZone: "Europe/Bratislava" });
  const to = DAY.test(q.to ?? "") ? q.to! : today;
  const from = DAY.test(q.from ?? "") ? q.from! : new Date(Date.parse(to) - 6 * 86_400_000).toISOString().slice(0, 10);
  const [shifts, o, sites, people] = await Promise.all([
    api<Shift[]>(`${base}/shifts`, { query: { ...(attention ? { attention: "true" } : { date_from: from, date_to: to }), project_id: project, employee_id: employee } }),
    overview(), projects(), employees(),
  ]);
  const minutes = shifts.filter((s) => s.status === "closed").reduce((a, s) => a + s.minutes, 0);
  const month = to.slice(0, 7);
  const report = (f: string) => `/attendance/report?${new URLSearchParams({ month, format: f, ...(project ? { project_id: project } : {}), ...(employee ? { employee_id: employee } : {}) })}`;
  return (
    <>
      <PageHeader title="Smeny z tabletov" subtitle="Hodiny zo smien sa samy zapisujú do dochádzky na schválenie" />
      <PanelNav m={m} active="shifts" counts={navCounts(o)} />
      <form className="mb-4 flex flex-wrap items-end gap-3">
        <label className="text-xs text-slate-500">Od<Input type="date" name="from" defaultValue={from} className="mt-0.5" /></label>
        <label className="text-xs text-slate-500">Do<Input type="date" name="to" defaultValue={to} className="mt-0.5" /></label>
        <label className="text-xs text-slate-500">Stavba<Select name="project" defaultValue={project ?? ""} className="mt-0.5 w-52"><option value="">Všetky</option>{sites.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}</Select></label>
        {people.length > 0 && <label className="text-xs text-slate-500">Pracovník<Select name="employee" defaultValue={employee ?? ""} className="mt-0.5 w-52"><option value="">Všetci</option>{people.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}</Select></label>}
        <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" name="attention" value="1" defaultChecked={attention} /> Iba s chybou</label>
        <button className="min-h-11 rounded-lg border border-slate-300 bg-surface px-4 text-sm font-semibold hover:bg-slate-50">Zobraziť</button>
      </form>
      <div className="grid gap-6 2xl:grid-cols-4">
        <Card className={o.can_correct ? "2xl:col-span-3" : "2xl:col-span-4"} title={`${attention ? "Smeny s chybou" : `${formatDate(from)} – ${formatDate(to)}`} · ${shifts.length}`}
          actions={<span className="flex gap-4 text-sm font-semibold text-accent-700"><a className="hover:underline" href={report("pdf")}>Evidencia {month} PDF</a><a className="hover:underline" href={report("xlsx")}>Excel</a></span>}>
          {shifts.length === 0 ? <EmptyState title={attention ? "Žiadna smena nepotrebuje opravu" : "V tomto období nie sú smeny"} text={attention ? undefined : "Skúste zmeniť obdobie alebo stavbu."} /> : (
            <Table head={["!Deň", "Pracovník", "!Stavba", "Príchod", "Odchod", ">Prestávka", "!>Odpracované", "!Stav"]} min={860} title={1}>
              {shifts.map((s) => (
                <tr key={s.id}>
                  <Td className="whitespace-nowrap"><Link className="font-medium text-accent-700 hover:underline" href={`/attendance/shifts/${s.id}`}>{formatDate(s.work_date)}</Link></Td>
                  <Td>{s.employee_name}</Td><Td>{s.projects}</Td>
                  <Td className="tabular-nums">{clock(s.started_at)}</Td><Td className="tabular-nums">{clock(s.ended_at)}</Td>
                  <Td r>{s.break_minutes ? hm(s.break_minutes) : "—"}</Td><Td r>{s.status === "closed" ? hm(s.minutes) : "—"}</Td>
                  <Td><span className="flex flex-wrap gap-1">{s.issue ? <Badge tone="warn">{ISSUE_LABEL[s.issue] ?? "Skontrolovať"}</Badge> : s.status === "open" ? <Badge tone="info">Prebieha</Badge> : s.approved ? <Badge tone="ok">Schválené</Badge> : <Badge>Na schválenie</Badge>}
                    {s.corrected && <Badge>Opravené</Badge>}</span></Td>
                </tr>
              ))}
              <tr className="total font-semibold"><Td colSpan={6}>Spolu</Td><Td r data-label="Odpracované">{hm(minutes)}</Td><Td /></tr>
            </Table>
          )}
        </Card>
        {o.can_correct && people.length > 0 && <Card title="Doplniť záznam"><p className="mb-3 text-sm text-slate-600">Keď sa niekto zabudol zapísať alebo tablet nefungoval.</p><div className="max-w-lg"><AddEventForm employees={people} projects={sites} /></div></Card>}
      </div>
    </>
  );
}
