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

  const create = can(membership, "project.create");
  return (
    <>
      <PageHeader title="Projekty a stavby" subtitle="Centrálny register zákaziek"
        actions={create ? <ButtonLink href="/projects/new">Nový projekt</ButtonLink> : undefined} />
      <Card>
        <form className="mb-4 grid grid-cols-[1fr_auto] gap-2 sm:flex sm:flex-wrap sm:gap-3" role="search">
          <Input name="q" defaultValue={q} placeholder="Hľadať názov alebo číslo" className="col-span-2 sm:max-w-xs" aria-label="Hľadať" />
          <Select name="status" defaultValue={status ?? ""} className="sm:max-w-56" aria-label="Stav">
            <option value="">Všetky stavy</option>
            {PROJECT_STATUSES.map((s) => <option key={s} value={s}>{t(`projectStatus.${s}`)}</option>)}
          </Select>
          <button className="min-h-11 rounded-lg border border-slate-300 px-4 text-sm font-semibold hover:bg-slate-50">Filtrovať</button>
        </form>
        {data.items.length === 0 ? (
          <EmptyState title="Žiadne projekty" text={q || status ? "Skúste zmeniť filter." : create ? "Založte prvú stavbu. Rozpočet, harmonogram aj denník potom patria k nej." : "Zatiaľ nemáte žiadny projekt, ku ktorému máte prístup."}
            action={q || status ? <ButtonLink href="/projects" variant="secondary">Zrušiť filter</ButtonLink> : create ? <ButtonLink href="/projects/new">Nový projekt</ButtonLink> : undefined} />
        ) : (
          <>
          <ul className="-mx-2 flex flex-col gap-2.5 sm:hidden">
            {data.items.map((p) => (
              <li key={p.id}>
                <Link href={`/projects/${p.id}`} className="block rounded-xl border border-slate-200 bg-slate-50 p-4 active:scale-[0.99]">
                  <span className="flex items-center justify-between gap-3">
                    <span className="text-xs tabular-nums text-slate-500">{p.project_number}</span>
                    <Badge tone={projectStatusTone(p.status)}>{t(`projectStatus.${p.status}`)}</Badge>
                  </span>
                  <span className="mt-1.5 block text-lg font-semibold leading-snug tracking-tight text-slate-900">{p.name}</span>
                  {(p.client_name || p.site_address) && <span className="mt-0.5 block text-sm text-slate-600">{[p.client_name, p.site_address].filter(Boolean).join(", ")}</span>}
                  <span className="mt-3 flex flex-wrap items-end justify-between gap-x-4 gap-y-1 border-t border-slate-200 pt-3 text-sm">
                    <span className="text-slate-600">{p.start_date || p.end_date ? <>{formatDate(p.start_date)} – {formatDate(p.end_date)}</> : "Bez termínu"}</span>
                    {p.contract_value !== null && <span className="font-semibold tabular-nums text-slate-900">{formatMoney(p.contract_value, p.currency)}</span>}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
          <div className="hidden overflow-x-auto sm:block">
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
          </>
        )}
      </Card>
    </>
  );
}
