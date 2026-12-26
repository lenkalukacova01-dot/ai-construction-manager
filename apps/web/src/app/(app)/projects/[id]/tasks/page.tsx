import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { can } from "@/lib/permissions";
import type { Task } from "@/lib/types-diary";
import { Card, EmptyState } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { TaskForm } from "@/components/task-form";
import { TaskList } from "@/components/task-list";
import { loadProject } from "../context";
import { ExportLink } from "@/components/export-link";

export const metadata: Metadata = { title: "Úlohy stavby" };

export default async function TasksPage({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ closed?: string }> }) {
  const { id } = await params;
  const showClosed = (await searchParams).closed === "1";
  const { may, membership } = await loadProject(id);
  if (!may("tasks.read") && !can(membership, "tasks.own")) notFound();
  const manage = may("tasks.manage");
  const [tasks, people] = await Promise.all([
    api<Task[]>(`/projects/${id}/tasks`, { query: { include_closed: showClosed ? "true" : undefined } }),
    manage ? api<{ user_id: string; full_name: string }[]>(`/projects/${id}/tasks/assignable`) : Promise.resolve([]),
  ]);
  const overdue = tasks.filter((t) => t.overdue).length;
  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <Card title={`${showClosed ? "Všetky úlohy" : "Otvorené úlohy"} (${tasks.length})${overdue ? ` · po termíne ${overdue}` : ""}`} className={manage ? "xl:col-span-2" : "xl:col-span-3"}
        actions={<span className="flex gap-4"><ExportLink href={`/exports/lists/tasks?project_id=${id}`} /><a className="text-sm text-accent-700 hover:underline" href={showClosed ? "?" : "?closed=1"}>{showClosed ? "Iba otvorené" : "Zobraziť aj hotové a zrušené"}</a></span>}>
        {tasks.length === 0 ? <EmptyState title="Žiadne úlohy" text={manage ? "Zadajte úlohu vo formulári." : "Momentálne vám nie je pridelená žiadna úloha."} /> : <TaskList tasks={tasks} />}
      </Card>
      {manage && <ActionCard title="Nová úloha"><TaskForm projectId={id} people={people} /></ActionCard>}
    </div>
  );
}
