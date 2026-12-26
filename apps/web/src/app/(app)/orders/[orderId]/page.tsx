import { cardTable, Rows } from "@/components/data-table";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can, canAny } from "@/lib/permissions";
import { formatDate, formatDateTime, formatMoney, formatNumber } from "@/lib/i18n";
import { PO_STATUS_LABEL, PO_STATUS_TONE, orderCheck, type OrderDetail, type Supplier } from "@/lib/types-procurement";
import type { Material, Warehouse } from "@/lib/types-stock";
import { Alert, Badge, Card, PageHeader } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { ActionButton } from "@/components/action-button";
import { EditOrderForm, InvoiceFromOrderForm, OrderLineForm, ReasonStep, ReceiveForm } from "@/components/procurement-forms";
import { SendHistory, SendPanel } from "@/components/send-panel";
import type { SendOptions } from "@/lib/types-outbound";
import { deleteOrder, deleteOrderLine, orderStep } from "../../procurement-actions";

export const metadata: Metadata = { title: "Objednávka" };

export default async function OrderPage({ params }: { params: Promise<{ orderId: string }> }) {
  const { orderId } = await params;
  if (!/^[0-9a-f-]{36}$/.test(orderId)) notFound();
  const { membership: m } = await getActiveMembership();
  let o: OrderDetail;
  try {
    o = await api<OrderDetail>(`/purchase-orders/${orderId}`);
  } catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 403)) notFound();
    throw e;
  }
  const org = m.organization_id;
  const stock = can(m, "stock.read");
  const [supplier, suppliers, materials, warehouses] = await Promise.all([
    api<Supplier>(`/suppliers/${o.supplier_id}`).catch(() => null),
    o.can_edit && can(m, "supplier.read") ? api<Supplier[]>(`/organizations/${org}/suppliers`) : Promise.resolve([] as Supplier[]),
    o.can_edit && stock ? api<Material[]>(`/organizations/${org}/materials`) : Promise.resolve([] as Material[]),
    o.can_receive && can(m, "stock.receive") ? api<Warehouse[]>(`/organizations/${org}/warehouses`) : Promise.resolve([] as Warehouse[]),
  ]);
  const cur = o.currency;
  const issued = ["approved", "partially_received", "received", "closed"].includes(o.status);
  const send = issued ? await api<SendOptions>(`/send/purchase_order/${o.id}`).catch(() => null) : null;
  const v = { order_id: o.id, version: o.version };
  const canInvoice = canAny(m, "invoice.write.all", "invoice.write.assigned") && issued;
  const check = orderCheck(o);
  const diff = check.overOrder;
  const supplierOptions = suppliers.map((s) => ({ id: s.id, label: s.name }));
  if (!supplierOptions.some((s) => s.id === o.supplier_id)) supplierOptions.unshift({ id: o.supplier_id, label: o.supplier_name });

  return (
    <>
      <PageHeader title={o.number ? `Objednávka ${o.number}` : "Návrh objednávky"}
        subtitle={`${o.title} · ${o.supplier_name} · stavba ${o.project_number ?? ""} ${o.project_name ?? ""}`}
        actions={<Badge tone={PO_STATUS_TONE[o.status]}>{PO_STATUS_LABEL[o.status]}</Badge>} />
      <p className="mb-4 text-sm"><Link className="text-accent-700 hover:underline" href={`/projects/${o.project_id}/orders`}>← Objednávky stavby</Link></p>
      {o.status === "draft" && o.rejection_reason && <div className="mb-4"><Alert tone="warn">Schvaľovateľ objednávku vrátil: {o.rejection_reason}</Alert></div>}
      {o.status === "cancelled" && o.cancel_reason && <div className="mb-4"><Alert tone="crit">Stornovaná: {o.cancel_reason}</Alert></div>}

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex min-w-0 flex-col gap-6 xl:col-span-2">
          <Card title="Položky" actions={<span className="text-sm text-slate-600">Spolu s DPH <strong>{formatMoney(o.total_gross, cur)}</strong></span>}>
            {o.lines.length === 0 ? <p className="text-sm text-slate-500">Objednávka zatiaľ nemá položky.</p> : (
              <div className="overflow-x-auto">
                <table {...cardTable("w-full min-w-[680px] text-sm", "Popis", "!Množstvo", "Cena/MJ", "DPH", "!Bez DPH", "Prijaté", ...(o.can_edit ? [""] : []))}>
                  <thead><tr className="text-left text-xs uppercase text-slate-500">
                    <th className="py-2 pr-3">Popis</th><th className="py-2 pr-3 text-right">Množstvo</th><th className="py-2 pr-3 text-right">Cena/MJ</th>
                    <th className="py-2 pr-3 text-right">DPH</th><th className="py-2 pr-3 text-right">Bez DPH</th><th className="py-2 pr-3 text-right">Prijaté</th>
                    {o.can_edit && <th />}
                  </tr></thead>
                  <Rows className="divide-y divide-slate-100">
                    {o.lines.map((l) => {
                      const done = Number(l.received_qty) >= Number(l.quantity);
                      return (
                        <tr key={l.id}>
                          <td className="py-2 pr-3">{l.description}
                            <div className="text-xs text-slate-500">{[l.material_code && `sklad ${l.material_code}`, l.budget_code && `rozpočet ${l.budget_code}`].filter(Boolean).join(" · ")}</div></td>
                          <td className="py-2 pr-3 text-right tabular-nums whitespace-nowrap">{formatNumber(l.quantity)} {l.unit}</td>
                          <td className="py-2 pr-3 text-right tabular-nums">{formatNumber(l.unit_price)}</td>
                          <td className="py-2 pr-3 text-right tabular-nums">{formatNumber(l.vat_rate)} %</td>
                          <td className="py-2 pr-3 text-right font-medium tabular-nums whitespace-nowrap">{formatMoney(l.net_amount, cur)}</td>
                          <td className={`py-2 pr-3 text-right tabular-nums whitespace-nowrap ${done ? "text-ok-600" : ""}`}>{formatNumber(l.received_qty)} {l.unit}</td>
                          {o.can_edit && <td className="py-1"><ActionButton action={deleteOrderLine} fields={{ line_id: l.id }} variant="ghost" confirm="Odstrániť položku?">Odstrániť</ActionButton></td>}
                        </tr>
                      );
                    })}
                  </Rows>
                  <tfoot className="border-t border-slate-200 text-sm">
                    <tr><td colSpan={4} className="py-1 pr-3 text-right text-slate-500">Spolu bez DPH</td><td className="py-1 pr-3 text-right font-semibold tabular-nums">{formatMoney(o.total_net, cur)}</td><td colSpan={2} /></tr>
                    <tr><td colSpan={4} className="py-1 pr-3 text-right text-slate-500">DPH (zo súčtu sadzby)</td><td className="py-1 pr-3 text-right tabular-nums">{formatMoney(o.total_vat, cur)}</td><td colSpan={2} /></tr>
                  </tfoot>
                </table>
              </div>
            )}
          </Card>

          {o.can_receive && <Card title="Príjem dodávky"><ReceiveForm order={o} warehouses={warehouses.filter((w) => w.is_active && w.currency === cur).map((w) => ({ id: w.id, label: `${w.code} · ${w.name}` }))} /></Card>}

          {o.receipts.length > 0 && (
            <Card title="Prijaté dodávky" actions={<span className="text-sm text-slate-600">Hodnota prijatého <strong>{formatMoney(o.received_value, cur)}</strong></span>}>
              <ul className="divide-y divide-slate-100 text-sm">
                {o.receipts.map((r) => (
                  <li key={r.id} className="flex flex-wrap gap-x-3 py-2">
                    <span className="w-24 whitespace-nowrap">{formatDate(r.received_on)}</span>
                    <span className="flex-1">{r.description}: <strong>{formatNumber(r.quantity)} {r.unit}</strong></span>
                    <span className="text-slate-500">{[r.delivery_note && `DL ${r.delivery_note}`, r.warehouse_name ? `sklad ${r.warehouse_name}` : "na stavbu", r.author_name].filter(Boolean).join(" · ")}</span>
                  </li>
                ))}
              </ul>
            </Card>
          )}

          {(o.invoices.length > 0 || canInvoice) && (
            <Card title="Faktúry k objednávke" actions={o.invoices.length > 0 ? <span className={`text-sm ${diff > 0 ? "text-crit-600" : "text-slate-600"}`}>
              Rozdiel faktúry − objednávka <strong>{formatMoney(diff, cur)}</strong></span> : undefined}>
              {o.invoices.length === 0 ? <p className="text-sm text-slate-500">Zatiaľ žiadna faktúra.</p> : (
                <ul className="divide-y divide-slate-100 text-sm">
                  {o.invoices.map((i) => (
                    <li key={i.id} className="flex gap-3 py-2">
                      <Link className="flex-1 text-accent-700 hover:underline" href={`/invoices/${i.id}`}>{i.number ?? "faktúra"}</Link>
                      <span>{formatDate(i.issue_date)}</span>
                      <Badge tone={i.status === "approved" ? "ok" : i.status === "cancelled" ? "crit" : "neutral"}>{i.status === "approved" ? "Schválená" : i.status === "cancelled" ? "Stornovaná" : "Návrh"}</Badge>
                      <span className="tabular-nums">{formatMoney(i.total_net, cur)}</span>
                    </li>
                  ))}
                </ul>
              )}
              {o.invoices.length > 0 && (
                <dl className="mt-3 grid grid-cols-3 gap-2 rounded-lg bg-slate-50 p-3 text-sm">
                  {([["Objednané", o.total_net], ["Prijaté", o.received_value], ["Vyfakturované", check.invoiced]] as const).map(([k, x]) => (
                    <div key={k}><dt className="text-xs text-slate-500">{k} bez DPH</dt><dd className="font-semibold tabular-nums">{formatMoney(x, cur)}</dd></div>))}
                </dl>
              )}
              {check.overReceived > 0 && <p className="mt-2 text-sm text-warn-600">⚠ Vyfakturované je o {formatMoney(check.overReceived, cur)} viac, ako je zapísané v príjme dodávok. Doplňte príjem alebo faktúru overte pred úhradou.</p>}
              {diff > 0 && <p className="mt-2 text-sm text-crit-600">⚠ Vyfakturované je viac, ako bolo objednané. Overte faktúru pred úhradou.</p>}
            </Card>
          )}
        </div>

        <div className="flex min-w-0 flex-col gap-6">
          <Card title="Postup">
            <dl className="mb-4 grid gap-2 text-sm">
              <div><dt className="text-slate-500">Vytvorená</dt><dd>{formatDateTime(o.created_at)}</dd></div>
              {o.submitted_by_name && <div><dt className="text-slate-500">Odoslal</dt><dd>{o.submitted_by_name}</dd></div>}
              {o.approved_by_name && <div><dt className="text-slate-500">Schválil</dt><dd>{o.approved_by_name}{o.approved_at && ` · ${formatDateTime(o.approved_at)}`}</dd></div>}
              {o.delivery_date && <div><dt className="text-slate-500">Termín dodania</dt><dd>{formatDate(o.delivery_date)}</dd></div>}
              {o.delivery_address && <div><dt className="text-slate-500">Miesto dodania</dt><dd>{o.delivery_address}</dd></div>}
              {o.note && <div><dt className="text-slate-500">Poznámka</dt><dd>{o.note}</dd></div>}
            </dl>
            <div className="flex flex-wrap gap-2">
              {o.can_submit && <ActionButton action={orderStep} fields={{ ...v, step: "submit" }} variant="primary">Odoslať na schválenie</ActionButton>}
              {o.can_approve && <ActionButton action={orderStep} fields={{ ...v, step: "approve" }} variant="primary" confirm={`Schváliť objednávku za ${formatMoney(o.total_net, cur)} bez DPH?`}>Schváliť</ActionButton>}
              {o.can_approve && <ReasonStep orderId={o.id} version={o.version} step="reject" label="Vrátiť" confirm="Vrátiť na prepracovanie" />}
              {o.can_close && <ActionButton action={orderStep} fields={{ ...v, step: "close" }} confirm="Uzavrieť objednávku? Zvyšok sa už nebude dodávať a prestane byť zaviazaným nákladom.">Uzavrieť</ActionButton>}
              {o.can_cancel && o.status !== "draft" && <ReasonStep orderId={o.id} version={o.version} step="cancel" label="Stornovať" confirm="Stornovať objednávku" />}
              {o.can_edit && <ActionButton action={deleteOrder} fields={{ order_id: o.id, project_id: o.project_id }} variant="ghost" confirm="Zmazať návrh objednávky?">Zmazať návrh</ActionButton>}
            </div>
            {o.status === "submitted" && !o.can_approve && <p className="mt-3 text-xs text-slate-500">Objednávku schvaľuje iný oprávnený používateľ (nie autor; nad limit iba rola bez limitu).</p>}
          </Card>
          <Card title="Dodávateľ">
            <div className="flex flex-col gap-3">
              <a href={`/orders/${o.id}/pdf`} className="inline-flex min-h-11 items-center self-start rounded-lg border border-slate-300 bg-surface px-4 text-sm font-semibold hover:bg-slate-50">Stiahnuť PDF</a>
              {send && <SendPanel kind="purchase_order" subjectId={o.id} options={send} openLabel="Poslať objednávku" />}
            </div>
            {send ? <SendHistory items={send.history} /> : !issued && o.status !== "cancelled" && <p className="mt-2 text-xs text-slate-500">Dodávateľovi sa dá poslať po schválení.</p>}
          </Card>
          {o.can_edit && <ActionCard title="Pridať položku"><OrderLineForm orderId={o.id} currency={cur} materials={materials.filter((x) => x.is_active).map((x) => ({ id: x.id, label: `${x.code} · ${x.name}`, unit: x.unit }))} /></ActionCard>}
          {o.can_edit && <Card title="Hlavička objednávky"><EditOrderForm order={o} suppliers={supplierOptions} /></Card>}
          {canInvoice && supplier && <Card title="Zaevidovať faktúru dodávateľa"><InvoiceFromOrderForm order={o} supplier={supplier} /></Card>}
        </div>
      </div>
    </>
  );
}
