import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { formatBytes } from "@/lib/i18n";
import type { PhotoList } from "@/lib/types-panel";
import { Card, Input, PageHeader, Select } from "@/components/ui";
import { PanelNav, seesPhotos } from "@/components/panel-nav";
import { PhotoTable } from "@/components/photo-table";
import { navCounts, panelPage, uuid } from "../data";

export const metadata: Metadata = { title: "Fotky z tabletov" };
const DAY = /^\d{4}-\d{2}-\d{2}$/;
const PAGE = 100;

export default async function PhotosPage({ searchParams }: { searchParams: Promise<{ from?: string; to?: string; project?: string; employee?: string; page?: string }> }) {
  const { m, org, base, projects, employees, overview } = await panelPage();
  if (!seesPhotos(m)) notFound();
  const q = await searchParams;
  const from = DAY.test(q.from ?? "") ? q.from : undefined, to = DAY.test(q.to ?? "") ? q.to : undefined;
  const project = uuid(q.project), employee = uuid(q.employee), page = Math.max(0, Math.trunc(Number(q.page ?? 0)) || 0);
  const [list, o, sites, people] = await Promise.all([
    api<PhotoList>(`${base}/photos`, { query: { date_from: from, date_to: to, project_id: project, employee_id: employee, limit: String(PAGE), offset: String(page * PAGE) } }),
    overview(), projects(), employees(),
  ]);
  const href = (n: number) => `/attendance/photos?${new URLSearchParams({ ...(from ? { from } : {}), ...(to ? { to } : {}), ...(project ? { project } : {}), ...(employee ? { employee } : {}), page: String(n) })}`;
  const link = "inline-flex min-h-11 items-center font-semibold text-accent-700 hover:underline";
  return (
    <>
      <PageHeader title="Fotky z tabletov" subtitle={`Fotky sa samy zmažú po ${list.retention_days} dňoch. Záznamy dochádzky ostávajú.`} />
      <PanelNav m={m} active="photos" counts={navCounts(o)} />
      <form className="mb-4 flex flex-wrap items-end gap-3">
        <label className="text-xs text-slate-500">Od<Input type="date" name="from" defaultValue={from} className="mt-0.5" /></label>
        <label className="text-xs text-slate-500">Do<Input type="date" name="to" defaultValue={to} className="mt-0.5" /></label>
        <label className="text-xs text-slate-500">Stavba<Select name="project" defaultValue={project ?? ""} className="mt-0.5 w-52"><option value="">Všetky</option>{sites.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}</Select></label>
        {people.length > 0 && <label className="text-xs text-slate-500">Pracovník<Select name="employee" defaultValue={employee ?? ""} className="mt-0.5 w-52"><option value="">Všetci</option>{people.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}</Select></label>}
        <button className="min-h-11 rounded-lg border border-slate-300 bg-surface px-4 text-sm font-semibold hover:bg-slate-50">Zobraziť</button>
      </form>
      <Card title={list.total ? `Uložené fotky: ${list.total} · ${formatBytes(list.total_bytes)}` : "Uložené fotky"}>
        <PhotoTable key={`${page}-${from}-${to}-${project}-${employee}`} orgId={org} photos={list.items} canDelete={list.can_delete} />
        {(page > 0 || list.total > (page + 1) * PAGE) && <div className="mt-3 flex gap-6 text-sm">
          {page > 0 && <Link className={link} href={href(page - 1)}>← Novšie</Link>}
          {list.total > (page + 1) * PAGE && <Link className={link} href={href(page + 1)}>Staršie →</Link>}</div>}
        <p className="mt-3 text-xs text-slate-500">Každé zobrazenie aj zmazanie fotky sa zapíše s vaším menom.{!list.can_delete && " Mazať môže vlastník alebo HR."}</p>
      </Card>
    </>
  );
}
