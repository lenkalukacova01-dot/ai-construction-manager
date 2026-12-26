import type { Metadata } from "next";
import { api } from "@/lib/api";
import { can, canAny } from "@/lib/permissions";
import { formatMoney, t } from "@/lib/i18n";
import { PROJECT_STATUSES, type Member } from "@/lib/types";
import { ButtonLink, Card } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { ContactsCard } from "@/components/contacts-card";
import { SendHistory, SendPanel } from "@/components/send-panel";
import type { Contacts, SendOptions } from "@/lib/types-outbound";
import { loadProject } from "./context";
import { ProjectForm } from "../project-form";
import { updateProject } from "../actions";
import { MemberForm } from "./member-form";

export const metadata: Metadata = { title: "Projekt" };

const ROLE_LABEL: Record<string, string> = {
  creator: "Autor projektu", member: "Člen tímu", project_manager: "Projektový manažér", site_manager: "Stavbyvedúci",
  foreman: "Majster", worker: "Pracovník", subcontractor: "Subdodávateľ",
};

export default async function ProjectPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { project, team, membership, assigned } = await loadProject(id);
  const members = can(membership, "users.read") ? await api<Member[]>(`/organizations/${project.organization_id}/members`) : null;
  const contacts = await api<Contacts>(`/organizations/${project.organization_id}/contacts`, { query: { project_id: project.id } });
  const send = await api<SendOptions>(`/send/project_report/${project.id}`).catch(() => null);
  const canUpdate = can(membership, "project.update.all") || (can(membership, "project.update.assigned") && assigned);
  const canManageTeam = can(membership, "project.members.manage.all") || (can(membership, "project.members.manage.assigned") && assigned);
  const canPrice = canAny(membership, "budget.approve.all") || can(membership, "budget.approve.assigned");
  const teamIds = new Set(team.map((m) => m.user_id));
  const candidates = [...new Map((members ?? []).filter((m) => m.status === "active" && !teamIds.has(m.user_id))
    .map((m) => [m.user_id, { user_id: m.user_id, label: m.full_name || m.email || m.user_id }])).values()];

  return (
    <>
      <div className="grid gap-6 xl:grid-cols-3">
        <Card title="Údaje projektu" className="xl:col-span-2">
          {project.contract_value !== null && !canPrice && (
            <p className="mb-4 text-sm text-slate-600">Zmluvná cena: <strong>{formatMoney(project.contract_value, project.currency)}</strong> (mení iba osoba so schvaľovaním rozpočtu)</p>
          )}
          <ProjectForm action={updateProject} project={project} members={members} canEditPrice={canPrice} readOnly={!canUpdate}
            statuses={PROJECT_STATUSES.map((s) => ({ value: s, label: t(`projectStatus.${s}`) }))} />
        </Card>
        <div className="flex flex-col gap-6">
          <Card title="Report stavby">
            <p className="mb-3 text-sm text-slate-600">Prehľad ekonomiky, harmonogramu, nedostatkov, faktúr a denníka. Obsahuje iba časti, ktoré smiete vidieť.</p>
            <div className="flex flex-wrap gap-2">
              <ButtonLink variant="secondary" prefetch={false} href={`/projects/${project.id}/report?format=pdf`}>Stiahnuť PDF</ButtonLink>
              <ButtonLink variant="secondary" prefetch={false} href={`/projects/${project.id}/report?format=xlsx`}>Stiahnuť Excel (XLSX)</ButtonLink>
            </div>
            {send && <div className="mt-4 border-t border-slate-100 pt-4">
              <p className="mb-3 text-sm text-slate-600">Investor dostane postup prác, nedostatky a denník. Ceny, náklady a faktúry sa neposielajú.</p>
              <SendPanel kind="project_report" subjectId={project.id} options={send} openLabel="Poslať investorovi" />
              <SendHistory items={send.history} />
            </div>}
          </Card>
          {(contacts.can_manage || contacts.items.length > 0) && <ContactsCard orgId={project.organization_id} projectId={project.id} contacts={contacts} />}
          <Card title={`Tím stavby (${team.length})`}>
            <ul className="divide-y divide-slate-100">
              {team.map((m) => (
                <li key={m.id} className="py-2 text-sm">
                  <p className="font-medium">{m.full_name || m.email || "Používateľ"}</p>
                  <p className="text-xs text-slate-500">{ROLE_LABEL[m.project_role] ?? m.project_role}</p>
                </li>
              ))}
            </ul>
          </Card>
          {canManageTeam && members && <ActionCard title="Priradiť k stavbe"><MemberForm projectId={project.id} candidates={candidates} /></ActionCard>}
        </div>
      </div>
    </>
  );
}
