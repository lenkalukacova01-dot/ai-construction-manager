import type { Metadata } from "next";
import Link from "next/link";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { getActiveMembership } from "@/lib/session";
import { Card, EmptyState, PageHeader, cx } from "@/components/ui";
import { deleteNotification, markAllRead, markUnread, openNotification } from "../inbox-actions";

export const metadata: Metadata = { title: "Upozornenia" };

type Item = { id: string; kind: string; title: string; body: string | null; link_path: string | null; read_at: string | null; created_at: string };
const KIND: Record<string, string> = {
  leave_request: "Dovolenka", leave_decision: "Dovolenka", hr_expiry: "Platnosť dokladu", purchase_request: "Nákup",
  purchase_decision: "Nákup", approval_request: "Schvaľovanie", approval_decision: "Schvaľovanie", quality_issue: "Kvalita", safety_report: "BOZP", markup_share: "Výkres",
  quality_overdue: "Kvalita", quality_resolved: "Kvalita", drawing_version: "Výkres", schedule_late: "Harmonogram", budget_alert: "Rozpočet",
  order_late: "Nákup", order_response: "Nákup", change_response: "Zmenový list", quality_response: "Kvalita", approval_waiting: "Schvaľovanie",
};

export default async function NotificationsPage({ searchParams }: { searchParams: Promise<{ unread?: string }> }) {
  const sp = await searchParams;
  const { membership } = await getActiveMembership();
  const onlyUnread = sp.unread === "1";
  const box = await api<{ items: Item[]; unread: number }>(`/organizations/${membership.organization_id}/inbox`,
    { query: { unread_only: onlyUnread ? "true" : undefined, limit: "100" } });
  return (
    <>
      <PageHeader title="Upozornenia" subtitle={box.unread ? `Neprečítané: ${box.unread}` : "Všetko prečítané"}
        actions={box.unread > 0 ? (
          <form action={markAllRead}><button className="min-h-11 rounded-lg border border-slate-300 bg-surface px-4 text-sm font-semibold hover:bg-slate-50">Označiť všetko ako prečítané</button></form>
        ) : undefined} />
      <Card title={
        <span className="flex gap-3 text-sm font-normal">
          <Link href="/notifications" className={cx(!onlyUnread && "font-semibold text-accent-700")}>Všetky</Link>
          <Link href="/notifications?unread=1" className={cx(onlyUnread && "font-semibold text-accent-700")}>Neprečítané</Link>
        </span>
      } actions={<Link href="/settings/notifications" className="text-sm text-accent-700 hover:underline">Nastaviť e-maily</Link>}>
        {box.items.length === 0 ? (
          <EmptyState title={onlyUnread ? "Žiadne neprečítané upozornenia" : "Zatiaľ žiadne upozornenia"}
            text="Sem prídu upozornenia na dovolenky, nákupy, nedostatky, BOZP, končiace doklady a výkresy, ktoré vám niekto poslal." />
        ) : (
          <ul className="divide-y divide-slate-100">
            {box.items.map((n) => (
              <li key={n.id} className={cx("flex items-start gap-3 py-3", !n.read_at && "bg-accent-50/40")}>
                <span className={cx("mt-2 h-2.5 w-2.5 shrink-0 rounded-full", n.read_at ? "bg-transparent" : "bg-accent-600")} aria-hidden />
                <form action={openNotification} className="min-w-0 flex-1">
                  <input type="hidden" name="id" value={n.id} />
                  <input type="hidden" name="link" value={n.link_path ?? ""} />
                  <button className="w-full text-left">
                    <p className={cx("text-sm", !n.read_at && "font-semibold")}>{n.title}{!n.read_at && <span className="sr-only"> (neprečítané)</span>}</p>
                    {n.body && <p className="mt-0.5 line-clamp-2 whitespace-pre-line text-sm text-slate-600">{n.body}</p>}
                    <p className="mt-1 text-xs text-slate-500">{KIND[n.kind] ?? "Upozornenie"} · {formatDateTime(n.created_at)}</p>
                  </button>
                </form>
                <div className="flex shrink-0 gap-1">
                  {n.read_at && (
                    <form action={markUnread}><input type="hidden" name="id" value={n.id} />
                      <button className="rounded px-2 py-1 text-xs text-slate-500 hover:bg-slate-100">Neprečítané</button></form>
                  )}
                  <form action={deleteNotification}><input type="hidden" name="id" value={n.id} />
                    <button className="rounded px-2 py-1 text-xs text-slate-500 hover:bg-slate-100 hover:text-crit-600" aria-label={`Odstrániť: ${n.title}`}>Odstrániť</button></form>
                </div>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-4 text-xs text-slate-500">Prečítané upozornenia sa po 90 dňoch odstraňujú, ostatné po 180 dňoch.</p>
      </Card>
    </>
  );
}
