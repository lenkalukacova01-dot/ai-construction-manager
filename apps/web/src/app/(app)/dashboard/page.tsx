import { cardLabels } from "@/components/data-table";
import type { Metadata } from "next";
import Link from "next/link";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can, canAny } from "@/lib/permissions";
import { formatMoney, formatPct, t } from "@/lib/i18n";
import { sumMoney } from "@/lib/money";
import { PROJECT_STATUSES, type Member, type Page, type Project } from "@/lib/types";
import type { CompanyOverview } from "@/lib/types-economy";
import { Alert, Badge, Card, EmptyState, ButtonLink, PageHeader, cx } from "@/components/ui";
import { MonthlyBars } from "@/components/monthly-bars";
import { TaskList } from "@/components/task-list";
import type { DiaryEntry, DiaryEntryDetail, Task } from "@/lib/types-diary";
import type { CashFlow } from "@/lib/types-finance";
import type { Schedule } from "@/lib/types-schedule";
import { approves, isStorekeeper, moduleItems, type ModuleItem } from "@/lib/nav";
import { CashFlowChart } from "@/components/cash-flow-chart";
import { InvoiceBars, OverdueInvoices } from "@/components/invoice-bars";
import { ModuleIcon } from "@/components/module-icon";
import { QuickActions } from "@/components/quick-actions";
import { SiteCard, type SiteData } from "@/components/site-card";
import type { Operations } from "@/lib/types-ops";
import { OperationsCards } from "@/components/operations-cards";

export const metadata: Metadata = { title: "Dashboard" };

const ACTIVE = new Set(["in_progress", "handover"]);
const OPEN = new Set(["preparation", "offer", "approved", "contracted", "ready", "in_progress", "suspended", "handover", "warranty_claim"]);

const NO_SITE: SiteData & { canDiary: boolean } = { progress: null, overdue: 0, finish: null, diary: null, photo: null, canDiary: false };
/** Údaje karty stavby. Čo používateľ nesmie vidieť alebo čo sa nepodarí načítať, na karte jednoducho chýba. */
async function loadSite(id: string): Promise<typeof NO_SITE> {
  const [schedule, diary] = await Promise.all([
    api<Schedule>(`/projects/${id}/schedule`).catch(() => null),
    api<DiaryEntry[]>(`/projects/${id}/diary`, { query: { limit: "1" } }).catch(() => null),
  ]);
  const last = diary?.[0] ?? null;
  const detail = last ? await api<DiaryEntryDetail>(`/diary/${last.id}`).catch(() => null) : null;
  return { progress: schedule?.progress_pct ?? null, overdue: schedule?.overdue ?? 0, finish: schedule?.project_finish ?? null,
    diary: last, photo: detail?.photos.findLast((p) => p.url) ?? null, canDiary: diary !== null };
}

function Kpi({ label, value, href, note, icon }: { label: string; value: string; href: string; note?: string; icon?: string }) {
  return (
    <Link href={href} className="flex min-w-0 flex-col rounded-xl border border-slate-200/70 bg-surface p-4 shadow-sm transition hover:border-accent-600">
      <div className="flex items-start justify-between gap-2"><p className="text-sm text-slate-500">{label}</p>{icon && <span className="-mr-1 -mt-1 shrink-0"><ModuleIcon name={icon} size={52} /></span>}</div>
      <p className="mt-auto pt-2 text-xl font-semibold tracking-tight tabular-nums text-slate-900 sm:text-2xl">{value}</p>
      {note && <p className="mt-1 text-xs text-slate-400">{note}</p>}
    </Link>
  );
}

const SCOPES: Record<string, { label: string; statuses: string[] }> = {
  open: { label: "Rozpracované", statuses: [...OPEN] },
  active: { label: "V realizácii", statuses: [...ACTIVE] },
  all: { label: "Všetky", statuses: [] },
};
const neg = (v: string | null) => v !== null && v.trim().startsWith("-");

