import type { Metadata } from "next";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/i18n";
import { LEAVE_STATUS_TONE } from "@/lib/types-hr";
import type { Assignment, Transfer } from "@/lib/types-panel";
import { Badge, Card, EmptyState, PageHeader } from "@/components/ui";
import { Table, Td } from "@/components/data-table";
import { PanelNav } from "@/components/panel-nav";
import { TransferDecide, TransferForm } from "@/components/panel-forms";
import { SendPanel } from "@/components/send-panel";
import { navCounts, panelPage } from "../data";

export const metadata: Metadata = { title: "Preloženia" };
const STATUS = { pending: "Čaká", approved: "Schválené", rejected: "Zamietnuté", cancelled: "Stiahnuté" } as const;

export default async function TransfersPage() {
  const { m, org, base, projects, employees, overview } = await panelPage();
  const [items, assigned, o, sites, people] = await Promise.all([api<Transfer[]>(`${base}/transfers`), api<Assignment[]>(`${base}/assignments`), overview(), projects(), employees()]);
  const today = new Date().toLocaleDateString("en-CA", { timeZone: "Europe/Bratislava" });
  return (
    <>
      <PageHeader title="Preloženia" subtitle="Kto patrí na ktorú stavbu a žiadosti o zmenu" />
      <PanelNav m={m} active="transfers" counts={navCounts(o)} />
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex min-w-0 flex-col gap-6 xl:col-span-2">
          <Card title="Žiadosti">
            {items.length === 0 ? <EmptyState title="Zatiaľ žiadne preloženie" text="Žiadosti o zmenu stavby sa ukážu tu." /> : (
              <ul className="divide-y divide-slate-100">
                {items.map((t) => (
                  <li key={t.id} className="flex flex-wrap items-start gap-3 py-3 text-sm">
                    <div className="min-w-56 flex-1">
                      <p className="font-semibold">{t.employee_name}</p>
                      <p className="text-slate-700">{t.from_project_name ? `${t.from_project_name} → ${t.to_project_name}` : `Stavba: ${t.to_project_name}`}</p>
                      <p className="text-slate-500">od {formatDate(t.starts_on)}{t.ends_on && ` do ${formatDate(t.ends_on)}`}{t.from_tablet && " · požiadal(a) pracovník na tablete"}</p>
                      {t.reason && <p className="text-slate-600">„{t.reason}“</p>}
                      {t.rejection_reason && <p className="text-crit-600">Dôvod zamietnutia: {t.rejection_reason}</p>}
                      {t.decided_by_name && <p className="text-xs text-slate-500">Rozhodol(a): {t.decided_by_name}, {formatDate(t.decided_at)}</p>}
                    </div>
                    <Badge tone={LEAVE_STATUS_TONE[t.status]}>{STATUS[t.status]}</Badge>
                    {t.can_decide && <TransferDecide id={t.id} />}
                    {t.can_notify && <SendPanel kind="transfer" subjectId={t.id} openLabel="Oznámiť" />}
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card title="Pridelenie na stavby">
            {assigned.length === 0 ? <EmptyState title="Nikto nie je pridelený" text="Pridelený pracovník je na tablete stavby hore v zozname a aplikácia stráži, či prišiel." /> : (
              <Table head={["Pracovník", "!Stavba", "+Od", "+Do"]} min={480}>
                {assigned.map((a) => <tr key={a.employee_id + a.project_id + a.valid_from}><Td>{a.employee_name}</Td><Td>{a.project_name}</Td><Td>{formatDate(a.valid_from)}</Td><Td>{a.valid_to ? formatDate(a.valid_to) : "natrvalo"}</Td></tr>)}
              </Table>
            )}
          </Card>
        </div>
        {people.length > 0 && <Card title="Preložiť pracovníka"><p className="mb-3 text-sm text-slate-600">Na svoju stavbu preložíte hneď. Na cudziu stavbu pôjde žiadosť jej vedúcemu.</p>
          <TransferForm orgId={org} employees={people} projects={sites} today={today} /></Card>}
      </div>
    </>
  );
}
