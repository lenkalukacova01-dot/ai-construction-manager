import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/i18n";
import { hm, ISSUE_HELP, ISSUE_LABEL, KIND_LABEL, REVIEW_LABEL, type ShiftDetail, type ShiftEvent } from "@/lib/types-panel";
import { Alert, Badge, Card, cx, PageHeader } from "@/components/ui";
import { Dl } from "@/components/data-table";
import { ActionButton } from "@/components/action-button";
import { clock, PanelNav } from "@/components/panel-nav";
import { AddEventForm, EventFix } from "@/components/panel-forms";
import { recalculateShift } from "../../../panel-actions";
import { panelPage, uuid } from "../../data";

export const metadata: Metadata = { title: "Smena" };
const PHOTO: Record<ShiftEvent["photo_status"], string | null> = {
  none: null, stored: null, expected: "Fotka sa ešte neodoslala", missing: "Bez fotky", deleted: "Fotka zmazaná po lehote",
};
const FIX = { add: "Doplnené", void: "Zneplatnené", move: "Zmenený čas", confirm: "Potvrdené" } as const;

export default async function ShiftPage({ params }: { params: Promise<{ id: string }> }) {
  const { projects } = await panelPage();
  const id = uuid((await params).id);
  if (!id) notFound();
  const s = await api<ShiftDetail>(`/attendance/panel/shifts/${id}`).catch((e) => { if (e instanceof ApiError && e.status === 404) notFound(); throw e; });
  const sites = s.can_correct ? await projects() : [];
  return (
    <>
      <PageHeader title={`${s.employee_name}, ${formatDate(s.work_date)}`} subtitle={s.projects} />
      <PanelNav active="shifts" />
      {s.issue && <div className="mb-6"><Alert tone="warn"><b>{ISSUE_LABEL[s.issue] ?? "Smena potrebuje kontrolu"}.</b> {ISSUE_HELP[s.issue]}</Alert></div>}
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex min-w-0 flex-col gap-6 xl:col-span-2">
          <Card title="Záznamy">
            <ol className="divide-y divide-slate-100">
              {s.events.map((e) => (
                <li key={e.id} className="flex flex-wrap items-start gap-x-4 gap-y-2 py-3 text-sm">
                  <span className={cx("w-14 text-lg font-bold tabular-nums", e.status === "void" && "text-slate-400 line-through")}>{clock(e.occurred_at)}</span>
                  <div className="min-w-48 flex-1">
                    <p className={cx("font-semibold", e.status === "void" && "text-slate-400 line-through")}>{KIND_LABEL[e.kind]}{e.to_project_name && `: ${e.to_project_name}`}</p>
                    <p className="text-xs text-slate-500">{e.project_name} · {e.source === "correction" ? `doplnil(a) ${e.author_name ?? "kancelária"}` : e.device_name}{e.is_offline && " · bez signálu"}</p>
                    <span className="mt-1 flex flex-wrap gap-1">
                      {e.status === "void" && <Badge>Neplatí</Badge>}
                      {e.status === "review" && <Badge tone="warn">{REVIEW_LABEL[e.review_reason ?? ""] ?? "Na kontrolu"}</Badge>}
                      {e.status !== "void" && e.issue && <Badge tone="warn">{ISSUE_LABEL[e.issue] ?? "Skontrolovať"}</Badge>}
                      {PHOTO[e.photo_status] && <Badge>{PHOTO[e.photo_status]}</Badge>}
                    </span>
                  </div>
                  {e.photo_status === "stored" && s.can_see_photos && <a className="inline-flex min-h-11 items-center font-semibold text-accent-700 hover:underline" href={`/attendance/photo/${e.id}`} target="_blank" rel="noreferrer">Zobraziť fotku</a>}
                  {s.can_correct && e.status !== "void" && <EventFix eventId={e.id} at={e.occurred_at} review={e.status === "review"} />}
                </li>
              ))}
            </ol>
            {s.events.some((e) => e.photo_status === "stored") && s.can_see_photos && <p className="mt-3 text-xs text-slate-500">Každé zobrazenie fotky sa zapíše s vaším menom.</p>}
          </Card>
          {s.corrections.length > 0 && (
            <Card title="História opráv">
              <ul className="flex flex-col gap-3 text-sm">
                {s.corrections.map((c, i) => <li key={i}><b>{FIX[c.action]}: {KIND_LABEL[c.kind]}</b>{" "}
                  {c.action === "move" ? `z ${formatDateTime(c.old_time)} na ${formatDateTime(c.new_time)}` : formatDateTime(c.new_time ?? c.old_time)}
                  <span className="block text-slate-600">„{c.reason}“</span><span className="block text-xs text-slate-500">{c.author_name ?? "—"}, {formatDateTime(c.created_at)}</span></li>)}
              </ul>
            </Card>
          )}
        </div>
        <div className="flex min-w-0 flex-col gap-6">
          <Card title="Súhrn">
            <Dl items={[["Príchod", clock(s.started_at)], ["Odchod", clock(s.ended_at)], ["Prestávka", s.break_minutes ? hm(s.break_minutes) : "—"], ["Odpracované", s.status === "closed" ? hm(s.minutes) : "—"],
              ["Hodiny", s.approved ? "Schválené" : s.status === "closed" ? "Čakajú na schválenie" : "—"]]} />
            <div className="mt-4 flex flex-wrap items-center gap-3">
              {s.can_correct && <ActionButton action={recalculateShift} fields={{ shift_id: s.id }}>Prepočítať</ActionButton>}
              <Link className="text-sm font-semibold text-accent-700 hover:underline" href="/attendance">Otvoriť hodiny</Link>
            </div>
          </Card>
          {s.can_correct && <Card title="Doplniť záznam"><AddEventForm employees={[]} projects={sites} employeeId={s.employee_id} projectId={s.project_id} at={s.ended_at ?? s.started_at} /></Card>}
        </div>
      </div>
    </>
  );
}
