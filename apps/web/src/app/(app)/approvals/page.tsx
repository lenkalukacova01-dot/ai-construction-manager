import type { Metadata } from "next";
import Link from "next/link";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { formatDate, formatDateTime, formatMoney } from "@/lib/i18n";
import type { Waiting } from "@/lib/types-outbound";
import { Card, EmptyState, PageHeader } from "@/components/ui";

export const metadata: Metadata = { title: "Čaká na mňa" };

/** Všetko, čo má používateľ schváliť alebo dokončiť, na jednom mieste. Rozhoduje sa na stránke konkrétnej veci. */
export default async function WaitingPage() {
  const { membership } = await getActiveMembership();
  const w = await api<Waiting>(`/organizations/${membership.organization_id}/waiting`);
  const today = new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Bratislava" });
  return (
    <>
      <PageHeader title="Čaká na mňa" subtitle="Schvaľovanie, podpisy a úlohy zo všetkých častí aplikácie" />
      {w.groups.length === 0 ? <Card><EmptyState title="Nič na vás nečaká" text="Keď príde rad na vás, dostanete aj upozornenie." /></Card> : (
        <div className="grid gap-6 xl:grid-cols-2">
          {w.groups.map((g) => (
            <Card key={g.key} title={`${g.label} (${g.count})`}>
              <ul className="-my-2 divide-y divide-slate-100">
                {g.items.map((i) => (
                  <li key={i.id} className="py-3 text-sm">
                    <div className="flex items-baseline gap-3">
                      <Link className="min-w-0 flex-1 font-medium text-accent-700 hover:underline" href={i.link}>{i.title}</Link>
                      {i.amount !== null && <span className="whitespace-nowrap font-medium tabular-nums">{formatMoney(i.amount, i.currency ?? "EUR")}</span>}
                    </div>
                    <p className="mt-0.5 text-xs text-slate-500">
                      {i.detail}{i.due && <>{i.detail && " · "}<span className={i.due < today ? "font-semibold text-crit-600" : undefined}>termín {formatDate(i.due)}</span></>}
                      {i.since && <>{(i.detail || i.due) && " · "}od {formatDateTime(i.since)}</>}
                    </p>
                  </li>
                ))}
              </ul>
              {g.count > g.items.length && <p className="mt-3 text-xs text-slate-500">Zobrazených je prvých {g.items.length}. Ďalšie sa ukážu po ich vybavení.</p>}
            </Card>
          ))}
        </div>
      )}
    </>
  );
}
