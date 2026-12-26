import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import { INSPECTION_KIND_LABEL, type Template } from "@/lib/types-quality";
import { Badge, Card, EmptyState, PageHeader } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { ActionButton } from "@/components/action-button";
import { TemplateForm } from "@/components/quality-forms";
import { archiveTemplate } from "../../quality-actions";

export const metadata: Metadata = { title: "Šablóny kontrol" };

export default async function TemplatesPage() {
  const { membership: m } = await getActiveMembership();
  if (!can(m, "quality.templates.manage")) notFound();
  const templates = await api<Template[]>(`/organizations/${m.organization_id}/quality/templates`, { query: { include_archived: "true" } });
  return (
    <>
      <PageHeader title="Šablóny kontrol" subtitle="Opakované kontrolné zoznamy (výstuž, betonáž, hydroizolácia, BOZP na stavbe…)" />
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex flex-col gap-4 xl:col-span-2">
          {templates.length === 0 && <Card><EmptyState title="Zatiaľ žiadne šablóny" text="Šablóna ušetrí prepisovanie bodov pri každej kontrole." /></Card>}
          {templates.map((t) => (
            <Card key={t.id} title={<span className="flex items-center gap-2">{t.name} {t.archived && <Badge>Archivovaná</Badge>}</span>}
              actions={<ActionButton action={archiveTemplate} fields={{ template_id: t.id, version: t.version, archived: String(!t.archived) }} variant="ghost">
                {t.archived ? "Obnoviť" : "Archivovať"}</ActionButton>}>
              <p className="mb-2 text-xs text-slate-500">{INSPECTION_KIND_LABEL[t.kind]} · {t.items.length} bodov</p>
              {t.archived ? <ol className="list-decimal pl-5 text-sm text-slate-600">{t.items.map((x, n) => <li key={n}>{x}</li>)}</ol>
                : <details><summary className="cursor-pointer text-sm text-accent-700">Upraviť</summary><div className="mt-3"><TemplateForm orgId={m.organization_id} template={t} /></div></details>}
            </Card>
          ))}
        </div>
        <ActionCard title="Nová šablóna"><TemplateForm orgId={m.organization_id} /></ActionCard>
      </div>
    </>
  );
}
