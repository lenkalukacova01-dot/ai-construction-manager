import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/i18n";
import { INSPECTION_KIND_LABEL, ITEM_RESULT_LABEL, ITEM_RESULT_TONE, type InspectionDetail } from "@/lib/types-quality";
import { Alert, Badge, Card, PageHeader } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { ActionButton } from "@/components/action-button";
import { AddItemForm, EditInspectionForm, ItemEvaluation } from "@/components/quality-forms";
import { completeInspection, deleteInspection, deleteItem } from "../../../quality-actions";
import { ExportLink } from "@/components/export-link";

export const metadata: Metadata = { title: "Kontrola kvality" };

export default async function InspectionPage({ params }: { params: Promise<{ inspectionId: string }> }) {
  const { inspectionId } = await params;
  if (!/^[0-9a-f-]{36}$/.test(inspectionId)) notFound();
  let ins: InspectionDetail;
  try {
    ins = await api<InspectionDetail>(`/inspections/${inspectionId}`);
  } catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 403)) notFound();
    throw e;
  }
  const pending = ins.items.filter((i) => !i.result).length;
  const nok = ins.items.filter((i) => i.result === "nok").length;
  return (
    <>
      <PageHeader title={ins.title} subtitle={`${INSPECTION_KIND_LABEL[ins.kind]} · ${formatDate(ins.inspection_date)}${ins.location ? " · " + ins.location : ""} · stavba ${ins.project_number ?? ""}`}
        actions={<><ExportLink href={`/exports/file/inspection/${ins.id}`}>Protokol v PDF</ExportLink>{ins.status === "draft" ? <Badge tone="info">Rozpracovaná</Badge> : ins.result === "ok" ? <Badge tone="ok">Bez nedostatkov</Badge> : <Badge tone="warn">S nedostatkami</Badge>}</>} />
      <p className="mb-4 text-sm"><Link className="text-accent-700 hover:underline" href={`/projects/${ins.project_id}/quality`}>← Kvalita stavby</Link></p>
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex flex-col gap-6 xl:col-span-2">
          <Card title={`Kontrolované body (${ins.items.length})`}
            actions={ins.can_edit ? <span className="text-sm text-slate-600">Nevyhodnotené: <strong>{pending}</strong></span> : undefined}>
            <ol className="divide-y divide-slate-100">
              {ins.items.map((it, n) => (
                <li key={it.id} className="flex flex-col gap-2 py-3">
                  <div className="flex items-start gap-2">
                    <span className="w-6 shrink-0 text-sm tabular-nums text-slate-400">{n + 1}.</span>
                    <span className="flex-1 text-sm font-medium text-slate-900">{it.text}</span>
                    {!ins.can_edit && it.result && <Badge tone={ITEM_RESULT_TONE[it.result]}>{ITEM_RESULT_LABEL[it.result]}</Badge>}
                    {ins.can_edit && <ActionButton action={deleteItem} fields={{ item_id: it.id }} variant="ghost" confirm="Odstrániť bod z kontroly?">✕</ActionButton>}
                  </div>
                  <div className="pl-8">
                    {ins.can_edit ? <ItemEvaluation item={it} /> : <>
                      {it.note && <p className="text-sm text-slate-600">{it.note}</p>}
                      {it.issue_id && <Link className="text-sm text-accent-700 hover:underline" href={`/quality/issues/${it.issue_id}`}>→ nedostatok</Link>}
                    </>}
                  </div>
                </li>
              ))}
            </ol>
          </Card>
          {ins.can_edit && <ActionCard title="Pridať bod"><AddItemForm inspectionId={ins.id} /></ActionCard>}
        </div>
        <div className="flex flex-col gap-6">
          <Card title="Uzavretie">
            <dl className="mb-4 grid gap-2 text-sm">
              <div><dt className="text-slate-500">Založil</dt><dd>{ins.created_by_name ?? "—"}</dd></div>
              {ins.participants && <div><dt className="text-slate-500">Účastníci</dt><dd>{ins.participants}</dd></div>}
              {ins.note && <div><dt className="text-slate-500">Poznámka</dt><dd className="whitespace-pre-line">{ins.note}</dd></div>}
              {ins.completed_at && <div><dt className="text-slate-500">Uzavrel</dt><dd>{ins.completed_by_name} · {formatDateTime(ins.completed_at)}</dd></div>}
            </dl>
            {ins.can_edit && (
              <div className="flex flex-col gap-3">
                {pending > 0 ? <Alert tone="info">Pred uzavretím vyhodnoťte všetky body.</Alert>
                  : <ActionButton action={completeInspection} fields={{ inspection_id: ins.id, version: ins.version }} variant="primary"
                    confirm={nok > 0 ? `Uzavrieť kontrolu? Z ${nok} nevyhovujúcich bodov vzniknú nedostatky s termínom 7 dní.` : "Uzavrieť kontrolu bez nedostatkov?"}>
                    Uzavrieť kontrolu</ActionButton>}
                <ActionButton action={deleteInspection} fields={{ inspection_id: ins.id, project_id: ins.project_id }} variant="ghost" confirm="Zmazať rozpracovanú kontrolu?">Zmazať kontrolu</ActionButton>
              </div>
            )}
            {!ins.can_edit && ins.status === "completed" && <p className="text-xs text-slate-500">Uzavretá kontrola je uzamknutá a nedá sa meniť.</p>}
          </Card>
          {ins.can_edit && <Card title="Údaje kontroly"><EditInspectionForm ins={ins} /></Card>}
        </div>
      </div>
    </>
  );
}
