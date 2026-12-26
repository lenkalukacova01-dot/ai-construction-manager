import { AlertTriangle, ArrowUpRight } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { ActionCard } from "@/components/action-card";
import { ContactsCard } from "@/components/contacts-card";
import { Dl } from "@/components/data-table";
import { Kpi } from "@/components/kpi";
import { ProjectIcon } from "@/components/project-icon";
import { SendHistory, SendPanel } from "@/components/send-panel";
import { Badge, ButtonLink, Card } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate, formatMoney, formatPct, t } from "@/lib/i18n";
import { can, canAny } from "@/lib/permissions";
import { PROJECT_GROUPS, PROJECT_PAGES } from "@/lib/project-nav";
import { loadSite } from "@/lib/site-data";
import { PROJECT_STATUSES, type Member } from "@/lib/types";
import type { Task } from "@/lib/types-diary";
import type { Indicators } from "@/lib/types-economy";
import type { Invoice } from "@/lib/types-finance";
import type { Contacts, SendOptions } from "@/lib/types-outbound";
import type { ProjectQuality } from "@/lib/types-quality";
import { updateProject } from "../actions";
import { ProjectForm } from "../project-form";
import { loadProject } from "./context";
import { MemberForm } from "./member-form";

export const metadata: Metadata = { title: "Prehľad stavby" };

const ROLE_LABEL: Record<string, string> = {
  creator: "Autor projektu", member: "Člen tímu", project_manager: "Projektový manažér", site_manager: "Stavbyvedúci",
  foreman: "Majster", worker: "Pracovník", subcontractor: "Subdodávateľ",
};
/** 1 deň, 2 dni, 5 dní */
const many = (n: number, one: string, few: string, lots: string) => `${n} ${n === 1 ? one : n >= 2 && n <= 4 ? few : lots}`;
const days = (n: number) => many(n, "deň", "dni", "dní");

