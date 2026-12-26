import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import { formatMoney } from "@/lib/i18n";
import type { Workflows } from "@/lib/types-changes";
import { Badge, Card, PageHeader } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { ActionButton } from "@/components/action-button";
import { WorkflowForm } from "@/components/change-forms";
import { toggleWorkflow } from "../../changes-actions";

export const metadata: Metadata = { title: "Schvaľovacie postupy" };

export default async function WorkflowsPage() {
  const { membership } = await getActiveMembership();
  if (!can(membership, "workflow.manage")) redirect("/dashboard");
  const data = await api<Workflows>(`/organizations/${membership.organization_id}/workflows`);
  return (
    <>
      <PageHeader title="Schvaľovacie postupy" subtitle="Kto a v akom poradí schvaľuje zmenové listy podľa výšky zmeny." />
      <div className="grid max-w-4xl gap-6">
        <Card>
          <p className="text-sm text-slate-600">
            Pri odoslaní zmenového listu sa použije aktívny postup s najvyššou hranicou, ktorú zmena (absolútna hodnota bez DPH) dosahuje.
            Ak firma nemá žiadny postup, stačí jedno schválenie osobou s oprávnením schvaľovať zmeny. Autor zmenu neschvaľuje a jeden človek
            schváli v jednom kole najviac jeden krok. Vlastník firmy môže zastúpiť ktorúkoľvek rolu.
          </p>
        </Card>
        {data.workflows.map((w) => (
          <Card key={w.id} title={<span className="flex items-center gap-2">{w.name} {w.is_active ? <Badge tone="ok">Aktívny</Badge> : <Badge>Vypnutý</Badge>}</span>}
            actions={<span className="text-sm text-slate-600">od {formatMoney(w.min_amount)}</span>}>
            <ol className="mb-4 flex flex-wrap items-center gap-2 text-sm">
              {w.steps.map((s, i) => (
                <li key={s.position} className="flex items-center gap-2">
                  {i > 0 && <span className="text-slate-400">→</span>}
                  <span className="rounded-lg bg-slate-100 px-2 py-1">{s.position}. {s.label}</span>
                </li>
              ))}
            </ol>
            <details>
              <summary className="cursor-pointer text-sm text-accent-700 hover:underline">Upraviť</summary>
              <div className="mt-4"><WorkflowForm roles={data.roles} workflow={w} /></div>
            </details>
            <div className="mt-3">
              <ActionButton action={toggleWorkflow} fields={{ workflow_id: w.id, active: w.is_active ? "0" : "1" }} variant="ghost">
                {w.is_active ? "Vypnúť" : "Zapnúť"}
              </ActionButton>
            </div>
          </Card>
        ))}
        <ActionCard title="Nový postup"><WorkflowForm roles={data.roles} /></ActionCard>
      </div>
    </>
  );
}
