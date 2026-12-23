import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import { formatDate, formatDateTime } from "@/lib/i18n";
import { ISSUE_STATUS_LABEL, ISSUE_STATUS_TONE, SEVERITY_LABEL, SEVERITY_TONE, type IssueDetail } from "@/lib/types-quality";
import type { ProjectMember } from "@/lib/types";
import type { Supplier } from "@/lib/types-procurement";
import { Alert, Badge, Card, PageHeader } from "@/components/ui";
import { ActionButton } from "@/components/action-button";
import { AttachmentList } from "@/components/quality-lists";
import { EditIssueForm, IssueTextStep, QualityUpload } from "@/components/quality-forms";
import { SendHistory, SendPanel } from "@/components/send-panel";
import type { SendOptions } from "@/lib/types-outbound";
import { issueStep } from "../../../quality-actions";

export const metadata: Metadata = { title: "Nedostatok" };

export default async function IssuePage({ params }: { params: Promise<{ issueId: string }> }) {
  const { issueId } = await params;
  if (!/^[0-9a-f-]{36}$/.test(issueId)) notFound();
  const { membership: m } = await getActiveMembership();
  let i: IssueDetail;
  try {
    i = await api<IssueDetail>(`/issues/${issueId}`);
  } catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 403)) notFound();
    throw e;
  }
  const [team, suppliers] = await Promise.all([
    i.can_edit ? api<ProjectMember[]>(`/projects/${i.project_id}/members`).catch(() => []) : Promise.resolve([] as ProjectMember[]),
    i.can_edit && can(m, "supplier.read") ? api<Supplier[]>(`/organizations/${m.organization_id}/suppliers`) : Promise.resolve([] as Supplier[]),
  ]);
  const send = i.status === "open" ? await api<SendOptions>(`/send/quality_issue/${i.id}`).catch(() => null) : null;
  const members = team.map((t) => ({ id: t.user_id, label: t.full_name ?? t.email ?? "člen tímu" }));
  const v = { issue_id: i.id, version: i.version };
  const row = (label: string, value: React.ReactNode) => value ? <div><dt className="text-slate-500">{label}</dt><dd className="whitespace-pre-line">{value}</dd></div> : null;
  return (
    <>
      <PageHeader title={i.title} subtitle={`${i.category === "safety" ? "Nedostatok BOZP" : "Nedostatok kvality"} · stavba ${i.project_number ?? ""} ${i.project_name ?? ""}`}
        actions={<div className="flex gap-2"><Badge tone={SEVERITY_TONE[i.severity]}>{SEVERITY_LABEL[i.severity]}</Badge><Badge tone={ISSUE_STATUS_TONE[i.status]}>{ISSUE_STATUS_LABEL[i.status]}</Badge></div>} />
      <p className="mb-4 text-sm"><Link className="text-accent-700 hover:underline" href="/quality">← Kvalita a BOZP</Link></p>
      {i.status === "open" && i.reopen_reason && <div className="mb-4"><Alert tone="warn">Odstránenie nebolo potvrdené ({i.reopen_count}×): {i.reopen_reason}</Alert></div>}
      {i.overdue && <div className="mb-4"><Alert tone="crit">Termín odstránenia {formatDate(i.due_date)} uplynul.</Alert></div>}
      {i.status === "cancelled" && <div className="mb-4"><Alert tone="info">Zrušený: {i.cancel_reason}</Alert></div>}
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex min-w-0 flex-col gap-6 xl:col-span-2">
          <Card title="Popis">
            <dl className="grid gap-3 text-sm sm:grid-cols-2">
              {row("Popis", i.description)}
              {row("Miesto", i.location)}
              {row("Nápravné opatrenie", i.corrective_action)}
              {row("Zodpovedná osoba", i.responsible_name)}
              {row("Subdodávateľ", i.responsible_supplier_name)}
              {row("Termín odstránenia", i.due_date && formatDate(i.due_date))}
              {row("Z kontroly", i.inspection_id && <Link className="text-accent-700 hover:underline" href={`/quality/inspections/${i.inspection_id}`}>{i.inspection_title}</Link>)}
              {row("Zapísal", `${i.created_by_name ?? "—"} · ${formatDateTime(i.created_at)}`)}
            </dl>
          </Card>
          <Card title={`Fotodokumentácia (${i.attachments.length})`} actions={i.can_attach ? <QualityUpload target="issue" targetId={i.id} /> : undefined}>
            <AttachmentList files={i.attachments} />
          </Card>
          {i.can_edit && <Card title="Upraviť nedostatok"><EditIssueForm issue={i} members={members} suppliers={suppliers.filter((s) => s.is_active && s.kind !== "supplier").map((s) => ({ id: s.id, label: s.name }))} /></Card>}
        </div>
        <div className="flex min-w-0 flex-col gap-6">
        <Card title="Postup">
          <dl className="mb-4 grid gap-3 text-sm">
            {row("Odstránenie nahlásil", i.resolved_at && `${i.resolved_by_name} · ${formatDateTime(i.resolved_at)}`)}
            {row("Ako bol odstránený", i.resolution_note)}
            {row("Overil", i.verified_at && `${i.verified_by_name} · ${formatDateTime(i.verified_at)}`)}
          </dl>
          <div className="flex flex-wrap gap-2">
            {i.can_resolve && <IssueTextStep issueId={i.id} version={i.version} step="resolve" label="Nahlásiť odstránenie" variant="primary"
              field="note" fieldLabel="Ako bol nedostatok odstránený" submit="Odoslať na overenie" />}
            {i.can_verify && <ActionButton action={issueStep} fields={{ ...v, step: "accept" }} variant="primary" confirm="Potvrdiť, že nedostatok je odstránený?">Potvrdiť odstránenie</ActionButton>}
            {i.can_verify && <IssueTextStep issueId={i.id} version={i.version} step="reject" label="Vrátiť" field="reason" fieldLabel="Prečo nie je odstránený" submit="Vrátiť na dopracovanie" />}
            {i.can_cancel && <IssueTextStep issueId={i.id} version={i.version} step="cancel" label="Zrušiť" field="reason" fieldLabel="Dôvod zrušenia" submit="Zrušiť nedostatok" />}
          </div>
          {i.status === "resolved" && !i.can_verify && <p className="mt-3 text-xs text-slate-500">Odstránenie overuje stavbyvedenie; kto ho nahlásil, nemôže ho sám potvrdiť.</p>}
        </Card>
        {send && (
          <Card title="Poslať subdodávateľovi">
            <p className="mb-3 text-sm text-slate-600">Dostane popis s fotkami a cez odkaz nahlási odstránenie alebo termín.</p>
            <SendPanel kind="quality_issue" subjectId={i.id} options={send} openLabel="Poslať nedostatok" />
            <SendHistory items={send.history} />
          </Card>
        )}
        </div>
      </div>
    </>
  );
}
