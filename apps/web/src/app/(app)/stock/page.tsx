import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can, canAny } from "@/lib/permissions";
import { formatDate, formatMoney, formatNumber } from "@/lib/i18n";
import { sumMoney } from "@/lib/money";
import type { Page, Project } from "@/lib/types";
import { KIND_LABEL, type Material, type Movement, type StockRow, type Warehouse } from "@/lib/types-stock";
import { Badge, Card, EmptyState, PageHeader, cx } from "@/components/ui";
import { AdjustForm, IssueForm, MaterialForm, ReceiptForm, ReverseForm, WarehouseForm } from "./stock-forms";

export const metadata: Metadata = { title: "Sklad" };

export default async function StockPage({ searchParams }: { searchParams: Promise<{ wh?: string }> }) {
  const { membership } = await getActiveMembership();
  if (!can(membership, "stock.read")) notFound();
  const orgId = membership.organization_id;
  const manage = can(membership, "stock.manage");
  const canReceive = can(membership, "stock.receive");
  const canIssue = canAny(membership, "stock.issue.all", "stock.issue.assigned");
  const [warehouses, materials] = await Promise.all([
    api<Warehouse[]>(`/organizations/${orgId}/warehouses`),
    api<Material[]>(`/organizations/${orgId}/materials`),
  ]);
  const wantedWh = (await searchParams).wh;
  const wh = warehouses.find((w) => w.id === wantedWh) ?? warehouses[0];
  const [levels, moves, projects] = wh ? await Promise.all([
    api<StockRow[]>(`/organizations/${orgId}/stock`, { query: { warehouse_id: wh.id } }),
    api<Movement[]>(`/organizations/${orgId}/stock-movements`, { query: { warehouse_id: wh.id, limit: "50" } }),
    canIssue ? api<Page<Project>>(`/organizations/${orgId}/projects`, { query: { limit: "200" } }) : Promise.resolve(null),
  ]) : [[], [], null];
  const projectOptions = (projects?.items ?? []).filter((p) => p.status !== "archived" && p.currency === wh?.currency)
    .map((p) => ({ id: p.id, label: `${p.project_number} · ${p.name}` }));
  const low = materials.filter((m) => m.below_minimum);
  const cur = wh?.currency ?? "EUR";

  return (
    <>
      <PageHeader title="Sklad" subtitle="Zásoby oceňované váženým priemerom, výdaj na stavbu sa zapíše ako náklad" />
      {warehouses.length > 0 && (
        <nav aria-label="Sklady" className="mb-5 flex flex-wrap gap-2">
          {warehouses.map((w) => (
            <a key={w.id} href={`?wh=${w.id}`} aria-current={w.id === wh?.id ? "page" : undefined}
              className={cx("rounded-full px-3 py-1 text-sm", w.id === wh?.id ? "bg-accent-600 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200")}>
              {w.code} · {w.name}
            </a>
          ))}
        </nav>
      )}
      {low.length > 0 && (
        <p className="mb-4 rounded-lg bg-orange-50 px-4 py-2 text-sm text-warn-600 ring-1 ring-orange-200">
          ⚠ Pod minimálnou zásobou: {low.map((m) => `${m.name} (${formatNumber(m.total_quantity)} / ${formatNumber(m.min_quantity)} ${m.unit})`).join(", ")}
        </p>
      )}
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex flex-col gap-6 xl:col-span-2">
          {!wh ? <Card><EmptyState title="Zatiaľ žiadny sklad" text={manage ? "Založte prvý sklad a pridajte materiál do katalógu." : "Sklad zakladá skladník alebo vlastník firmy."} /></Card> : <>
            <Card title={`Zásoby – ${wh.name}`} actions={<span className="text-sm text-slate-600">Hodnota skladu <strong>{formatMoney(sumMoney(levels.map((l) => l.value)), cur)}</strong></span>}>
              {levels.length === 0 ? <EmptyState title="Sklad je prázdny" text="Zapíšte príjem materiálu." /> : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[600px] text-sm">
                    <thead><tr className="text-left text-xs uppercase text-slate-500">
                      <th className="py-2 pr-3">Kód</th><th className="py-2 pr-3">Materiál</th><th className="py-2 pr-3 text-right">Množstvo</th>
                      <th className="py-2 pr-3 text-right">Priemerná cena</th><th className="py-2 pr-3 text-right">Hodnota</th>
                    </tr></thead>
                    <tbody className="divide-y divide-slate-100">
                      {levels.map((l) => (
                        <tr key={l.material_id}>
                          <td className="py-2 pr-3 font-mono text-xs">{l.material_code}</td><td className="py-2 pr-3">{l.material_name}</td>
                          <td className="py-2 pr-3 text-right tabular-nums">{formatNumber(l.quantity)} {l.unit}</td>
                          <td className="py-2 pr-3 text-right tabular-nums">{l.average_cost ? formatNumber(l.average_cost) : "—"}</td>
                          <td className="py-2 pr-3 text-right font-medium tabular-nums">{formatMoney(l.value, cur)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
            <Card title="Posledné pohyby">
              {moves.length === 0 ? <p className="text-sm text-slate-500">Zatiaľ bez pohybov.</p> : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[760px] text-sm">
                    <thead><tr className="text-left text-xs uppercase text-slate-500">
                      <th className="py-2 pr-3">Dátum</th><th className="py-2 pr-3">Pohyb</th><th className="py-2 pr-3">Materiál</th>
                      <th className="py-2 pr-3">Stavba / doklad</th><th className="py-2 pr-3 text-right">Množstvo</th>
                      <th className="py-2 pr-3 text-right">Suma</th>{manage && <th />}
                    </tr></thead>
                    <tbody className="divide-y divide-slate-100">
                      {moves.map((m) => (
                        <tr key={m.id} className={m.reversed_by_id ? "text-slate-400 line-through" : undefined}>
                          <td className="py-2 pr-3 whitespace-nowrap">{formatDate(m.movement_date)}</td>
                          <td className="py-2 pr-3 whitespace-nowrap no-underline">
                            <Badge tone={m.reverses_id ? "neutral" : m.kind === "receipt" ? "ok" : m.kind === "issue" ? "info" : "warn"}>
                              {m.reverses_id ? "Storno" : KIND_LABEL[m.kind]}
                            </Badge>
                          </td>
                          <td className="py-2 pr-3">{m.material_name}</td>
                          <td className="py-2 pr-3 text-slate-500">{[m.project_number, m.supplier_name, m.document_number, m.note].filter(Boolean).join(" · ") || "—"}</td>
                          <td className="py-2 pr-3 text-right tabular-nums">{formatNumber(m.quantity)} {m.unit}</td>
                          <td className="py-2 pr-3 text-right tabular-nums">{formatMoney(m.amount, m.currency)}</td>
                          {manage && <td className="py-1 no-underline">{!m.reverses_id && !m.reversed_by_id && <ReverseForm movementId={m.id} />}</td>}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </>}
          <Card title={`Katalóg materiálu (${materials.length})`}>
            {materials.length === 0 ? <p className="text-sm text-slate-500">Katalóg je prázdny.</p> : (
              <ul className="divide-y divide-slate-100 text-sm">
                {materials.map((m) => (
                  <li key={m.id} className="flex items-center gap-3 py-2">
                    <span className="w-24 font-mono text-xs">{m.code}</span><span className="flex-1">{m.name}</span>
                    {m.below_minimum && <Badge tone="warn">pod minimom</Badge>}
                    <span className="tabular-nums text-slate-600">{formatNumber(m.total_quantity)} {m.unit}</span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
        <div className="flex flex-col gap-6">
          {wh && wh.is_active && materials.length > 0 && <>
            {canIssue && <Card title="Výdajka na stavbu">
              {projectOptions.length > 0 ? <IssueForm warehouseId={wh.id} materials={materials} projects={projectOptions} />
                : <p className="text-sm text-slate-500">Nemáte stavbu v mene {cur}, na ktorú by ste mohli vydávať.</p>}
            </Card>}
            {canReceive && <Card title="Príjemka"><ReceiptForm warehouseId={wh.id} materials={materials} currency={cur} /></Card>}
            {manage && <Card title="Inventúra"><AdjustForm warehouseId={wh.id} materials={materials} currency={cur} /></Card>}
          </>}
          {manage && <Card title="Nový materiál"><MaterialForm /></Card>}
          {manage && <Card title="Nový sklad"><WarehouseForm /></Card>}
        </div>
      </div>
    </>
  );
}
