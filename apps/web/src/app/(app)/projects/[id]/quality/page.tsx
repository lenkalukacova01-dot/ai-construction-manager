import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { can } from "@/lib/permissions";
import type { ProjectQuality, Template } from "@/lib/types-quality";
import type { Supplier } from "@/lib/types-procurement";
import { Card, EmptyState } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { InspectionList, IssueList, Tile } from "@/components/quality-lists";
import { NewInspectionForm, NewIssueForm } from "@/components/quality-forms";
import { loadProject } from "../context";
import { ExportLink } from "@/components/export-link";

export const metadata: Metadata = { title: "Kvalita stavby" };

export default async function ProjectQualityPage({ params, searchParams }: {
  params: Promise<{ id: string }>; searchParams: Promise<{ vsetky?: string }>;
}) {
  const { id } = await params;
  const all = (await searchParams).vsetky === "1";
  const { project, may, membership, team } = await loadProject(id);
  if (!may("quality.read")) notFound();
  const org = project.organization_id;
  const data = await api<ProjectQuality>(`/projects/${id}/quality`);
  const write = data.can_write && project.status !== "archived";
  const [templates, suppliers] = await Promise.all([
    write ? api<Template[]>(`/organizations/${org}/quality/templates`) : Promise.resolve([] as Template[]),
    write && can(membership, "supplier.read") ? api<Supplier[]>(`/organizations/${org}/suppliers`) : Promise.resolve([] as Supplier[]),
  ]);
  const members = team.map((m) => ({ id: m.user_id, label: m.full_name ?? m.email ?? "člen tímu" }));
  const issues = all ? data.issues : data.issues.filter((i) => i.status === "open" || i.status === "resolved");
  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <div className="flex flex-col gap-6 xl:col-span-2">
        <div className="grid grid-cols-2 gap-3 sm:gap-4 sm:grid-cols-3">
          <Tile label="Otvorené nedostatky" value={data.open_issues} tone="warn" />
          <Tile label="Po termíne" value={data.overdue_issues} tone="crit" />
          <Tile label="Kritické" value={data.critical_issues} tone="crit" />
        </div>
        <Card title="Nedostatky" actions={
          <span className="flex gap-4"><ExportLink href={`/exports/lists/issues?project_id=${id}`} /><Link className="text-sm text-accent-700 hover:underline" href={all ? `/projects/${id}/quality` : `/projects/${id}/quality?vsetky=1`}>
            {all ? "Iba neuzavreté" : "Zobraziť aj uzavreté"}</Link></span>}>
          {issues.length === 0 ? <EmptyState title="Žiadne nedostatky" text="Nedostatky vznikajú z nevyhovujúcich bodov kontroly alebo ich zapíšete priamo." />
            : <IssueList issues={issues} />}
        </Card>
        <Card title={`Kontroly (${data.inspections.length})`}
          actions={can(membership, "quality.templates.manage") ? <Link className="text-sm text-accent-700 hover:underline" href="/quality/templates">Šablóny kontrol</Link> : undefined}>
          {data.inspections.length === 0 ? <EmptyState title="Zatiaľ žiadne kontroly" text="Kontrolný deň, vstupná kontrola materiálu, kontrola konštrukcie alebo zakrývaných prác." />
            : <InspectionList inspections={data.inspections} />}
        </Card>
      </div>
      {write && (
        <div className="flex flex-col gap-6">
          <ActionCard title="Nová kontrola"><NewInspectionForm projectId={id} templates={templates} /></ActionCard>
          <ActionCard title="Zapísať nedostatok">
            <NewIssueForm projectId={id} members={members} suppliers={suppliers.filter((s) => s.is_active && s.kind !== "supplier").map((s) => ({ id: s.id, label: s.name }))} />
          </ActionCard>
        </div>
      )}
    </div>
  );
}
