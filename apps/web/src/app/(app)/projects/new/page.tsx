import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can, canAny } from "@/lib/permissions";
import { t } from "@/lib/i18n";
import { PROJECT_STATUSES, type Member } from "@/lib/types";
import { Card, PageHeader } from "@/components/ui";
import { ProjectForm } from "../project-form";
import { createProject } from "../actions";

export const metadata: Metadata = { title: "Nový projekt" };

export default async function NewProjectPage() {
  const { membership } = await getActiveMembership();
  if (!can(membership, "project.create")) redirect("/projects");
  const members = can(membership, "users.read") ? await api<Member[]>(`/organizations/${membership.organization_id}/members`) : null;
  return (
    <>
      <PageHeader title="Nový projekt" subtitle="Po vytvorení budete automaticky priradený k projektu." />
      <Card>
        <ProjectForm action={createProject} members={members}
          canEditPrice={canAny(membership, "budget.approve.all", "budget.write.all")}
          statuses={PROJECT_STATUSES.map((s) => ({ value: s, label: t(`projectStatus.${s}`) }))} />
      </Card>
    </>
  );
}
