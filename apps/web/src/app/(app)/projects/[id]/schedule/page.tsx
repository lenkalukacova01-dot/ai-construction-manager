import { cardTable, Rows } from "@/components/data-table";
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { formatDate, formatNumber } from "@/lib/i18n";
import { ACTIVITY_STATUS_LABEL, ACTIVITY_STATUS_TONE, type Schedule } from "@/lib/types-schedule";
import { Alert, Badge, Card, EmptyState } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { ActionButton } from "@/components/action-button";
import { GanttChart } from "@/components/gantt-chart";
import { ActivityEditor, ActivityForm, DependencyForm, PhaseForm } from "@/components/schedule-forms";
import { deleteActivity, deleteDependency, deletePhase, reschedule, setBaseline } from "@/app/(app)/schedule-actions";
import { loadProject } from "../context";
import { CalendarSubscription } from "@/components/link-forms";
import type { Absence, CalendarLink } from "@/lib/types-links";
import { ExportLink } from "@/components/export-link";

export const metadata: Metadata = { title: "Harmonogram stavby" };

function Stat({ label, value, tone }: { label: string; value: string; tone?: "crit" | "warn" }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-surface px-4 py-3">
      <p className="text-xs text-slate-500">{label}</p>
      <p className={tone === "crit" ? "text-lg font-semibold text-crit-600" : tone === "warn" ? "text-lg font-semibold text-warn-600" : "text-lg font-semibold text-slate-900"}>{value}</p>
    </div>
  );
}

