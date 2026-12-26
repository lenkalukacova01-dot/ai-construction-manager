import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { can } from "@/lib/permissions";
import { formatDate } from "@/lib/i18n";
import type { ProjectSafety } from "@/lib/types-quality";
import type { Employee } from "@/lib/types-workforce";
import { Alert, Card, EmptyState } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { IncidentList, Tile } from "@/components/quality-lists";
import { IncidentForm, TrainingForm } from "@/components/quality-forms";
import { loadProject } from "../context";

export const metadata: Metadata = { title: "BOZP stavby" };

export default async function ProjectSafetyPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { project, may, membership } = await loadProject(id);
  if (!may("safety.read") && !may("safety.report") && !may("safety.manage")) notFound();
  const data = await api<ProjectSafety>(`/projects/${id}/safety`);
  const active = project.status !== "archived";
  const employees = can(membership, "employees.read")
    ? (await api<Employee[]>(`/organizations/${project.organization_id}/employees`)).map((e) => ({ id: e.id, label: `${e.last_name} ${e.first_name}${e.position ? " · " + e.position : ""}` }))
    : [];
  const read = may("safety.read");
  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <div className="flex flex-col gap-6 xl:col-span-2">
        {read && (
          <div className="grid grid-cols-2 gap-3 sm:gap-4 sm:grid-cols-3">
            <Tile label="Otvorené udalosti" value={data.open_incidents} tone="warn" />
            <Tile label="Úrazy (spolu)" value={data.incidents.filter((i) => i.kind === "injury").length} tone="crit" />
            <Tile label="Školenia" value={data.trainings.length} />
          </div>
        )}
        <Card title={read ? "Hlásenia a udalosti BOZP" : "Moje hlásenia BOZP"}>
          {data.incidents.length === 0 ? <EmptyState title="Žiadne hlásenia" text="Nahláste nebezpečenstvo, skoronehodu, úraz alebo porušenie používania OOPP." />
            : <IncidentList incidents={data.incidents} />}
        </Card>
        {read && (
          <Card title="Školenia BOZP">
            {data.trainings.length === 0 ? <EmptyState title="Zatiaľ žiadne školenia" text="Zapísané školenie sa každému účastníkovi uloží aj ako personálny doklad." /> : (
              <ul className="divide-y divide-slate-100 text-sm">
                {data.trainings.map((t) => (
                  <li key={t.id} className="py-3">
                    <div className="flex flex-wrap gap-x-3">
                      <span className="w-24 tabular-nums text-slate-600">{formatDate(t.training_date)}</span>
                      <span className="flex-1 font-medium">{t.topic}</span>
                      <span className="text-slate-500">{t.trainer}{t.valid_until && ` · platné do ${formatDate(t.valid_until)}`}</span>
                    </div>
                    <div className="mt-1 text-xs text-slate-500">Účastníci ({t.attendees.length}): {t.attendees.map((a) => a.name).join(", ")}</div>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        )}
      </div>
      {active && (
        <div className="flex flex-col gap-6">
          {data.can_report && <ActionCard title="Nahlásiť udalosť"><IncidentForm projectId={id} employees={employees} /></ActionCard>}
          {data.can_manage && (
            <ActionCard title="Zapísať školenie">
              {employees.length > 0 ? <TrainingForm projectId={id} employees={employees} />
                : <Alert tone="info">Na výber účastníkov potrebujete prístup k zoznamu zamestnancov.</Alert>}
            </ActionCard>
          )}
        </div>
      )}
    </div>
  );
}
