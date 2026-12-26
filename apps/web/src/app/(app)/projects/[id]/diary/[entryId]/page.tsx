import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { formatDate, formatDateTime, formatNumber } from "@/lib/i18n";
import { WEATHER_LABEL, type DiaryEntryDetail } from "@/lib/types-diary";
import { Alert, Badge, Card } from "@/components/ui";
import { ActionButton } from "@/components/action-button";
import { AddendumForm, DiaryForm } from "@/components/diary-form";
import { DiarySignForm } from "@/components/diary-sign-form";
import { InkImage } from "@/components/signature-pad";
import { PhotoUpload } from "@/components/photo-upload";
import { deleteDiaryEntry, deletePhoto } from "../../../../diary-actions";
import { loadProject } from "../../context";

export const metadata: Metadata = { title: "Denný záznam" };

function Section({ label, text }: { label: string; text: string | null }) {
  if (!text) return null;
  return <div><dt className="text-xs font-semibold uppercase text-slate-500">{label}</dt><dd className="mt-1 whitespace-pre-line text-sm text-slate-800">{text}</dd></div>;
}

export default async function DiaryEntryPage({ params }: { params: Promise<{ id: string; entryId: string }> }) {
  const { id, entryId } = await params;
  const { may } = await loadProject(id);
  if (!may("diary.read") || !/^[0-9a-f-]{36}$/.test(entryId)) notFound();
  let e: DiaryEntryDetail;
  try {
    e = await api<DiaryEntryDetail>(`/diary/${entryId}`);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) notFound();
    throw err;
  }
  if (e.project_id !== id) notFound();
  const meta = [e.weather && WEATHER_LABEL[e.weather],
    e.temperature_min !== null || e.temperature_max !== null ? `${formatNumber(e.temperature_min, 1)} až ${formatNumber(e.temperature_max, 1)} °C` : null,
    e.workers_count !== null ? `${e.workers_count} pracovníkov` : null].filter(Boolean).join(" · ");

  return (
    <div className="grid gap-6">
      <Link href={`/projects/${id}/diary`} className="text-sm text-accent-700 hover:underline">← Späť na denník</Link>
      <Card title={`Denný záznam ${formatDate(e.entry_date)}`}
        actions={e.status === "signed" ? <Badge tone="ok">Podpísané</Badge> : <Badge tone="warn">Návrh</Badge>}>
        {e.status === "signed" && (
          <div className="mb-4"><Alert tone="info">Podpísal(a) {e.signed_by_name ?? "—"} dňa {formatDateTime(e.signed_at as string)}. {e.can_correct ? `Chybu môžete opraviť do ${formatDateTime(e.correctable_until as string)}, potom už iba doplnkom.` : "Záznam je uzamknutý, opravy sa zapisujú ako doplnky."}{e.revisions.length > 0 && " Záznam bol po podpise opravený, pôvodné znenie je v histórii opráv."}</Alert>
            {e.signature && <InkImage data={e.signature} alt={`Vlastnoručný podpis: ${e.signed_by_name ?? ""}`} className="mt-3 max-h-24 max-w-60 rounded-lg bg-surface object-contain p-2" />}
          </div>
        )}
        {e.can_edit ? <DiaryForm projectId={id} entry={e} /> : (
          <dl className="grid gap-4">
            {meta && <p className="text-sm text-slate-600">{meta}</p>}
            <Section label="Vykonané práce" text={e.work_description} />
            <Section label="Materiál a dodávky" text={e.materials} />
            <Section label="Mechanizmy" text={e.machinery} />
            <Section label="Kontroly a zápisy dozoru" text={e.inspections} />
            <Section label="Udalosti, prekážky, úrazy" text={e.events} />
          </dl>
        )}
        <p className="mt-4 text-xs text-slate-500">Zapísal(a): {e.author_name ?? "—"}</p>
        {e.can_edit && (
          <div className="mt-4 border-t border-slate-100 pt-4">
            <ActionButton action={deleteDiaryEntry} variant="ghost" fields={{ project_id: id, entry_id: e.id }} confirm="Zmazať nepodpísaný záznam?">Zmazať návrh</ActionButton>
          </div>
        )}
      </Card>
      {e.can_correct && (
        <Card title="Oprava podpísaného záznamu">
          <details key={e.version}>
            <summary className="flex min-h-11 cursor-pointer items-center text-sm font-semibold text-accent-700">Opraviť chybu v zázname</summary>
            <p className="mb-4 mt-2 text-sm text-slate-600">Upravte údaje, uveďte dôvod a podpíšte sa znova. Pôvodné znenie aj s podpisom zostane v histórii.</p>
            <DiaryForm projectId={id} entry={e} correction />
          </details>
        </Card>
      )}
      {e.can_sign && <Card title="Podpis denného záznamu"><DiarySignForm key={e.version} projectId={id} entryId={e.id} version={e.version} /></Card>}
      {(e.photos.length > 0 || e.can_edit || e.can_add_addendum) && (
        <Card title={`Fotky (${e.photos.length})`}>
          {e.photos.length > 0 && (
            <ul className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
              {e.photos.map((ph) => (
                <li key={ph.id} className="flex flex-col gap-1">
                  {ph.url ? (
                    <a href={ph.url} target="_blank" rel="noopener noreferrer" className="block overflow-hidden rounded-lg border border-slate-200">
                      {/* eslint-disable-next-line @next/next/no-img-element -- krátkodobá podpísaná URL z úložiska */}
                      <img src={ph.url} alt={ph.caption ?? ph.file_name} className="aspect-[4/3] w-full object-cover" loading="lazy" />
                    </a>
                  ) : <div className="flex aspect-[4/3] items-center justify-center rounded-lg bg-slate-100 text-xs text-slate-500">náhľad nedostupný</div>}
                  <p className="text-xs text-slate-700">{ph.caption ?? ph.file_name}</p>
                  <p className="text-[11px] text-slate-500">{ph.author_name ?? "—"} · {formatDateTime(ph.created_at)}{ph.after_signing && " · pridané po podpise"}</p>
                  <Link href={`/projects/${id}/diary/${e.id}/photos/${ph.id}`} className="text-xs font-medium text-accent-700 underline">AI kontrola fotky</Link>
                  {e.can_edit && <ActionButton action={deletePhoto} variant="ghost" pendingText="…" confirm="Zmazať fotku?" fields={{ project_id: id, photo_id: ph.id }}>Zmazať</ActionButton>}
                </li>
              ))}
            </ul>
          )}
          {(e.can_edit || e.can_add_addendum) && <PhotoUpload projectId={id} entryId={e.id} signed={e.status === "signed"} />}
        </Card>
      )}
      {e.revisions.length > 0 && (
        <Card title={`História opráv (${e.revisions.length})`}>
          <ol className="flex flex-col gap-3">
            {e.revisions.map((r) => (
              <li key={r.id} className="rounded-lg bg-slate-50 p-3">
                <p className="text-sm text-slate-800"><strong>Dôvod opravy:</strong> {r.reason}</p>
                <p className="mt-1 text-xs text-slate-500">Opravil(a) {r.created_by_name ?? "—"} · {formatDateTime(r.created_at)}</p>
                <details className="mt-2">
                  <summary className="cursor-pointer text-sm font-medium text-accent-700">Znenie pred opravou</summary>
                  <dl className="mt-3 grid gap-3">
                    <p className="text-sm text-slate-600">{[formatDate(r.content.entry_date), r.content.weather && WEATHER_LABEL[r.content.weather],
                      r.content.temperature_min !== null || r.content.temperature_max !== null ? `${r.content.temperature_min ?? "—"} až ${r.content.temperature_max ?? "—"} °C` : null,
                      r.content.workers_count !== null ? `${r.content.workers_count} pracovníkov` : null].filter(Boolean).join(" · ")}</p>
                    <Section label="Vykonané práce" text={r.content.work_description} />
                    <Section label="Materiál a dodávky" text={r.content.materials} />
                    <Section label="Mechanizmy" text={r.content.machinery} />
                    <Section label="Kontroly a zápisy dozoru" text={r.content.inspections} />
                    <Section label="Udalosti, prekážky, úrazy" text={r.content.events} />
                  </dl>
                  <p className="mt-3 text-xs text-slate-500">Podpísal(a) {r.signed_by_name ?? "—"} · {formatDateTime(r.signed_at)}</p>
                  {r.signature && <InkImage data={r.signature} alt={`Pôvodný podpis: ${r.signed_by_name ?? ""}`} className="mt-2 max-h-20 max-w-52 rounded-lg bg-surface object-contain p-2" />}
                </details>
              </li>
            ))}
          </ol>
        </Card>
      )}
      {(e.addenda.length > 0 || e.can_add_addendum) && (
        <Card title={`Doplnky a opravy (${e.addenda.length})`}>
          {e.addenda.length > 0 && (
            <ol className="mb-4 flex flex-col gap-3">
              {e.addenda.map((a) => (
                <li key={a.id} className="rounded-lg bg-slate-50 p-3">
                  <p className="whitespace-pre-line text-sm text-slate-800">{a.text}</p>
                  <p className="mt-1 text-xs text-slate-500">{a.author_name ?? "—"} · {formatDateTime(a.created_at)}</p>
                </li>
              ))}
            </ol>
          )}
          {e.can_add_addendum && <AddendumForm projectId={id} entryId={e.id} />}
        </Card>
      )}
    </div>
  );
}
