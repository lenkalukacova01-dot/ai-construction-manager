import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/i18n";
import { DOC_CATEGORY_LABEL } from "@/lib/types-economy";
import { answerText, type SupplierPortal } from "@/lib/types-portal";
import { ActionButton } from "@/components/action-button";
import { PortalSwitch } from "@/components/portal-switch";
import { SupplierActivityForm, SupplierDocumentForm, SupplierLinkForm, SupplierPicker } from "@/components/supplier-portal-forms";
import { Badge, Card } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { removeSupplierItem, revokePortalLink } from "../../../../portal-actions";
import { loadProject } from "../../context";

export const metadata: Metadata = { title: "Portál subdodávateľa" };

export default async function SupplierPortalPage({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ firma?: string }> }) {
  const { id } = await params;
  const { firma } = await searchParams;
  const { may } = await loadProject(id);
  if (!may("diary.share")) notFound();
  const supplierId = firma && /^[0-9a-f-]{36}$/.test(firma) ? firma : undefined;
  let p: SupplierPortal;
  try {
    p = await api<SupplierPortal>(`/projects/${id}/supplier-portal`, { query: { supplier_id: supplierId } });
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
  const s = p.suppliers.find((x) => x.id === p.supplier_id);
  const remove = (itemId: string, label: string) => (
    <ActionButton action={removeSupplierItem} fields={{ item_id: itemId }} variant="ghost" pendingText="…" confirm={`Odobrať z portálu: ${label}?`}>Odobrať</ActionButton>
  );
  return (
    <>
      <PortalSwitch projectId={id} active="suppliers" />
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex min-w-0 flex-col gap-6 xl:col-span-2">
          <Card title="Čo firma vidí">
            <SupplierPicker projectId={id} suppliers={p.suppliers} value={p.supplier_id ?? ""} />
            <p className="mt-3 text-sm text-slate-600">
              {p.suppliers.length === 0 ? <>Najprv pridajte firmu do <Link className="text-accent-700 underline" href="/suppliers">registra dodávateľov</Link>.</>
                : <>Nedostatky, za ktoré firma zodpovedá, sa zobrazia samy. Činnosti a výkresy vyberáte vy. Iných dodávateľov, rozpočet ani faktúry firma nevidí.</>}
            </p>
            {s && <p className="mt-3 flex flex-wrap gap-2 text-sm">
              <Badge tone={s.open_issues ? "warn" : "ok"}>Otvorené nedostatky: {s.open_issues}</Badge><Badge>Objednávky: {s.orders}</Badge></p>}
          </Card>
          {p.supplier_id && <>
            <Card title={`Činnosti a termíny (${p.activities.length})`}>
              {p.activities.length > 0 && <ul className="mb-4 divide-y divide-slate-100">
                {p.activities.map((a) => (
                  <li key={a.id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                    <span className="min-w-40 flex-1 [overflow-wrap:anywhere]"><span className="font-medium">{a.name}</span>
                      <span className="block text-xs text-slate-500">{formatDate(a.start_date)} – {formatDate(a.end_date)}</span></span>
                    {remove(a.id, a.name)}
                  </li>
                ))}
              </ul>}
              <SupplierActivityForm projectId={id} supplierId={p.supplier_id} activities={p.more_activities} />
            </Card>
            <Card title={`Výkresy a dokumenty (${p.documents.length})`}>
              <p className="mb-3 text-sm text-slate-600">Firma vždy otvorí platnú verziu. Po nahratí novej sa stará prestane zobrazovať.</p>
              {p.documents.length > 0 && <ul className="mb-4 divide-y divide-slate-100">
                {p.documents.map((d) => (
                  <li key={d.id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                    <span className="min-w-40 flex-1 [overflow-wrap:anywhere]"><span className="font-medium">{d.title}</span>
                      <span className="block text-xs text-slate-500">{DOC_CATEGORY_LABEL[d.category]} · verzia {d.version_no}</span></span>
                    {remove(d.id, d.title)}
                  </li>
                ))}
              </ul>}
              <SupplierDocumentForm projectId={id} supplierId={p.supplier_id} documents={p.more_documents} />
            </Card>
            <Card title={`Odpovede (${p.answers.length})`}>
              {p.answers.length === 0 ? <p className="text-sm text-slate-500">Firma zatiaľ neodpovedala.</p> : <ul className="divide-y divide-slate-100">
                {p.answers.map((a) => (
                  <li key={a.id} className="py-2 text-sm [overflow-wrap:anywhere]">
                    <Link className="font-medium text-accent-700 hover:underline" href={a.subject_type === "purchase_order" ? `/orders/${a.subject_id}` : `/quality/issues/${a.subject_id}`}>{a.title}</Link>
                    <span className="block">{a.name}: {answerText(a, a.subject_type === "purchase_order")}{a.note && `. ${a.note}`}</span>
                    <span className="block text-xs text-slate-500">{formatDateTime(a.created_at)}</span>
                  </li>
                ))}
              </ul>}
            </Card>
          </>}
        </div>
        {p.supplier_id && <div className="flex min-w-0 flex-col gap-6">
          <ActionCard title="Nový odkaz"><SupplierLinkForm key={p.supplier_id} projectId={id} supplierId={p.supplier_id} canShowOrders={p.can_show_orders} /></ActionCard>
          <Card title={`Odkazy (${p.links.length})`}>
            {p.links.length === 0 ? <p className="text-sm text-slate-500">Firma zatiaľ nemá odkaz.</p> : <ul className="divide-y divide-slate-100">
              {p.links.map((l) => (
                <li key={l.id} className="flex flex-wrap items-start gap-2 py-2">
                  <div className="min-w-0 flex-1 text-sm">
                    <p className="font-medium [overflow-wrap:anywhere]">{l.label}</p>
                    <p className="text-xs text-slate-500">{l.show_orders ? "vidí aj objednávky" : "bez objednávok"} · {l.active ? `platí do ${formatDate(l.expires_at)}` : "neplatný"}
                      {" · "}{l.access_count === 0 ? "ešte neotvorený" : `otvorený ${l.access_count}×, naposledy ${formatDateTime(l.last_accessed_at)}`}</p>
                  </div>
                  {l.active ? <ActionButton action={revokePortalLink} fields={{ link_id: l.id }} variant="ghost" pendingText="…" confirm={`Zrušiť odkaz ${l.label}? Prestane okamžite fungovať.`}>Zrušiť</ActionButton>
                    : <Badge>neaktívny</Badge>}
                </li>
              ))}
            </ul>}
          </Card>
        </div>}
      </div>
    </>
  );
}
