import { cardTable, Rows } from "@/components/data-table";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { formatDate, formatMoney } from "@/lib/i18n";
import { CO_REASON_LABEL, CO_STATUS_LABEL, CO_STATUS_TONE, type ProjectChanges } from "@/lib/types-changes";
import { Badge, Card, EmptyState } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { NewChangeForm } from "@/components/change-forms";
import { loadProject } from "../context";

export const metadata: Metadata = { title: "Zmenové listy" };

const signed = (v: string, cur: string) => (Number(v) > 0 ? "+" : "") + formatMoney(v, cur);

export default async function ProjectChangesPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { project, may } = await loadProject(id);
  if (!may("change.read")) notFound();
  const data = await api<ProjectChanges>(`/projects/${id}/changes`);
  const s = data.summary;
  const cur = s.currency;
  const tiles: [string, string, string][] = [
    ...(s.contract_value !== null ? [["Pôvodná hodnota zmluvy", formatMoney(s.contract_value, cur), "bez DPH"] as [string, string, string]] : []),
    ["Schválené zmeny", signed(s.approved_net, cur), `${s.approved_count} zmenových listov`],
    ...(s.current_value !== null ? [["Aktuálna hodnota zmluvy", formatMoney(s.current_value, cur), "pôvodná + schválené zmeny"] as [string, string, string]] : []),
    ["Na schválení", signed(s.pending_net, cur), `${s.pending_count} zmenových listov`],
    ...(s.approved_cost !== null ? [["Odhad nákladu schválených zmien", formatMoney(s.approved_cost, cur),
      s.approved_lines_without_cost ? `${s.approved_lines_without_cost} položiek bez odhadu` : "všetky položky majú odhad"] as [string, string, string]] : []),
    ["Termín dokončenia", s.revised_end ? formatDate(s.revised_end) : "—",
      s.approved_days ? `pôvodne ${formatDate(s.original_end)}, ${s.approved_days > 0 ? "+" : ""}${s.approved_days} dní` : "bez zmeny"],
  ];
  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <div className="flex flex-col gap-6 xl:col-span-2">
        <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-3">
          {tiles.map(([label, v, hint]) => (
            <div key={label} className="rounded-xl bg-surface p-4 shadow-sm ring-1 ring-slate-200">
              <div className="text-xs text-slate-500">{label}</div>
              <div className="mt-1 text-base font-semibold tabular-nums sm:text-xl">{v}</div>
              <div className="text-xs text-slate-500">{hint}</div>
            </div>
          ))}
        </div>
        <Card title={`Zmenové listy (${data.items.length})`}>
          {data.items.length === 0 ? <EmptyState title="Zatiaľ žiadne zmeny" text="Práce naviac, menej práce a posun termínu evidujte zmenovým listom. Po schválení sa započíta do hodnoty zmluvy." /> : (
            <div className="overflow-x-auto">
              <table {...cardTable("t2 w-full min-w-[640px] text-sm", "Číslo", "Názov", "!Stav", "!Zmena bez DPH", "Termín")}>
                <thead><tr className="text-left text-xs uppercase text-slate-500">
                  <th className="py-2 pr-3">Číslo</th><th className="py-2 pr-3">Názov</th><th className="py-2 pr-3">Stav</th>
                  <th className="py-2 pr-3 text-right">Zmena bez DPH</th><th className="py-2 pr-3 text-right">Termín</th>
                </tr></thead>
                <Rows className="divide-y divide-slate-100">
                  {data.items.map((c) => (
                    <tr key={c.id}>
                      <td className="py-2 pr-3 font-medium"><Link className="text-accent-700 hover:underline" href={`/projects/${id}/changes/${c.id}`}>{c.code}</Link></td>
                      <td className="py-2 pr-3">{c.title}<div className="text-xs text-slate-500">{CO_REASON_LABEL[c.reason]}{c.client_reference ? ` · ${c.client_reference}` : ""}</div></td>
                      <td className="py-2 pr-3"><Badge tone={CO_STATUS_TONE[c.status]}>{CO_STATUS_LABEL[c.status]}</Badge>
                        {c.current_step && <div className="text-xs text-slate-500">krok: {c.current_step}</div>}</td>
                      <td className={`py-2 pr-3 text-right tabular-nums whitespace-nowrap ${Number(c.total_net) < 0 ? "text-crit-600" : ""}`}>{signed(c.total_net, c.currency)}</td>
                      <td className="py-2 pr-3 text-right tabular-nums">{c.days_extension ? `${c.days_extension > 0 ? "+" : ""}${c.days_extension} d` : "—"}</td>
                    </tr>
                  ))}
                </Rows>
              </table>
            </div>
          )}
        </Card>
      </div>
      {data.can_write && project.status !== "archived" && <ActionCard title="Nový zmenový list"><NewChangeForm projectId={id} /></ActionCard>}
    </div>
  );
}
