import type { Metadata } from "next";
import Link from "next/link";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import { formatMoney, t } from "@/lib/i18n";
import { PROJECT_STATUSES, type Member, type Page, type Project } from "@/lib/types";
import { Card, EmptyState, ButtonLink, PageHeader } from "@/components/ui";

export const metadata: Metadata = { title: "Dashboard" };

const ACTIVE = new Set(["in_progress", "handover"]);
const OPEN = new Set(["preparation", "offer", "approved", "contracted", "ready", "in_progress", "suspended", "handover", "warranty_claim"]);

function Kpi({ label, value, href, note }: { label: string; value: string; href: string; note?: string }) {
  return (
    <Link href={href} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition hover:border-accent-600">
      <p className="text-sm text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-bold text-navy-900">{value}</p>
      {note && <p className="mt-1 text-xs text-slate-400">{note}</p>}
    </Link>
  );
}

export default async function DashboardPage() {
  const { me, membership } = await getActiveMembership();
  const orgId = membership.organization_id;
  const [projects, members] = await Promise.all([
    api<Page<Project>>(`/organizations/${orgId}/projects`, { query: { limit: "200" } }),
    can(membership, "users.read") ? api<Member[]>(`/organizations/${orgId}/members`) : Promise.resolve(null),
  ]);
  const items = projects.items;
  const active = items.filter((p) => ACTIVE.has(p.status));
  const open = items.filter((p) => OPEN.has(p.status));
  const withValue = open.filter((p) => p.contract_value !== null);
  const contractTotal = withValue.reduce((s, p) => s + Number(p.contract_value), 0);
  const byStatus = PROJECT_STATUSES.map((s) => ({ s, n: items.filter((p) => p.status === s).length })).filter((x) => x.n > 0);
  const max = Math.max(1, ...byStatus.map((x) => x.n));

  return (
    <>
      <PageHeader title={`Dobrý deň${me.full_name ? ", " + me.full_name.split(" ")[0] : ""}`} subtitle={membership.organization_name}
        actions={can(membership, "project.create") ? <ButtonLink href="/projects/new">Nový projekt</ButtonLink> : undefined} />
      <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi label="Aktívne stavby" value={String(active.length)} href="/projects?status=in_progress" note="Realizácia a odovzdávanie" />
        <Kpi label="Rozpracované zákazky" value={String(open.length)} href="/projects" />
        {withValue.length > 0 && (
          <Kpi label="Zmluvná hodnota rozpracovaných" value={formatMoney(contractTotal)} href="/projects" note={`${withValue.length} z ${open.length} zákaziek s cenou`} />
        )}
        {members && <Kpi label="Používatelia" value={String(members.filter((m) => m.status === "active").length)} href="/settings/users" note="aktívne členstvá" />}
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        <Card title="Projekty podľa stavu" className="xl:col-span-2">
          {byStatus.length === 0 ? (
            <EmptyState title="Zatiaľ nemáte žiadne projekty" text="Vytvorte prvý projekt a začnite evidovať stavby."
              action={can(membership, "project.create") ? <ButtonLink href="/projects/new">Vytvoriť projekt</ButtonLink> : undefined} />
          ) : (
            <ul className="flex flex-col gap-3">
              {byStatus.map(({ s, n }) => (
                <li key={s}>
                  <Link href={`/projects?status=${s}`} className="grid grid-cols-[160px_1fr_32px] items-center gap-3 text-sm hover:text-accent-700">
                    <span>{t(`projectStatus.${s}`)}</span>
                    <span className="h-3 rounded-full bg-slate-100"><span className="block h-3 rounded-full bg-accent-600" style={{ width: `${(n / max) * 100}%` }} /></span>
                    <span className="text-right font-semibold">{n}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title="Stavby v realizácii">
          {active.length === 0 ? <p className="text-sm text-slate-500">Žiadna stavba nie je v realizácii.</p> : (
            <ul className="divide-y divide-slate-100">
              {active.slice(0, 8).map((p) => (
                <li key={p.id}><Link href={`/projects/${p.id}`} className="flex justify-between gap-3 py-2 text-sm hover:text-accent-700">
                  <span className="truncate">{p.name}</span><span className="shrink-0 text-slate-400">{p.project_number}</span>
                </Link></li>
              ))}
            </ul>
          )}
        </Card>
      </div>
      <p className="mt-6 text-xs text-slate-400">Náklady, marža, cash flow a dochádzka sa zobrazia po spustení modulov rozpočet, controlling a dochádzka.</p>
    </>
  );
}