export default async function SchedulePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { may } = await loadProject(id);
  if (!may("schedule.read")) notFound();
  const s = await api<Schedule>(`/projects/${id}/schedule`);
  const manage = s.can_manage;
  const people = manage && may("tasks.manage")
    ? await api<{ user_id: string; full_name: string }[]>(`/projects/${id}/tasks/assignable`)
    : [];
  const [away, calendar] = await Promise.all([
    manage ? api<Absence[]>(`/projects/${id}/schedule/absences`) : Promise.resolve([] as Absence[]),
    api<CalendarLink>(`/projects/${id}/schedule/calendar-link`),
  ]);
  const absent = (activityId: string) => away.filter((x) => x.activity_id === activityId);
  const awayCount = new Set(away.map((x) => x.activity_id)).size;
  const today = new Date().toISOString().slice(0, 10);
  const name = new Map(s.activities.map((a) => [a.id, `${a.code ? a.code + " " : ""}${a.name}`]));
  const hasBaseline = s.activities.some((a) => a.baseline_start);

  return (
    <div className="flex flex-col gap-6">
      {s.activities.length > 0 && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          <Stat label="Začiatok" value={formatDate(s.project_start)} />
          <Stat label="Koniec podľa nadväzností" value={formatDate(s.project_finish)}
            tone={s.finish_vs_deadline_days !== null && s.finish_vs_deadline_days > 0 ? "crit" : undefined} />
          <Stat label="Plnenie (vážené trvaním)" value={s.progress_pct === null ? "—" : `${formatNumber(s.progress_pct, 2)} %`} />
          <Stat label="Činnosti na kritickej ceste" value={String(s.critical_path.length)} />
          <Stat label="Nedodržané nadväznosti" value={String(s.conflicts)} tone={s.conflicts ? "warn" : undefined} />
          <Stat label="Po termíne" value={String(s.overdue)} tone={s.overdue ? "crit" : undefined} />
        </div>
      )}
      {s.revised_end && (
        <p className="text-sm text-slate-600">
          Termín dokončenia: <strong>{formatDate(s.revised_end)}</strong>
          {s.extension_days !== 0 && <> (zmluvne {formatDate(s.contract_end)}, {s.extension_days > 0 ? "+" : ""}{s.extension_days} dní zo schválených zmenových listov)</>}
          {s.finish_vs_deadline_days !== null && (s.finish_vs_deadline_days > 0
            ? <span className="text-crit-600"> · harmonogram končí o {s.finish_vs_deadline_days} dní neskôr</span>
            : <span> · rezerva {-s.finish_vs_deadline_days} dní</span>)}
        </p>
      )}
      {s.conflicts > 0 && (
        <Alert tone="warn">
          {s.conflicts === 1 ? "Jedna činnosť začína" : `${s.conflicts} činnosti začínajú`} skôr, než to dovoľujú nadväznosti.
          {manage ? " Môžete ich posunúť tlačidlom „Posunúť termíny podľa nadväzností“ (trvanie sa zachová)." : ""}
        </Alert>
      )}

      {awayCount > 0 && (
        <Alert tone="warn">Zodpovedná osoba má počas činnosti schválenú neprítomnosť. Týka sa to {awayCount === 1 ? "jednej činnosti" : `${awayCount} činností`}, dátumy sú v tabuľke. Určte zástup alebo posuňte termín.</Alert>
      )}

      {s.activities.length > 0 && (
        <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
          <ExportLink href={`/exports/file/schedule/${id}`}>Harmonogram v PDF</ExportLink>
          <ExportLink href={`/exports/file/calendar/${id}`}>Súbor do kalendára (iCal)</ExportLink>
          <span className="text-slate-500">Súbor sa po zmene termínov sám neaktualizuje. Na to slúži odber v kalendári nižšie.</span>
        </p>
      )}
      <Card title="Ganttov diagram" actions={manage && s.activities.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {s.conflicts > 0 && <ActionButton action={reschedule} fields={{ project_id: id }} pendingText="Posúvam…">Posunúť termíny podľa nadväzností</ActionButton>}
          <ActionButton action={setBaseline} fields={{ project_id: id }} variant="ghost" pendingText="Ukladám…"
            confirm={hasBaseline ? "Prepísať doterajší základný plán aktuálnymi termínmi?" : undefined}>
            {hasBaseline ? "Aktualizovať základný plán" : "Uložiť základný plán"}
          </ActionButton>
        </div>
      )}>
        {s.activities.length === 0
          ? <EmptyState title="Harmonogram je prázdny" text={manage ? "Pridajte etapy a činnosti vo formulároch nižšie." : "Vedenie stavby zatiaľ harmonogram nezostavilo."} />
          : <GanttChart schedule={s} today={today} />}
      </Card>

      {s.activities.length > 0 && (
        <Card title={`Činnosti (${s.activities.length})`}>
          <div className="overflow-x-auto">
            <table {...cardTable("w-full text-sm", "Činnosť", "!Termín", "Dni", "Rezerva", "+Plnenie", "!Stav", "Zodpovedá", "Úlohy")}>
              <thead className="text-left text-xs text-slate-500">
                <tr className="border-b border-slate-200">
                  <th className="py-2 pr-3 font-medium">Činnosť</th><th className="py-2 pr-3 font-medium">Termín</th>
                  <th className="py-2 pr-3 text-right font-medium">Dni</th><th className="py-2 pr-3 text-right font-medium">Rezerva</th>
                  <th className="py-2 pr-3 text-right font-medium">Plnenie</th><th className="py-2 pr-3 font-medium">Stav</th>
                  <th className="py-2 pr-3 font-medium">Zodpovedá</th><th className="py-2 font-medium">Úlohy</th>
                </tr>
              </thead>
              <Rows>
                {s.activities.map((a) => (
                  <tr key={a.id} className="border-b border-slate-100 align-top">
                    <td className="py-2 pr-3">
                      <div className="font-medium text-slate-900">
                        {a.critical && <span className="mr-1 rounded bg-red-50 px-1 text-[10px] font-bold text-crit-600 ring-1 ring-red-200">K</span>}
                        {a.code && <span className="text-slate-400">{a.code} </span>}{a.name}{a.is_milestone && <span className="ml-1 text-xs text-slate-500">(míľnik)</span>}
                      </div>
                      {a.conflict && a.early_start && <p className="text-xs text-warn-600">Podľa nadväzností najskôr {formatDate(a.early_start)}</p>}
                      {a.delay_days ? <p className="text-xs text-crit-600">Oneskorenie oproti plánu {a.delay_days} d</p> : null}
                      {a.can_edit && (
                        <details className="mt-1">
                          <summary className="cursor-pointer text-xs text-accent-700">Upraviť</summary>
                          <div className="mt-2 flex flex-col gap-2">
                            <ActivityEditor projectId={id} a={a} manage={manage} />
                            {manage && <ActionButton action={deleteActivity} variant="ghost" fields={{ project_id: id, activity_id: a.id }}
                              confirm="Zmazať činnosť aj s jej nadväznosťami? Úlohy ostanú, len stratia väzbu." pendingText="Mažem…">Zmazať činnosť</ActionButton>}
                          </div>
                        </details>
                      )}
                    </td>
                    <td className="whitespace-nowrap py-2 pr-3">{formatDate(a.start_date)} – {formatDate(a.end_date)}
                      {a.overdue && <p className="text-xs font-semibold text-crit-600">Po termíne</p>}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{a.duration_days}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{a.total_float ?? "—"}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{formatNumber(a.progress_pct, 2)} %</td>
                    <td className="py-2 pr-3"><Badge tone={ACTIVITY_STATUS_TONE[a.status]}>{ACTIVITY_STATUS_LABEL[a.status]}</Badge></td>
                    <td className="py-2 pr-3">{a.responsible_name ?? a.team ?? "—"}
                      {absent(a.id).map((x) => <p key={x.date_from} className="text-xs text-warn-600">Chýba {formatDate(x.date_from)} – {formatDate(x.date_to)}</p>)}</td>
                    <td className="py-2 tabular-nums">{a.open_tasks || "—"}</td>
                  </tr>
                ))}
              </Rows>
            </table>
          </div>
        </Card>
      )}

      {s.activities.length > 0 && <Card title="Odber v kalendári"><CalendarSubscription projectId={id} link={calendar} /></Card>}

      <div className="grid gap-6 xl:grid-cols-3">
        {manage && <ActionCard title="Nová činnosť"><ActivityForm projectId={id} phases={s.phases} people={people} /></ActionCard>}
        <Card title={`Nadväznosti (${s.dependencies.length})`}>
          {s.dependencies.length === 0 ? <p className="text-sm text-slate-500">Zatiaľ žiadne. Nadväznosť určuje, čo musí byť hotové skôr, než začne ďalšia činnosť.</p> : (
            <ul className="mb-4 divide-y divide-slate-100 text-sm">
              {s.dependencies.map((d) => (
                <li key={d.id} className="flex items-center justify-between gap-2 py-2">
                  <span>{name.get(d.predecessor_id)} → {name.get(d.successor_id)}{d.lag_days ? <span className="text-slate-500"> ({d.lag_days > 0 ? "+" : ""}{d.lag_days} d)</span> : null}</span>
                  {manage && <ActionButton action={deleteDependency} variant="ghost" fields={{ project_id: id, dependency_id: d.id }} pendingText="…">Zmazať</ActionButton>}
                </li>
              ))}
            </ul>
          )}
          {manage && s.activities.length > 1 && <div className="mt-2 border-t border-slate-100 pt-4"><DependencyForm projectId={id} activities={s.activities} /></div>}
        </Card>
        {manage && (
          <Card title={`Etapy (${s.phases.length})`}>
            <ul className="mb-4 divide-y divide-slate-100 text-sm">
              {s.phases.map((p) => (
                <li key={p.id} className="flex items-center justify-between gap-2 py-2">
                  <span>{p.name} <span className="text-slate-500">({s.activities.filter((a) => a.phase_id === p.id).length})</span></span>
                  <ActionButton action={deletePhase} variant="ghost" fields={{ project_id: id, phase_id: p.id }} pendingText="…">Zmazať</ActionButton>
                </li>
              ))}
            </ul>
            <PhaseForm projectId={id} />
          </Card>
        )}
      </div>
    </div>
  );
}
