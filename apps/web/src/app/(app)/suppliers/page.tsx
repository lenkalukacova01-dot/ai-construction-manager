import { cardTable, Rows } from "@/components/data-table";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import { SUPPLIER_KIND_LABEL, type ProcurementSettings, type Supplier } from "@/lib/types-procurement";
import { Badge, Card, EmptyState, Input, PageHeader, Select } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { Stars } from "@/components/order-table";
import { NewSupplierForm, SettingsForm } from "@/components/procurement-forms";
import { ExportLink } from "@/components/export-link";

export const metadata: Metadata = { title: "Dodávatelia" };

export default async function SuppliersPage({ searchParams }: { searchParams: Promise<{ q?: string; kind?: string; inactive?: string }> }) {
  const { membership: m } = await getActiveMembership();
  if (!can(m, "supplier.read")) notFound();
  const org = m.organization_id;
  const sp = await searchParams;
  const kind = sp.kind === "supplier" || sp.kind === "subcontractor" ? sp.kind : undefined;
  const q = sp.q?.slice(0, 100) || undefined;
  const [suppliers, settings] = await Promise.all([
    api<Supplier[]>(`/organizations/${org}/suppliers`, { query: { q, kind, include_inactive: sp.inactive === "1" ? "true" : undefined } }),
    api<ProcurementSettings>(`/organizations/${org}/procurement/settings`),
  ]);
  const manage = can(m, "supplier.manage");
  return (
    <>
      <PageHeader title="Dodávatelia" subtitle="Register dodávateľov a subdodávateľov s hodnotením spoľahlivosti"
        actions={<><ExportLink href="/exports/lists/suppliers" /><Link className="text-sm text-accent-700 hover:underline" href="/orders">Objednávky →</Link></>} />
      <div className="grid gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2" title={`Register (${suppliers.length})`}>
          <form className="mb-4 flex flex-wrap gap-2" role="search">
            <Input name="q" defaultValue={q} placeholder="Názov, IČO alebo profesia" aria-label="Hľadať" className="max-w-xs" />
            <Select name="kind" defaultValue={kind ?? ""} aria-label="Typ" className="max-w-[12rem]">
              <option value="">Všetci</option><option value="supplier">Dodávatelia</option><option value="subcontractor">Subdodávatelia</option>
            </Select>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" name="inactive" value="1" defaultChecked={sp.inactive === "1"} /> aj neaktívni</label>
            <button className="min-h-11 rounded-lg border border-slate-300 bg-surface px-4 text-sm font-semibold hover:bg-slate-50">Hľadať</button>
          </form>
          {suppliers.length === 0 ? <EmptyState title="Žiadny dodávateľ" text={manage ? "Pridajte prvého dodávateľa vo formulári." : "Dodávateľov eviduje vedenie, nákup alebo účtovníctvo."} /> : (
            <div className="overflow-x-auto">
              <table {...cardTable("w-full min-w-[640px] text-sm", "Názov", "IČO", "!Profesie", "+Hodnotenie", "Objednávky")}>
                <thead><tr className="text-left text-xs uppercase text-slate-500">
                  <th className="py-2 pr-3">Názov</th><th className="py-2 pr-3">IČO</th><th className="py-2 pr-3">Profesie</th>
                  <th className="py-2 pr-3">Hodnotenie</th><th className="py-2 pr-3 text-right">Objednávky</th>
                </tr></thead>
                <Rows className="divide-y divide-slate-100">
                  {suppliers.map((s) => (
                    <tr key={s.id} className={s.is_active ? undefined : "text-slate-400"}>
                      <td className="py-2 pr-3"><Link className="font-medium text-accent-700 hover:underline" href={`/suppliers/${s.id}`}>{s.name}</Link>
                        <div className="text-xs text-slate-500">{SUPPLIER_KIND_LABEL[s.kind]}{!s.is_active && " · neaktívny"}</div></td>
                      <td className="py-2 pr-3 font-mono text-xs">{s.ico ?? "—"}</td>
                      <td className="py-2 pr-3 text-slate-600">{s.trades ?? "—"}</td>
                      <td className="py-2 pr-3"><Stars value={s.rating} />{s.evaluations > 0 && <span className="ml-1 text-xs text-slate-500">({s.evaluations})</span>}</td>
                      <td className="py-2 pr-3 text-right tabular-nums">{s.orders > 0 ? <Badge tone="info">{s.orders}</Badge> : "—"}</td>
                    </tr>
                  ))}
                </Rows>
              </table>
            </div>
          )}
        </Card>
        <div className="flex flex-col gap-6">
          {manage && <ActionCard title="Nový dodávateľ"><NewSupplierForm orgId={org} /></ActionCard>}
          <Card title="Schvaľovanie objednávok">
            {settings.can_manage ? <SettingsForm orgId={org} settings={settings} /> : (
              <p className="text-sm text-slate-600">Limit schvaľovania: <strong>{settings.approval_limit ? `${settings.approval_limit.replace(".", ",")} bez DPH` : "bez limitu"}</strong>.
                {" "}Vlastnú objednávku {settings.allow_self_approval ? "možno" : "nemožno"} schváliť.</p>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}