export default async function DashboardPage({ searchParams }: { searchParams: Promise<{ scope?: string; site?: string }> }) {
  const { me, membership } = await getActiveMembership();
  const orgId = membership.organization_id;
  const sp = await searchParams;
  const scopeKey = sp.scope ?? "open";
  const scope = SCOPES[scopeKey] ?? SCOPES.open;
  const seesEconomy = canAny(membership, "controlling.read.all", "controlling.read.assigned");
  const qs = new URLSearchParams(scope.statuses.map((s) => ["status", s])).toString();
  const month = new Date().toISOString().slice(0, 7);
  const monthStart = (back: number) => { const [y, m] = month.split("-").map(Number); return new Date(Date.UTC(y, m - 1 - back, 1)).toISOString().slice(0, 10); };
  const [projects, members, economy, myTasks, ops, cash] = await Promise.all([
    api<Page<Project>>(`/organizations/${orgId}/projects`, { query: { limit: "200" } }),
    can(membership, "users.read") ? api<Member[]>(`/organizations/${orgId}/members`) : Promise.resolve(null),
    seesEconomy ? api<CompanyOverview>(`/organizations/${orgId}/dashboard/economics${qs ? "?" + qs : ""}`) : Promise.resolve(null),
    can(membership, "tasks.own") ? api<Task[]>(`/organizations/${orgId}/my-tasks`) : Promise.resolve(null),
    api<Operations>(`/organizations/${orgId}/dashboard/operations`),
    // Graf je doplnok; jeho výpadok nesmie zhodiť dashboard.
    canAny(membership, "invoice.read.all", "dashboard.finance.read")
      ? api<CashFlow>(`/organizations/${orgId}/cash-flow`, { query: { date_from: monthStart(5), date_to: monthStart(0) } }).catch(() => null) : Promise.resolve(null),
  ]);
  const items = projects.items;
  const active = items.filter((p) => ACTIVE.has(p.status));
  const open = items.filter((p) => OPEN.has(p.status));
  const withValue = open.filter((p) => p.contract_value !== null);
  // Sčítanie presne v centoch; tu iba projekty v EUR (iné meny sa nesčítavajú bez kurzu).
  const eurWithValue = withValue.filter((p) => p.currency === "EUR");
  const contractTotal = sumMoney(eurWithValue.map((p) => p.contract_value as string));
  const byStatus = PROJECT_STATUSES.map((s) => ({ s, n: items.filter((p) => p.status === s).length })).filter((x) => x.n > 0);
  const max = Math.max(1, ...byStatus.map((x) => x.n));
  const cashCurrency = cash?.rows.some((x) => x.currency === "EUR") ? "EUR" : cash?.rows[0]?.currency;

  const site = active.find((p) => p.id === sp.site) ?? active[0] ?? null;
  const siteData = site ? await loadSite(site.id) : NO_SITE;
  const siteLinks = site ? [
    ...(siteData.canDiary ? [{ href: `/projects/${site.id}/diary`, label: "Denník" }] : []),
    { href: `/projects/${site.id}/tasks`, label: "Úlohy" },
    ...(siteData.progress !== null ? [{ href: `/projects/${site.id}/schedule`, label: "Harmonogram" }] : []),
  ] : [];

  const modules = moduleItems(membership);
  const pick = (href: string) => modules.find((m) => m.href === href) ?? null;
  const big = isStorekeeper(membership) ? pick("/scan") : approves(membership) ? null : pick("/attendance");
  const quick = ["/attendance", "/invoices", "/scan", "/stock", "/ai", "/leave", "/orders"].map(pick).filter((x) => x !== null && x.href !== big?.href).slice(0, 4) as ModuleItem[];

  return (
    <>
      <PageHeader title={`Dobrý deň${me.full_name ? ", " + me.full_name.split(" ")[0] : ""}`} subtitle={membership.organization_name}
        actions={can(membership, "project.create") ? <ButtonLink href="/projects/new">Nový projekt</ButtonLink> : undefined} />
      <QuickActions big={big} items={quick} />
      <div className="mb-6 grid gap-5 xl:grid-cols-3">
        <div className={cx("min-w-0", site ? "xl:col-span-2" : "hidden")}>
          {site && <SiteCard project={site} sites={active.slice(0, 8)} data={siteData} links={siteLinks}
            hrefFor={(id) => `/dashboard?${new URLSearchParams({ ...(scopeKey !== "open" ? { scope: scopeKey } : {}), site: id })}`} />}
        </div>
        <div className={cx("grid grid-cols-1 gap-3 min-[340px]:grid-cols-2 lg:grid-cols-4 lg:gap-4", site ? "xl:grid-cols-2" : "xl:col-span-3")}>
          <Kpi label="Aktívne stavby" value={String(active.length)} href="/projects?status=in_progress" note="Realizácia a odovzdávanie" icon="projekty" />
          <Kpi label="Rozpracované zákazky" value={String(open.length)} href="/projects" note="vrátane ponúk a príprav" icon="postupy" />
          {withValue.length > 0 && (
            <Kpi label="Zmluvná hodnota" value={formatMoney(contractTotal)} href="/projects" note={`${eurWithValue.length} z ${open.length} zákaziek s cenou v EUR`} icon="cash-flow" />
          )}
          {members && <Kpi label="Používatelia" value={String(members.filter((m) => m.status === "active").length)} href="/settings/users" note="aktívne členstvá" icon="pouzivatelia" />}
        </div>
      </div>

      {(ops.invoices || cash) && (
        <div className="mb-6 grid gap-5 lg:grid-cols-2">
          {ops.invoices && ops.invoices.totals.length > 0 && (
            <Card title={ops.invoices.company_wide ? "Neuhradené faktúry" : "Neuhradené faktúry vašich stavieb"} actions={<Link href="/invoices" className="text-sm font-medium text-accent-700 hover:underline">Faktúry</Link>}>
              <div className="flex flex-col gap-6">{ops.invoices.totals.map((x) => <InvoiceBars key={x.currency} t={x} />)}</div>
              <OverdueInvoices items={ops.invoices.overdue} />
            </Card>
          )}
          {cash && cashCurrency && (
            <Card title="Cash flow za 6 mesiacov" actions={<Link href="/cash-flow" className="text-sm font-medium text-accent-700 hover:underline">Podrobne</Link>}>
              <CashFlowChart rows={cash.rows.filter((x) => x.currency === cashCurrency)} currency={cashCurrency} />
            </Card>
          )}
        </div>
      )}

      <OperationsCards ops={ops} />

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
      {myTasks && myTasks.length > 0 && (
        <Card title={`Moje úlohy (${myTasks.length})`} className="mt-6"><TaskList tasks={myTasks} showProject /></Card>
      )}
      {economy && <EconomySection economy={economy} scopeKey={SCOPES[scopeKey] ? scopeKey : "open"} />}
    </>
  );
}

