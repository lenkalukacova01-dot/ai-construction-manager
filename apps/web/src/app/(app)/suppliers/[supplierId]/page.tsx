import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import { formatDate } from "@/lib/i18n";
import type { Page, Project } from "@/lib/types";
import { SUPPLIER_KIND_LABEL, type SupplierDetail } from "@/lib/types-procurement";
import { Badge, Card, EmptyState, PageHeader } from "@/components/ui";
import { ActionButton } from "@/components/action-button";
import { OrderTable, Stars } from "@/components/order-table";
import { EditSupplierForm, EvaluationForm } from "@/components/procurement-forms";
import { setSupplierActive } from "../../procurement-actions";

export const metadata: Metadata = { title: "Dodávateľ" };

export default async function SupplierPage({ params }: { params: Promise<{ supplierId: string }> }) {
  const { supplierId } = await params;
  if (!/^[0-9a-f-]{36}$/.test(supplierId)) notFound();
  const { membership: m } = await getActiveMembership();
  let s: SupplierDetail;
  try {
    s = await api<SupplierDetail>(`/suppliers/${supplierId}`);
  } catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 403)) notFound();
    throw e;
  }
  const projects = await api<Page<Project>>(`/organizations/${m.organization_id}/projects`, { query: { limit: "200" } });
  const projectOptions = projects.items.map((p) => ({ id: p.id, label: `${p.project_number} · ${p.name}` }));
  const rows: [string, string | null][] = [
    ["IČO", s.ico], ["DIČ", s.dic], ["IČ DPH", s.ic_dph], ["Adresa", s.address], ["Kontaktná osoba", s.contact_person],
    ["Telefón", s.phone], ["E-mail", s.email], ["IBAN", s.iban], ["Profesie", s.trades], ["Poznámka", s.note],
  ];
  return (
    <>
      <PageHeader title={s.name} subtitle={SUPPLIER_KIND_LABEL[s.kind]}
        actions={<div className="flex items-center gap-3">{!s.is_active && <Badge tone="neutral">Neaktívny</Badge>}<Stars value={s.rating} /></div>} />
      <p className="mb-4 text-sm"><Link className="text-accent-700 hover:underline" href="/suppliers">← Register dodávateľov</Link></p>
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex flex-col gap-6 xl:col-span-2">
          <Card title="Údaje">
            <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
              {rows.map(([k, v]) => <div key={k}><dt className="text-slate-500">{k}</dt><dd className="break-words">{v ?? "—"}</dd></div>)}
            </dl>
          </Card>
          <Card title={`Objednávky (${s.order_list.length})`}>
            {s.order_list.length === 0 ? <p className="text-sm text-slate-500">Žiadne objednávky, ktoré smiete vidieť.</p>
              : <OrderTable orders={s.order_list} showSupplier={false} />}
          </Card>
          <Card title={`Hodnotenia (${s.evaluation_list.length})`}>
            {s.evaluation_list.length === 0 ? <EmptyState title="Zatiaľ bez hodnotenia" text="Po dodávke ohodnoťte cenu, kvalitu, termíny a komunikáciu." /> : (
              <ul className="divide-y divide-slate-100 text-sm">
                {s.evaluation_list.map((e) => (
                  <li key={e.id} className="py-3">
                    <div className="flex flex-wrap items-center gap-3">
                      <Stars value={e.average} />
                      <span className="text-slate-600">{e.author_name ?? "—"}{e.own && " (vy)"}</span>
                      {e.project_number && <Badge tone="info">{e.project_number}</Badge>}
                      <span className="ml-auto text-xs text-slate-500">{formatDate(e.created_at)}</span>
                    </div>
                    <div className="mt-1 text-xs text-slate-500">Cena {e.price_score} · Kvalita {e.quality_score} · Termíny {e.deadline_score} · Komunikácia {e.communication_score}</div>
                    {e.comment && <p className="mt-1">{e.comment}</p>}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
        <div className="flex flex-col gap-6">
          <Card title="Ohodnotiť dodávateľa"><EvaluationForm supplierId={s.id} projects={projectOptions} /></Card>
          {s.can_manage && can(m, "supplier.manage") && <>
            <Card title="Upraviť údaje"><EditSupplierForm supplier={s} /></Card>
            <Card title={s.is_active ? "Deaktivácia" : "Aktivácia"}>
              <p className="mb-3 text-sm text-slate-600">{s.is_active ? "Neaktívny dodávateľ sa neponúka pri nových objednávkach; história zostáva." : "Dodávateľ sa znova zobrazí pri nových objednávkach."}</p>
              <ActionButton action={setSupplierActive} fields={{ supplier_id: s.id, version: s.version, is_active: String(!s.is_active) }}>
                {s.is_active ? "Deaktivovať" : "Aktivovať"}
              </ActionButton>
            </Card>
          </>}
        </div>
      </div>
    </>
  );
}
