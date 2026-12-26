import type { Metadata } from "next";
import Link from "next/link";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import { formatDate, formatMoney, t } from "@/lib/i18n";
import { projectStatusTone } from "@/lib/status";
import { PROJECT_STATUSES, type Page, type Project } from "@/lib/types";
import { Badge, ButtonLink, Card, EmptyState, Input, PageHeader, Select } from "@/components/ui";

export const metadata: Metadata = { title: "Projekty" };

export default async function ProjectsPage({ searchParams }: { searchParams: Promise<{ status?: string; q?: string }> }) {
  const { membership } = await getActiveMembership();
  const sp = await searchParams;
  const status = PROJECT_STATUSES.includes(sp.status as never) ? sp.status : undefined;
  const q = sp.q?.slice(0, 100) || undefined;
  const data = await api<Page<Project>>(`/organizations/${membership.organization_id}/projects`, { query: { status, q, limit: "200" } });

  return (
    <>
      <PageHeader title="Projekty a stavby" subtitle="Centrálny register zákaziek"
        actions={can(membership, "project.create") ? <ButtonLink href="/projects/new">Nový projekt</ButtonLink> : undefined} />
      <Card>
        <form className="mb-4 flex flex-wrap gap-3" role="search">
          <Input name="q" defaultValue={q} placeholder="Hľadať názov alebo číslo" className="max-w-xs" aria-label="Hľadať" />
          <Select name="status" defaultValue={status ?? ""} className="max-w-56" aria-label="Stav">
            <option value="">Všetky stavy</option>
            {PROJECT_STATUSES.map((s) => <option key={s} value={s}>{t(`projectStatus.${s}`)}</option>)}
          </Select>
          <button className="min-h-11 rounded-lg border border-slate-300 px-4 text-sm font-semibold hover:bg-slate-50">Filtrovať</button>
        </form>
        {data.items.length === 0 ? (
          <EmptyState title="Žiadne projekty" text={q || status ? "Skúste zmeniť filter." : "Zatiaľ nemáte žiadny projekt, ku ktorému máte prístup."} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                <tr><th className="py-2 pr-4">Číslo</th><th className="py-2 pr-4">Názov stavby</th><th className="py-2 pr-4">Objednávateľ</th>
                  <th className="py-2 pr-4">Stav</th><th className="py-2 pr-4">Termín</th><th className="py-2 text-right">Zmluvná cena</th></tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((p) => (
                  <tr key={p.id} className="hover:bg-slate-50">
                    <td className="py-3 pr-4 font-mono text-xs">{p.project_number}</td>
                    <td className="py-3 pr-4"><Link href={`/projects/${p.id}`} className="font-semibold text-slate-900 hover:text-accent-700">{p.name}</Link>
                      {p.site_address && <p className="text-xs text-slate-500">{p.site_address}</p>}</td>
                    <td className="py-3 pr-4">{p.client_name ?? "—"}</td>
                    <td className="py-3 pr-4"><Badge tone={projectStatusTone(p.status)}>{t(`projectStatus.${p.status}`)}</Badge></td>
                    <td className="py-3 pr-4 whitespace-nowrap">{formatDate(p.start_date)} – {formatDate(p.end_date)}</td>
                    <td className="py-3 text-right whitespace-nowrap">{p.contract_value === null ? "—" : formatMoney(p.contract_value, p.currency)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}