function EconomySection({ economy, scopeKey }: { economy: CompanyOverview; scopeKey: string }) {
  const risky = economy.projects.filter((p) => neg(p.forecast_margin) ||
    (p.budget_consumption_pct !== null && Number(p.budget_consumption_pct) > 100));
  return (
    <section className="mt-8 flex flex-col gap-6" aria-labelledby="economy-h">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="economy-h" className="text-lg font-bold text-slate-900">Ekonomika projektov</h2>
        <nav aria-label="Rozsah projektov" className="flex gap-1 rounded-lg bg-slate-100 p-1 text-sm">
          {Object.entries(SCOPES).map(([k, v]) => (
            <Link key={k} scroll={false} href={k === "open" ? "/dashboard" : `/dashboard?scope=${k}`} aria-current={k === scopeKey ? "page" : undefined}
              className={cx("rounded-md px-3 py-1.5", k === scopeKey ? "bg-surface font-semibold shadow-sm" : "text-slate-600 hover:text-slate-900")}>{v.label}</Link>
          ))}
        </nav>
      </div>
      {economy.projects.length === 0 ? (
        <Card><EmptyState title="V tomto rozsahu nie sú projekty s ekonomikou" text="Ekonomika sa zobrazí po zadaní rozpočtu alebo nákladov na projektoch, ku ktorým máte prístup." /></Card>
      ) : economy.totals.map((tot) => {
        const months = economy.monthly_costs.filter((m) => m.currency === tot.currency);
        return (
          <div key={tot.currency} className="flex flex-col gap-6">
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <Kpi label={`Zmluvná hodnota (${tot.currency})`} value={formatMoney(tot.contract_value, tot.currency)} href="/projects" note={`${tot.project_count} projektov`} />
              <Kpi label="Plánované náklady" value={formatMoney(tot.planned_cost, tot.currency)} href="/projects" note="zo schválených rozpočtov" />
              <Kpi label="Skutočné náklady" value={formatMoney(tot.actual_cost, tot.currency)} href="/projects"
                note={Number(tot.unbudgeted_cost) !== 0 ? `z toho mimo rozpočtu ${formatMoney(tot.unbudgeted_cost, tot.currency)}` : undefined} />
              {economy.margin_visible
                ? <Kpi label="Prognóza marže" value={formatMoney(tot.forecast_margin, tot.currency)} href="/projects" note={`${formatPct(tot.forecast_margin_pct)} zo zmluvnej hodnoty`} />
                : <Kpi label="Prognóza nákladov" value={formatMoney(tot.forecast_cost, tot.currency)} href="/projects" />}
            </div>
            {(tot.over_budget_count > 0 || tot.negative_forecast_count > 0) && (
              <Alert tone="warn">
                <span aria-hidden>⚠ </span>
                {tot.over_budget_count > 0 && <>Nad rozpočtom: <strong>{tot.over_budget_count}</strong> {tot.over_budget_count === 1 ? "projekt" : "projekty"}. </>}
                {tot.negative_forecast_count > 0 && <>So zápornou prognózou marže: <strong>{tot.negative_forecast_count}</strong>.</>}
              </Alert>
            )}
            <Card title={`Skutočné náklady po mesiacoch (${tot.currency})`}><MonthlyBars data={months} currency={tot.currency} /></Card>
          </div>
        );
      })}
      {economy.projects.length > 0 && (
        <Card title={`Projekty (${economy.projects.length})${risky.length ? ` · rizikové ${risky.length}` : ""}`}>
          <div className="overflow-x-auto">
            <table className="cards w-full min-w-[820px] text-sm" style={cardLabels("Projekt", "Stav", "Zmluvná cena", "Plán. náklady", "Skut. náklady", "Čerpanie", "Prognóza marže")}>
              <thead><tr className="text-left text-xs uppercase text-slate-500">
                <th className="py-2 pr-3">Projekt</th><th className="py-2 pr-3">Stav</th><th className="py-2 pr-3 text-right">Zmluvná cena</th>
                <th className="py-2 pr-3 text-right">Plán. náklady</th><th className="py-2 pr-3 text-right">Skut. náklady</th>
                <th className="py-2 pr-3 text-right">Čerpanie</th><th className="py-2 pr-3 text-right">Prognóza marže</th>
              </tr></thead>
              <tbody className="divide-y divide-slate-100">
                {economy.projects.map((p) => {
                  const over = p.budget_consumption_pct !== null && Number(p.budget_consumption_pct) > 100;
                  return (
                    <tr key={p.project_id} className="hover:bg-slate-50">
                      <td className="py-2 pr-3"><Link href={`/projects/${p.project_id}/economics`} className="font-medium text-accent-700 hover:underline">{p.name}</Link>
                        <span className="ml-2 text-xs text-slate-400">{p.project_number}</span></td>
                      <td className="py-2 pr-3"><Badge>{t(`projectStatus.${p.status}`)}</Badge></td>
                      <td className="py-2 pr-3 text-right tabular-nums">{formatMoney(p.contract_value, p.currency)}</td>
                      <td className="py-2 pr-3 text-right tabular-nums">{p.has_budget ? formatMoney(p.planned_cost, p.currency) : <span className="text-slate-400">bez rozpočtu</span>}</td>
                      <td className="py-2 pr-3 text-right tabular-nums">{formatMoney(p.actual_cost, p.currency)}</td>
                      <td className={cx("py-2 pr-3 text-right tabular-nums", over && "font-semibold text-crit-600")}>{over && <span aria-hidden>▲ </span>}{formatPct(p.budget_consumption_pct)}</td>
                      <td className={cx("py-2 pr-3 text-right tabular-nums", neg(p.forecast_margin) && "font-semibold text-crit-600")}>
                        {formatMoney(p.forecast_margin, p.currency)}{p.forecast_margin_pct !== null && <span className="ml-1 text-xs text-slate-500">({formatPct(p.forecast_margin_pct)})</span>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </section>
  );
}
