import type { Metadata } from "next";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { ISSUE_LABEL, KIND_LABEL, REVIEW_LABEL, type ReviewEvent, type SyncIssue } from "@/lib/types-panel";
import { Badge, Card, EmptyState, PageHeader } from "@/components/ui";
import { ActionButton } from "@/components/action-button";
import { PanelNav } from "@/components/panel-nav";
import { EventFix } from "@/components/panel-forms";
import { resolveSyncIssue } from "../../panel-actions";
import { navCounts, panelPage } from "../data";

export const metadata: Metadata = { title: "Záznamy na kontrolu" };

export default async function ReviewPage() {
  const { m, base, overview } = await panelPage();
  const [events, issues, o] = await Promise.all([api<ReviewEvent[]>(`${base}/review`), api<SyncIssue[]>(`${base}/sync-issues`), overview()]);
  return (
    <>
      <PageHeader title="Záznamy na kontrolu" subtitle="Kým ich nepotvrdíte, do hodín sa nepočítajú" />
      <PanelNav m={m} active="review" counts={navCounts(o)} />
      <div className="grid gap-6">
        <Card title={`Sporné záznamy (${events.length})`}>
          {events.length === 0 ? <EmptyState title="Nič nečaká na kontrolu" text="Sporné príchody a odchody z tabletov sa ukážu tu." /> : (
            <ul className="divide-y divide-slate-100">
              {events.map((e) => (
                <li key={e.id} className="flex flex-wrap items-start gap-4 py-3 text-sm">
                  <div className="min-w-56 flex-1">
                    <p className="font-semibold">{e.employee_name} · {KIND_LABEL[e.kind]}</p>
                    <p className="text-slate-600">{formatDateTime(e.occurred_at)} · {e.project_name}{e.device_name && ` · ${e.device_name}`}</p>
                    <Badge tone="warn">{e.status === "review" ? REVIEW_LABEL[e.review_reason ?? ""] ?? "Na kontrolu" : ISSUE_LABEL[e.issue ?? ""] ?? "Skontrolovať"}</Badge>
                  </div>
                  {e.can_correct && <EventFix eventId={e.id} at={e.occurred_at} review={e.status === "review"} />}
                </li>
              ))}
            </ul>
          )}
        </Card>
        {issues.length > 0 && (
          <Card title={`Nezaradené z režimu bez signálu (${issues.length})`}>
            <p className="mb-2 text-sm text-slate-600">Tieto záznamy server nevedel priradiť. Ak platia, doplňte ich v časti Smeny z tabletov a tu ich označte za vybavené.</p>
            <ul className="divide-y divide-slate-100">
              {issues.map((i) => (
                <li key={i.id} className="flex flex-wrap items-center gap-4 py-3 text-sm">
                  <div className="min-w-56 flex-1"><p className="font-semibold">{i.kind ? KIND_LABEL[i.kind] : "Záznam"}{i.occurred_at && ` · ${formatDateTime(i.occurred_at)}`}</p>
                    <p className="text-slate-600">{i.project_name} · {i.device_name} · {i.message}</p></div>
                  <ActionButton action={resolveSyncIssue} fields={{ issue_id: i.id }}>Vybavené</ActionButton>
                </li>
              ))}
            </ul>
          </Card>
        )}
      </div>
    </>
  );
}
