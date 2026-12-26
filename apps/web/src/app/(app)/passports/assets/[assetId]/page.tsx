import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { formatBytes, formatDate, formatDateTime } from "@/lib/i18n";
import { ASSET_KIND, dueTone, FILE_CATEGORY, REVISION_RESULT, REVISION_TONE, todaySk, warrantyActive, type AssetDetail } from "@/lib/types-passport";
import { ActionButton } from "@/components/action-button";
import { AssetForm, DiaryPicker, PassportLabels, PassportUpload, RevisionForm } from "@/components/passport-forms";
import { Alert, Badge, Card, EmptyState, PageHeader } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { archiveAsset, deleteFile, deleteRevision, renewCode, updateFile } from "../../../passport-actions";

export const metadata: Metadata = { title: "Zariadenie v pase budovy" };

export default async function PassportAssetPage({ params }: { params: Promise<{ assetId: string }> }) {
  const { assetId } = await params;
  if (!/^[0-9a-f-]{36}$/.test(assetId)) notFound();
  let a: AssetDetail;
  try {
    a = await api<AssetDetail>(`/passport-assets/${assetId}`);
  } catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 403)) notFound();
    throw e;
  }
  const write = a.can_write && !a.archived;
  const today = todaySk();
  return (
    <>
      <PageHeader title={a.name} subtitle={[ASSET_KIND[a.kind], a.location, a.building_name].filter(Boolean).join(" · ")}
        actions={<div className="flex flex-wrap gap-2">
          {a.next_due && <Badge tone={dueTone(a.next_due)}>Revízia do {formatDate(a.next_due)}</Badge>}
          {a.warranty_until && <Badge tone={warrantyActive(a.warranty_until) ? "ok" : "neutral"}>{warrantyActive(a.warranty_until) ? "Záruka do" : "Záruka skončila"} {formatDate(a.warranty_until)}</Badge>}
        </div>} />
      <p className="mb-4 text-sm"><Link className="text-accent-700 hover:underline" href={`/projects/${a.project_id}/passport`}>← Pas budovy {a.building_name}</Link></p>
      {a.archived && <div className="mb-4"><Alert tone="warn">Zariadenie je vyradené z pasu, jeho QR kód nič nezobrazí.</Alert></div>}
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex min-w-0 flex-col gap-6 xl:col-span-2">
          <Card title={`Fotky a dokumenty (${a.files.length})`}>
            {a.files.length === 0 ? <EmptyState title="Zatiaľ žiadne súbory" text="Pridajte fotky rozvodov pred zakrytím, návod alebo záručný list." /> : (
              <ul className="grid gap-4 sm:grid-cols-2 2xl:grid-cols-3">{a.files.map((f) => (
                <li key={f.id} className="flex flex-col overflow-hidden rounded-lg border border-slate-200 text-sm">
                  <a href={f.url ?? undefined} target="_blank" rel="noreferrer" className="flex aspect-[4/3] items-center justify-center bg-slate-100">
                    {/* eslint-disable-next-line @next/next/no-img-element -- krátkodobý podpísaný odkaz úložiska */}
                    {f.url && f.mime_type.startsWith("image/") ? <img src={f.url} alt={f.caption ?? f.file_name} loading="lazy" className="h-full w-full object-cover" /> : <span className="font-semibold text-accent-700">Otvoriť PDF</span>}
                  </a>
                  <div className="flex flex-1 flex-col gap-2 p-3">
                    <p className="font-medium">{f.caption ?? f.file_name}</p>
                    <p className="text-xs text-slate-500">{FILE_CATEGORY[f.category]} · {formatBytes(f.size_bytes)}{f.from_diary ? " · z denníka" : ""}</p>
                    <div><Badge tone={f.is_public ? "ok" : "neutral"}>{f.is_public ? "Viditeľné po naskenovaní" : "Iba pre firmu"}</Badge></div>
                    {write && <div className="mt-auto flex flex-wrap gap-2">
                      <ActionButton action={updateFile} fields={{ file_id: f.id, version: f.version, is_public: String(!f.is_public) }}>{f.is_public ? "Skryť" : "Zobraziť"}</ActionButton>
                      <ActionButton action={deleteFile} fields={{ file_id: f.id }} variant="ghost" confirm={f.from_diary ? "Odobrať fotku z pasu? V denníku ostane." : "Odobrať súbor z pasu?"}>Odobrať</ActionButton>
                    </div>}
                  </div>
                </li>))}</ul>
            )}
          </Card>
          <Card title={`Revízie a servis (${a.revisions.length})`}>
            {a.revisions.length === 0 ? <EmptyState title="Zatiaľ žiadna revízia" text="Zapísané revízie a servis sa ukážu tu." /> : (
              <ul className="divide-y divide-slate-100 text-sm">{a.revisions.map((r) => (
                <li key={r.id} className="flex flex-wrap items-start justify-between gap-3 py-3">
                  <div className="min-w-0">
                    <p className="font-semibold">{r.title} <Badge tone={REVISION_TONE[r.result]}>{REVISION_RESULT[r.result]}</Badge></p>
                    <p className="text-slate-600">{formatDate(r.performed_on)}{r.performed_by ? `, ${r.performed_by}` : ""}{r.next_due ? ` · ďalší termín ${formatDate(r.next_due)}` : ""}</p>
                    {r.note && <p className="mt-1 whitespace-pre-line">{r.note}</p>}
                  </div>
                  {write && <ActionButton action={deleteRevision} fields={{ revision_id: r.id }} variant="ghost" confirm="Odstrániť tento zápis revízie?">Odstrániť</ActionButton>}
                </li>))}</ul>
            )}
          </Card>
          {write && <Card title="Údaje o zariadení"><AssetForm key={a.version} asset={a} /></Card>}
          {!write && a.internal_note && <Card title="Interná poznámka"><p className="whitespace-pre-line text-sm">{a.internal_note}</p></Card>}
        </div>
        <div className="flex min-w-0 flex-col gap-6">
          <Card title="QR kód">
            <div className="flex gap-4">
              {/* eslint-disable-next-line @next/next/no-img-element -- vygenerovaný SVG obrázok */}
              <img src={a.code.qr} alt={`QR kód: ${a.name}`} className="h-32 w-32 shrink-0 bg-white" />
              <div className="min-w-0 text-sm text-slate-600">
                <p>Naskenované: {a.code.scan_count}×{a.code.last_scan_at ? `, naposledy ${formatDateTime(a.code.last_scan_at)}` : ""}</p>
                {a.is_published && !a.archived ? <a className="mt-2 inline-block font-semibold text-accent-700 hover:underline" href={a.code.url} target="_blank" rel="noreferrer">Pozrieť očami správcu</a>
                  : <p className="mt-2">Pas zatiaľ nie je zverejnený.</p>}
              </div>
            </div>
            {!a.archived && <div className="mt-4"><PassportLabels projectId={a.project_id} assets={[a]} only /></div>}
          </Card>
          {write && <ActionCard title="Pridať fotky a dokumenty"><PassportUpload assetId={a.id} revisions={a.revisions} /></ActionCard>}
          {write && a.can_use_diary && <Card title="Prevziať fotky z denníka"><DiaryPicker assetId={a.id} /></Card>}
          {write && <ActionCard title="Zapísať revíziu alebo servis"><RevisionForm assetId={a.id} today={today} /></ActionCard>}
          {(a.can_write || a.can_publish) && <Card title="Správa">
            <div className="flex flex-wrap gap-2">
              {a.can_write && <ActionButton action={archiveAsset} fields={{ asset_id: a.id, version: a.version, archived: String(!a.archived) }}
                confirm={a.archived ? undefined : "Vyradiť zariadenie z pasu? Jeho QR kód prestane zobrazovať údaje."}>{a.archived ? "Obnoviť v pase" : "Vyradiť z pasu"}</ActionButton>}
              {a.can_publish && !a.archived && <ActionButton action={renewCode} fields={{ asset_id: a.id }} variant="ghost" confirm="Vymeniť QR kód? Už vytlačený štítok prestane fungovať.">Vymeniť kód</ActionButton>}
            </div>
          </Card>}
        </div>
      </div>
    </>
  );
}
