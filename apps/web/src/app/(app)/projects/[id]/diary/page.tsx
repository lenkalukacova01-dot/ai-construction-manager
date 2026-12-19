import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { formatDate, formatNumber } from "@/lib/i18n";
import { WEATHER_LABEL, type DiaryEntry } from "@/lib/types-diary";
import { Badge, Card, EmptyState } from "@/components/ui";
import { DiaryForm } from "@/components/diary-form";
import { loadProject } from "../context";

export const metadata: Metadata = { title: "Stavebný denník" };

export default async function DiaryPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { may } = await loadProject(id);
  if (!may("diary.read")) notFound();
  const entries = await api<DiaryEntry[]>(`/projects/${id}/diary`, { query: { limit: "400" } });
  const canWrite = may("diary.write");
  const unsigned = entries.filter((e) => e.status === "draft").length;
  return (
    <div className="grid gap-6">
      {canWrite && (
        <details className="rounded-xl border border-slate-200 bg-white shadow-sm" open={entries.length === 0}>
          <summary className="cursor-pointer px-5 py-3 font-semibold text-slate-900">Nový denný záznam</summary>
          <div className="border-t border-slate-100 p-5"><DiaryForm projectId={id} /></div>
        </details>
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
  );
}
