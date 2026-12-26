import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can, canAny } from "@/lib/permissions";
import { QUALITY_NAV_PERMISSIONS, type QualityOverview } from "@/lib/types-quality";
import { Card, EmptyState, PageHeader } from "@/components/ui";
import { IncidentList, IssueList, Tile } from "@/components/quality-lists";
import { ExportLink } from "@/components/export-link";

export const metadata: Metadata = { title: "Kvalita a BOZP" };

export default async function QualityPage() {
  const { membership: m } = await getActiveMembership();
  if (!canAny(m, ...QUALITY_NAV_PERMISSIONS)) notFound();
  const o = await api<QualityOverview>(`/organizations/${m.organization_id}/quality/overview`);
  const others = o.issues.filter((i) => !o.my_issues.some((x) => x.id === i.id));
  return (
    <>
      <PageHeader title="Kvalita a BOZP" subtitle="Nedostatky, kontroly a hlásenia zo stavieb, ku ktorým máte prístup"
        actions={<><ExportLink href="/exports/lists/issues">Nedostatky v Exceli</ExportLink>{can(m, "quality.templates.manage") && <Link className="text-sm font-semibold text-accent-700 hover:underline" href="/quality/templates">Šablóny kontrol</Link>}</>} />
      <div className="mb-6 grid grid-cols-2 gap-3 sm:gap-4 sm:grid-cols-3 xl:grid-cols-5">
        <Tile label="Otvorené nedostatky" value={o.open_issues} tone="warn" />
        <Tile label="Po termíne" value={o.overdue_issues} tone="crit" />
        <Tile label="Kritické" value={o.critical_issues} tone="crit" />
        <Tile label="Čaká na overenie" value={o.waiting_verification} />
        <Tile label="Otvorené BOZP udalosti" value={o.open_incidents} tone="warn" />
      </div>
      <div className="grid gap-6 xl:grid-cols-2">
        <div className="flex flex-col gap-6">
          <Card title={`Moje nedostatky na odstránenie (${o.my_issues.length})`}>
            {o.my_issues.length === 0 ? <EmptyState title="Nemáte pridelený žiadny otvorený nedostatok" text="Keď vám niekto nedostatok pridelí, nájdete ho tu." /> : <IssueList issues={o.my_issues} showProject />}
          </Card>
          <Card title="Neuzavreté nedostatky">
            {others.length === 0 ? <EmptyState title="Žiadne ďalšie neuzavreté nedostatky" text="Nedostatky sa zapisujú na stavbe v záložke Kvalita." /> : <IssueList issues={others} showProject />}
          </Card>
        </div>
        <Card title="Otvorené hlásenia BOZP">
          {o.incidents.length === 0 ? <EmptyState title="Žiadne otvorené hlásenia" text="Hlásenie podáte na stavbe v záložke BOZP." /> : <IncidentList incidents={o.incidents} showProject />}
        </Card>
      </div>
    </>
  );
}
