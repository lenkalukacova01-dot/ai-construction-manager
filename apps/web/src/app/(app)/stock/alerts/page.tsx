import type { Metadata } from "next";
import Link from "next/link";
import { api } from "@/lib/api";
import { canAny } from "@/lib/permissions";
import { formatMoney, formatNumber } from "@/lib/i18n";
import { ALERT_KIND, type StockAlert, type Suggestion } from "@/lib/types-stock";
import { Table, Td } from "@/components/data-table";
import { Badge, Card, EmptyState } from "@/components/ui";
import { SuggestionOrderForm } from "@/components/link-forms";
import type { Page, Project } from "@/lib/types";
import { stockAccess } from "../data";

export const metadata: Metadata = { title: "Upozornenia skladu" };

export default async function AlertsPage() {
  const { orgId, membership } = await stockAccess();
  const [alerts, suggestions] = await Promise.all([api<StockAlert[]>(`/organizations/${orgId}/stock/alerts`), api<Suggestion[]>(`/organizations/${orgId}/stock/suggestions`)]);
  const orders = canAny(membership, "purchase.read.all", "purchase.read.assigned");
  const write = canAny(membership, "purchase.write.all", "purchase.write.assigned") && suggestions.length > 0;
  const projects = write ? (await api<Page<Project>>(`/organizations/${orgId}/projects`, { query: { limit: "200" } })).items
    .filter((p) => p.status !== "archived").map((p) => ({ id: p.id, label: `${p.project_number} · ${p.name}` })) : [];
  const bySupplier = Map.groupBy(suggestions.filter((s) => s.supplier_id && Number(s.suggested) > 0), (s) => s.supplier_id!);
  const orphans = suggestions.filter((s) => !s.supplier_id);
  return (
    <div className="flex flex-col gap-6">
      <Card title={`Upozornenia (${alerts.length})`}>
        {alerts.length === 0 ? <EmptyState title="Všetko je v poriadku" text="Žiadny materiál nie je pod minimom." /> : <ul className="divide-y divide-slate-100 text-sm">{alerts.map((a, i) => (
          <li key={i} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5"><Badge tone={a.severity === "critical" ? "crit" : a.severity === "warning" ? "warn" : "neutral"}>{ALERT_KIND[a.kind] ?? a.kind}</Badge>
            <Link className="font-medium text-accent-700" href={a.link}>{a.title}</Link><span className="flex-1 text-slate-600">{a.detail}</span>{a.value !== null && <span className="tabular-nums">{formatMoney(a.value)}</span>}</li>))}</ul>}
      </Card>
      <Card title="Návrh nákupu" actions={orders && <Link className="text-sm font-semibold text-accent-700" href="/orders">Otvoriť objednávky</Link>}>
        <p className="mb-4 text-sm text-slate-600">Výpočet vychádza z priemernej spotreby, minima, plánovanej potreby stavieb podľa harmonogramu a otvorených objednávok. Aplikácia nič neobjednáva: pripraví iba návrh, objednávku schváli človek.</p>
        {suggestions.length === 0 ? <p className="text-sm text-slate-500">Nič netreba doobjednať.</p> : (
          <Table min={820} head={["Položka", "Dodávateľ", "+>Na sklade", ">Spotreba/deň", ">Vystačí", ">Plán stavieb", ">Na ceste", "+>Navrhované", ">Odhad ceny"]}>{suggestions.map((s) => (
            <tr key={s.material_id}><Td><Link className="font-medium text-accent-700" href={`/stock/items/${s.material_id}`}>{s.code} · {s.name}</Link></Td><Td>{s.supplier_name ?? "—"}</Td><Td r>{formatNumber(s.quantity)} {s.unit}</Td><Td r>{formatNumber(s.daily_avg, 2)}</Td>
              <Td r>{s.days_left === null ? "—" : `${formatNumber(s.days_left, 0)} dní`}</Td><Td r>{formatNumber(s.planned_need)}</Td><Td r>{formatNumber(s.on_order)}</Td><Td r className="font-bold">{formatNumber(s.suggested)} {s.unit}</Td><Td r>{s.unit_price ? formatMoney(Number(s.unit_price) * Number(s.suggested)) : "—"}</Td></tr>))}</Table>
        )}
      </Card>
      {write && projects.length > 0 && (
        <Card title="Objednať navrhované">
          <p className="mb-4 text-sm text-slate-600">Označte položky a vytvorte návrh objednávky u dodávateľa. Do stĺpca „Na ceste“ sa započíta po odoslaní na schválenie.</p>
          <div className="flex flex-col gap-4">
            {[...bySupplier].map(([supplier, items]) => <SuggestionOrderForm key={supplier} supplierId={supplier} supplierName={items[0].supplier_name ?? "Dodávateľ"} items={items} projects={projects} />)}
          </div>
          {orphans.length > 0 && <p className="mt-4 text-sm text-slate-600">Bez dodávateľa: {orphans.map((s, i) => <span key={s.material_id}>{i > 0 && ", "}<Link className="text-accent-700 underline" href={`/stock/items/${s.material_id}`}>{s.name}</Link></span>)}. Dodávateľa doplníte na karte položky.</p>}
        </Card>
      )}
    </div>
  );
}
