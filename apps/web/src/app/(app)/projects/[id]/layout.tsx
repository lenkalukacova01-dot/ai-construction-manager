import type { ReactNode } from "react";
import { t } from "@/lib/i18n";
import { can } from "@/lib/permissions";
import { projectStatusTone } from "@/lib/status";
import { Badge, PageHeader } from "@/components/ui";
import { loadProject } from "./context";
import { ProjectTabs } from "./tabs";

export default async function ProjectLayout({ children, params }: { children: ReactNode; params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { project, may, membership, assigned } = await loadProject(id);
  const tabs = [
    { slug: "", label: "Prehľad" },
    ...(may("budget.read") ? [{ slug: "budget", label: "Rozpočet" }] : []),
    ...(may("cost.read") ? [{ slug: "costs", label: "Náklady" }] : []),
    ...(may("cost.read") ? [{ slug: "logistics", label: "Doprava a materiál" }] : []),
    ...(may("invoice.read") ? [{ slug: "invoices", label: "Faktúry" }] : []),
    ...(may("purchase.read") ? [{ slug: "orders", label: "Objednávky" }] : []),
    ...(may("change.read") ? [{ slug: "changes", label: "Zmeny" }] : []),
    ...(may("controlling.read") ? [{ slug: "economics", label: "Ekonomika" }] : []),
    ...(may("schedule.read") || may("controlling.read") ? [{ slug: "forecast", label: "Predikcia" }] : []),
    ...(may("schedule.read") ? [{ slug: "what-if", label: "Čo ak?" }] : []),
    ...(may("document.read") ? [{ slug: "documents", label: "Dokumentácia" }, { slug: "bim", label: "BIM model" }] : []),
    ...(may("attendance.read") || (can(membership, "attendance.read.own") && assigned) ? [{ slug: "attendance", label: "Dochádzka" }] : []),
    ...(may("schedule.read") ? [{ slug: "schedule", label: "Harmonogram" }] : []),
    ...(may("diary.read") ? [{ slug: "diary", label: "Denník" }] : []),
    ...(may("quality.read") ? [{ slug: "quality", label: "Kvalita" }] : []),
    ...(may("passport.read") ? [{ slug: "passport", label: "Pas budovy" }] : []),
    ...(may("diary.share") ? [{ slug: "portal", label: "Portál investora" }] : []),
    ...(may("safety.read") || may("safety.report") || may("safety.manage") ? [{ slug: "safety", label: "BOZP" }] : []),
    ...(may("tasks.read") || (can(membership, "tasks.own") && assigned) ? [{ slug: "tasks", label: "Úlohy" }] : []),
  ];
  return (
    <>
      <PageHeader title={project.name} subtitle={`${project.project_number}${project.site_address ? " · " + project.site_address : ""}`}
        actions={<Badge tone={projectStatusTone(project.status)}>{t(`projectStatus.${project.status}`)}</Badge>} />
      {tabs.length > 1 && <ProjectTabs projectId={project.id} tabs={tabs} />}
      {children}
    </>
  );
}
