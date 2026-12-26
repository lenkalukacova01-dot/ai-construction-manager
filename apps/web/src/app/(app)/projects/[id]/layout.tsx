import type { ReactNode } from "react";
import { t } from "@/lib/i18n";
import { projectStatusTone } from "@/lib/status";
import { Badge, PageHeader } from "@/components/ui";
import { loadProject } from "./context";
import { ProjectTabs } from "./tabs";

export default async function ProjectLayout({ children, params }: { children: ReactNode; params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { project, pages } = await loadProject(id);
  return (
    <>
      <PageHeader title={project.name} subtitle={`${project.project_number}${project.site_address ? " · " + project.site_address : ""}`}
        actions={<Badge tone={projectStatusTone(project.status)}>{t(`projectStatus.${project.status}`)}</Badge>} />
      {pages.length > 0 && <ProjectTabs projectId={project.id} pages={pages} />}
      {children}
    </>
  );
}
