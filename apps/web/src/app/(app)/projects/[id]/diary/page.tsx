import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { formatDate, formatDateTime, formatNumber } from "@/lib/i18n";
import type { VoiceInfo } from "@/lib/types-diary-voice";
import { WEATHER_LABEL, type DiaryEntry, type Share } from "@/lib/types-diary";
import { Badge, Button, Card, EmptyState, Field, Input, cx } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { ActionButton } from "@/components/action-button";
import { DiaryComposer } from "@/components/diary-composer";
import { ShareForm } from "@/components/share-form";
import { revokeShare } from "../../../diary-actions";
import { loadProject } from "../context";

export const metadata: Metadata = { title: "Stavebný denník" };

export default async function DiaryPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { may, project, meId, membership } = await loadProject(id);
  if (!may("diary.read")) notFound();
  const canShare = may("diary.share");
  const canWrite = may("diary.write");
  const [entries, shares, voice, people] = await Promise.all([
    api<DiaryEntry[]>(`/projects/${id}/diary`, { query: { limit: "400" } }),
    canShare ? api<Share[]>(`/projects/${id}/diary/shares`) : Promise.resolve([]),
    canWrite ? api<VoiceInfo>(`/projects/${id}/diary/voice`) : null,
    canWrite && may("tasks.manage") ? api<{ user_id: string; full_name: string }[]>(`/projects/${id}/tasks/assignable`) : [],
  ]);
  const unsigned = entries.filter((e) => e.status === "draft").length;
  return (
    <div className="grid gap-6">
      <div className={cx("grid items-start gap-6", voice && "xl:grid-cols-2")}>
      {voice && (
        <ActionCard title="Nový denný záznam" className="xl:order-2">
          <DiaryComposer projectId={id} voice={voice} people={people} phone={{ key: `${meId}:${membership.organization_id}`, project: project.name }} />
        </ActionCard>
      )}
      <Card title={`Denné záznamy (${entries.length})`} actions={unsigned > 0 ? <Badge tone="warn">Nepodpísané: {unsigned}</Badge> : undefined}>
        {entries.length === 0 ? <EmptyState title="Denník je zatiaľ prázdny" text="Denný záznam po podpise stavbyvedúcim už nie je možné meniť, opravy sa zapisujú ako doplnky." /> : (
          <ul className="divide-y divide-slate-100">
            {entries.map((e) => (
              <li key={e.id}>
                <Link href={`/projects/${id}/diary/${e.id}`} className="flex flex-wrap items-start gap-3 py-3 hover:bg-slate-50">
                  <span className="w-28 shrink-0 font-semibold text-slate-900">{formatDate(e.entry_date)}</span>
                  <span className="min-w-0 flex-1">
                    <span className="line-clamp-2 text-sm text-slate-700">{e.work_description}</span>
                    <span className="mt-0.5 block text-xs text-slate-500">
                      {[e.weather && WEATHER_LABEL[e.weather],
                        e.temperature_min !== null || e.temperature_max !== null ? `${formatNumber(e.temperature_min, 1)} až ${formatNumber(e.temperature_max, 1)} °C` : null,
                        e.workers_count !== null ? `${e.workers_count} pracovníkov` : null,
                        e.addenda_count ? `doplnky: ${e.addenda_count}` : null].filter(Boolean).join(" · ")}
                    </span>
                  </span>
                  {e.status === "signed" ? <Badge tone="ok">Podpísané</Badge> : <Badge tone="warn">Návrh</Badge>}
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
      </div>
      <div className="grid gap-6 xl:grid-cols-3">
        <Card title="Export do PDF">
          <form action={`/projects/${id}/diary/export`} method="get" className="flex flex-col gap-3">
            <div className="grid grid-cols-2 gap-3">
              <Field label="Od" name="exp_from"><Input id="exp_from" name="date_from" type="date" /></Field>
              <Field label="Do" name="exp_to"><Input id="exp_to" name="date_to" type="date" /></Field>
            </div>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" name="signed_only" className="h-4 w-4" /> Iba podpísané záznamy</label>
            <div><Button type="submit" variant="secondary">Stiahnuť PDF</Button></div>
          </form>
        </Card>
        {canShare && (
          <>
            <Card title="Zdieľať odkazom"><ShareForm projectId={id} /></Card>
            <Card title={`Zdieľacie odkazy (${shares.length})`}>
              {shares.length === 0 ? <p className="text-sm text-slate-500">Zatiaľ žiadne.</p> : (
                <ul className="divide-y divide-slate-100">
                  {shares.map((s) => (
                    <li key={s.id} className="flex flex-wrap items-start gap-2 py-2">
                      <div className="min-w-0 flex-1 text-sm">
                        <p className="font-medium text-slate-900">{s.label}</p>
                        <p className="text-xs text-slate-500">
                          {s.date_from || s.date_to ? `${formatDate(s.date_from) || "začiatok"} – ${formatDate(s.date_to) || "doteraz"} · ` : ""}
                          {s.active ? `platí do ${formatDateTime(s.expires_at)}` : s.revoked_at ? "zrušený" : "platnosť skončila"}
                          {" · "}otvorený {s.access_count}×{s.last_accessed_at ? `, naposledy ${formatDateTime(s.last_accessed_at)}` : ""}
                        </p>
                      </div>
                      {s.active ? (
                        <ActionButton action={revokeShare} variant="ghost" pendingText="…" confirm="Zrušiť odkaz? Prestane okamžite fungovať."
                          fields={{ project_id: id, share_id: s.id }}>Zrušiť</ActionButton>
                      ) : <Badge>neaktívny</Badge>}
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </>
        )}
      </div>
    </div>
  );
}
