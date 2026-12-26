import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/i18n";
import { canAny } from "@/lib/permissions";
import { getActiveMembership } from "@/lib/session";
import type { PassportOverview } from "@/lib/types-passport";
import { Badge, Card, EmptyState, PageHeader } from "@/components/ui";

export const metadata: Metadata = { title: "Pasy budov" };

export default async function PassportsPage() {
  const { membership: m } = await getActiveMembership();
  if (!canAny(m, "passport.read.all", "passport.read.assigned")) redirect("/dashboard");
  const o = await api<PassportOverview>(`/organizations/${m.organization_id}/passports`);
  return (
    <>
      <PageHeader title="Pasy budov" subtitle="Odovzdané budovy s QR kódmi, blížiace sa revízie a končiace záruky" />
      <div className="grid gap-6 xl:grid-cols-2">
        <Card title="Termíny do 60 dní">
          {o.due.length === 0 ? <EmptyState title="Žiadne blížiace sa termíny" text="Revízie a záruky, ktorým sa blíži koniec, sa ukážu tu." /> : (
            <ul className="divide-y divide-slate-100 text-sm">{o.due.map((d) => (
              <li key={`${d.asset_id}-${d.kind}`} className="flex items-start justify-between gap-3 py-3">
                <div className="min-w-0">
                  <Link href={`/passports/assets/${d.asset_id}`} className="font-semibold text-accent-700 hover:underline">{d.asset_name}</Link>
                  <p className="text-slate-500">{d.building_name}{d.location ? `, ${d.location}` : ""}</p>
                </div>
                <Badge tone={d.overdue ? "crit" : "warn"}>{d.kind === "revision" ? (d.overdue ? "Revízia zmeškaná" : "Revízia do") : "Záruka do"} {formatDate(d.due)}</Badge>
              </li>))}</ul>
          )}
        </Card>
        <Card title={`Budovy (${o.buildings.length})`}>
          {o.buildings.length === 0 ? <EmptyState title="Zatiaľ žiadny pas" text="Pas založíte na stavbe v záložke Pas budovy." /> : (
            <ul className="divide-y divide-slate-100 text-sm">{o.buildings.map((b) => (
              <li key={b.project_id} className="flex items-start justify-between gap-3 py-3">
                <div className="min-w-0">
                  <Link href={`/projects/${b.project_id}/passport`} className="font-semibold text-accent-700 hover:underline">{b.building_name}</Link>
                  <p className="text-slate-500">Stavba {b.project_number}, počet zariadení: {b.assets}, naskenované: {b.scans}×</p>
                </div>
                <Badge tone={b.is_published ? "ok" : "neutral"}>{b.is_published ? "Zverejnený" : "Nezverejnený"}</Badge>
              </li>))}</ul>
          )}
        </Card>
      </div>
    </>
  );
}