export default async function ProjectPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { project, team, membership, assigned, may, pages } = await loadProject(id);
  const org = `/organizations/${project.organization_id}`, base = `/projects/${id}`;
  const sees = new Set<string>(pages);
  // Výpadok jednej časti nesmie zhodiť celý prehľad, preto sa chýbajúca časť iba nezobrazí.
  const part = <T,>(on: boolean, path: string, query?: Record<string, string>) => (on ? api<T>(path, { query }).catch(() => null) : Promise.resolve(null));
  const [site, money, tasks, late, quality, members, contacts, send] = await Promise.all([
    loadSite(id),
    part<Indicators>(sees.has("economics"), `${base}/indicators`),
    part<Task[]>(sees.has("tasks"), `${base}/tasks`),
    part<Invoice[]>(sees.has("invoices"), `${org}/invoices`, { project_id: id, overdue: "true" }),
    part<ProjectQuality>(sees.has("quality"), `${base}/quality`),
    can(membership, "users.read") ? api<Member[]>(`${org}/members`) : Promise.resolve(null),
    api<Contacts>(`${org}/contacts`, { query: { project_id: id } }),
    api<SendOptions>(`/send/project_report/${id}`).catch(() => null),
  ]);
  const canUpdate = can(membership, "project.update.all") || (can(membership, "project.update.assigned") && assigned);
  const canManageTeam = can(membership, "project.members.manage.all") || (can(membership, "project.members.manage.assigned") && assigned);
  const canPrice = canAny(membership, "budget.approve.all") || can(membership, "budget.approve.assigned");
  const teamIds = new Set(team.map((m) => m.user_id));
  const candidates = [...new Map((members ?? []).filter((m) => m.status === "active" && !teamIds.has(m.user_id))
    .map((m) => [m.user_id, { user_id: m.user_id, label: m.full_name || m.email || m.user_id }])).values()];

  const s = site.schedule;
  const pct = s?.progress_pct == null ? null : Math.round(Number(s.progress_pct));
  const deadline = s?.revised_end ?? project.end_date;
  const slip = s?.finish_vs_deadline_days ?? null;   // kladné = harmonogram končí po termíne
  const used = money?.revised_consumption_pct ?? money?.budget_consumption_pct ?? null;
  const open = tasks?.filter((x) => x.status === "open" || x.status === "in_progress") ?? null;
  const lateTasks = open?.filter((x) => x.overdue).length ?? 0;
  const next = s?.activities.filter((a) => a.status !== "done" && a.status !== "approved").sort((a, b) => a.start_date.localeCompare(b.start_date)).slice(0, 4) ?? [];
  const alerts = [
    s && s.overdue > 0 && { href: `${base}/schedule`, text: `${many(s.overdue, "činnosť", "činnosti", "činností")} po termíne` },
    lateTasks > 0 && { href: `${base}/tasks`, text: `${many(lateTasks, "úloha", "úlohy", "úloh")} po termíne` },
    late && late.length > 0 && { href: `${base}/invoices`, text: `${many(late.length, "faktúra", "faktúry", "faktúr")} po splatnosti` },
    quality && quality.overdue_issues > 0 && { href: `${base}/quality`, text: `${many(quality.overdue_issues, "nedostatok", "nedostatky", "nedostatkov")} po termíne` },
    used !== null && Number(used) > 100 && { href: `${base}/economics`, text: `Rozpočet je vyčerpaný na ${formatPct(used)}` },
  ].filter((x) => !!x);
  const person = (uid: string | null) => team.find((m) => m.user_id === uid)?.full_name ?? members?.find((m) => m.user_id === uid)?.full_name ?? null;
  const facts: [string, string | null][] = [
    ["Objednávateľ", project.client_name], ["Investor", project.investor_name], ["Typ stavby", project.building_type],
    ["Zmluvná cena bez DPH", project.contract_value === null ? null : formatMoney(project.contract_value, project.currency)],
    ["Začiatok", project.start_date && formatDate(project.start_date)], ["Ukončenie", project.end_date && formatDate(project.end_date)],
    ["Projektový manažér", person(project.project_manager_id)], ["Stavbyvedúci", person(project.site_manager_id)], ["Majster", person(project.foreman_id)],
  ];
  const known = facts.filter((f): f is [string, string] => !!f[1]);

  return (
    <div className="grid gap-5 xl:grid-cols-3">
      <section aria-label="Stav stavby" className="grid grid-cols-1 gap-3 min-[340px]:grid-cols-2 lg:grid-cols-4 lg:gap-4 xl:col-span-3">
        <Kpi label="Stav" icon="projekty" href={sees.has("schedule") ? `${base}/schedule` : base} value={pct === null ? t(`projectStatus.${project.status}`) : `${pct} %`} pct={pct}
          note={pct === null ? undefined : "hotové podľa harmonogramu"} />
        <Kpi label="Termín" icon="nepritomnosti" href={sees.has("schedule") ? `${base}/schedule` : base} value={deadline ? formatDate(deadline) : "nezadaný"} tone={slip !== null && slip > 0 ? "crit" : undefined}
          note={slip === null ? undefined : slip > 0 ? `harmonogram mešká ${days(slip)}` : slip < 0 ? `rezerva ${days(-slip)}` : "harmonogram končí presne v termíne"} />
        {money && <Kpi label="Náklady" icon="cash-flow" href={`${base}/economics`} value={formatMoney(money.actual_cost, money.currency)} pct={used === null ? null : Number(used)} tone={used !== null && Number(used) > 100 ? "crit" : undefined}
          note={used === null ? "bez schváleného rozpočtu" : `${formatPct(used)} z plánu ${formatMoney(money.revised_planned_cost ?? money.planned_cost, money.currency)}`} />}
        {open && <Kpi label="Otvorené úlohy" icon="postupy" href={`${base}/tasks`} value={String(open.length)} tone={lateTasks > 0 ? "crit" : undefined}
          note={lateTasks > 0 ? `${lateTasks} po termíne` : open.length > 0 ? "všetky v termíne" : "nič nečaká"} />}
      </section>

      {alerts.length > 0 && (
        <ul aria-label="Čo treba riešiť" className="flex flex-wrap gap-2 xl:col-span-3">
          {alerts.map((a) => (
            <li key={a.text}><Link href={a.href} className="inline-flex min-h-11 items-center gap-2 rounded-full border border-crit-600/30 bg-crit-600/8 px-4 text-sm font-semibold text-crit-600 hover:border-crit-600">
              <AlertTriangle size={16} aria-hidden />{a.text}</Link></li>
          ))}
        </ul>
      )}

      <div className="flex min-w-0 flex-col gap-5 xl:col-span-2">
        {site.canDiary && (
          <Card title="Posledný denník" actions={<Link href={`${base}/diary`} className="text-sm font-medium text-accent-700 hover:underline">Celý denník</Link>}>
            {site.diary ? (
              <Link href={`${base}/diary/${site.diary.id}`} className="group flex flex-col gap-4 sm:flex-row">
                {site.photo?.url && (
                  // eslint-disable-next-line @next/next/no-img-element -- podpísaný odkaz na fotku z denníka
                  <img src={site.photo.url} alt={site.photo.caption ?? "Posledná fotka z denníka"} className="aspect-video w-full rounded-lg object-cover sm:w-52" />
                )}
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-2 font-semibold text-slate-900">{formatDate(site.diary.entry_date)}
                    {site.diary.status === "signed" ? <Badge tone="ok">Podpísané</Badge> : <Badge tone="warn">Návrh</Badge>}
                    <ArrowUpRight size={16} aria-hidden className="ml-auto text-slate-400 group-hover:text-accent-700" /></span>
                  <span className="mt-1 line-clamp-4 text-sm text-slate-700">{site.diary.work_description}</span>
                  <span className="mt-1 block text-xs text-slate-500">{[site.diary.author_name, site.diary.workers_count !== null && `ľudí na stavbe: ${site.diary.workers_count}`].filter(Boolean).join(", ")}</span>
                </span>
              </Link>
            ) : <p className="text-sm text-slate-500">Denník je zatiaľ prázdny.</p>}
          </Card>
        )}
        {pages.length > 0 && (
          <Card title="Kde čo nájdem">
            <div className="grid gap-5 sm:grid-cols-2">
              {PROJECT_GROUPS.map((g) => {
                const own = pages.filter((p) => PROJECT_PAGES[p][0] === g.key);
                return own.length > 0 && (
                  <section key={g.key} aria-labelledby={`where-${g.key}`}>
                    <h3 id={`where-${g.key}`} className="mb-2 text-sm font-semibold text-slate-900">{g.label}<span className="font-normal text-slate-500">, {g.hint}</span></h3>
                    <ul className="grid grid-cols-4 gap-1.5">
                      {own.map((p) => (
                        <li key={p}>
                          <Link href={`${base}/${p}`} className="flex h-full min-h-18 flex-col items-center gap-1.5 rounded-lg px-0.5 py-2 text-center text-[11.5px] font-medium leading-tight text-slate-700 hover:bg-slate-100">
                            <span className="grid h-10 w-10 place-items-center rounded-full bg-accent-50 text-accent-700"><ProjectIcon name={p} size={20} /></span>
                            {PROJECT_PAGES[p][1]}
                          </Link>
                        </li>
                      ))}
                    </ul>
                  </section>
                );
              })}
            </div>
          </Card>
        )}
        {next.length > 0 && (
          <Card title="Najbližšie práce" actions={<Link href={`${base}/schedule`} className="text-sm font-medium text-accent-700 hover:underline">Harmonogram</Link>}>
            <ul className="divide-y divide-slate-100">
              {next.map((a) => (
                <li key={a.id} className="flex items-center justify-between gap-3 py-2.5 text-sm first:pt-0 last:pb-0">
                  <span className="min-w-0"><span className="block font-medium text-slate-900">{a.name}</span>
                    <span className={a.overdue ? "font-semibold text-crit-600" : "text-slate-500"}>{formatDate(a.start_date)} – {formatDate(a.end_date)}{a.overdue && ", po termíne"}</span></span>
                  <span className="shrink-0 font-semibold tabular-nums">{Math.round(Number(a.progress_pct))} %</span>
                </li>
              ))}
            </ul>
          </Card>
        )}
      </div>

      <div className="flex min-w-0 flex-col gap-5">
        <Card title="Údaje stavby" actions={canUpdate && (
          <ActionCard title="Upraviť údaje" inline="edit">
            <ProjectForm action={updateProject} project={project} members={members} canEditPrice={canPrice}
              statuses={PROJECT_STATUSES.map((x) => ({ value: x, label: t(`projectStatus.${x}`) }))} />
          </ActionCard>
        )}>
          {known.length > 0 ? <Dl one items={known} /> : <p className="text-sm text-slate-500">Údaje zatiaľ nie sú vyplnené.</p>}
          {project.description && <p className="mt-3 whitespace-pre-line text-sm text-slate-700">{project.description}</p>}
        </Card>
        <Card title={`Tím stavby (${team.length})`} actions={canManageTeam && members && (
          <ActionCard title="Priradiť" inline="add"><MemberForm projectId={project.id} candidates={candidates} /></ActionCard>
        )}>
          <ul className="divide-y divide-slate-100">
            {team.map((m) => (
              <li key={m.id} className="py-2 text-sm">
                <p className="font-medium">{m.full_name || m.email || "Používateľ"}</p>
                <p className="text-xs text-slate-500">{ROLE_LABEL[m.project_role] ?? m.project_role}</p>
              </li>
            ))}
          </ul>
        </Card>
        {(contacts.can_manage || contacts.items.length > 0) && <ContactsCard orgId={project.organization_id} projectId={project.id} contacts={contacts} />}
        <Card title="Report stavby">
          <p className="mb-3 text-sm text-slate-600">Prehľad ekonomiky, harmonogramu, nedostatkov, faktúr a denníka. Obsahuje iba časti, ktoré smiete vidieť.</p>
          <div className="flex flex-wrap gap-2">
            <ButtonLink variant="secondary" prefetch={false} href={`${base}/report?format=pdf`}>Stiahnuť PDF</ButtonLink>
            <ButtonLink variant="secondary" prefetch={false} href={`${base}/report?format=xlsx`}>Stiahnuť Excel (XLSX)</ButtonLink>
          </div>
          {send && <div className="mt-4 border-t border-slate-100 pt-4">
            <p className="mb-3 text-sm text-slate-600">Investor dostane postup prác, nedostatky a denník. Ceny, náklady a faktúry sa neposielajú.</p>
            <SendPanel kind="project_report" subjectId={project.id} options={send} openLabel="Poslať investorovi" />
            <SendHistory items={send.history} />
          </div>}
        </Card>
      </div>
    </div>
  );
}
