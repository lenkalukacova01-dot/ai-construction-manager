import type { Metadata } from "next";
import Link from "next/link";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { formatDateTime, formatMoney } from "@/lib/i18n";
import type { PendingApproval } from "@/lib/types-changes";
import { Card, EmptyState, PageHeader } from "@/components/ui";

export const metadata: Metadata = { title: "Na schválenie" };

export default async function ApprovalsPage() {
  const { membership } = await getActiveMembership();
  const items = await api<PendingApproval[]>(`/organizations/${membership.organization_id}/approvals`);
  return (
    <>
      <PageHeader title="Na schválenie" subtitle="Zmenové listy, pri ktorých je na rade váš krok schvaľovania." />
      <Card>
        {items.length === 0 ? <EmptyState title="Nič nečaká na vaše schválenie" text="Keď príde rad na vás, dostanete aj upozornenie." /> : (
          <ul className="divide-y divide-slate-100">
            {items.map((a) => (
              <li key={a.step_id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-3 text-sm">
                <Link className="min-w-48 flex-1 font-medium text-accent-700 hover:underline" href={`/projects/${a.project_id}/changes/${a.entity_id}`}>
                  {a.code} · {a.title}
                </Link>
                <span className="text-slate-600">{a.project_number} {a.project_name}</span>
                <span className="tabular-nums font-medium">{formatMoney(a.total_net, a.currency)}</span>
                {a.days_extension !== 0 && <span className="text-slate-600">{a.days_extension > 0 ? "+" : ""}{a.days_extension} dní</span>}
                <span className="w-full text-xs text-slate-500">
                  Krok {a.step_position}/{a.steps_total}: {a.step_label} · odoslal {a.submitted_by_name ?? "—"}{a.submitted_at && ` · ${formatDateTime(a.submitted_at)}`}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}
