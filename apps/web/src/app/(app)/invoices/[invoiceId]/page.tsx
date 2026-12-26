import { cardTable, Rows } from "@/components/data-table";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import { formatDate, formatDateTime, formatMoney, formatNumber } from "@/lib/i18n";
import { COST_TYPE_LABEL, type Budget, type BudgetDetail } from "@/lib/types-economy";
import { DIRECTION_LABEL, METHOD_LABEL, PAYMENT_STATE_LABEL, STATUS_LABEL, VAT_MODE_LABEL, type InvoiceDetail } from "@/lib/types-finance";
import { Alert, Badge, Card, EmptyState, PageHeader } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { ActionButton } from "@/components/action-button";
import { SendHistory, SendPanel } from "@/components/send-panel";
import type { SendOptions } from "@/lib/types-outbound";
import { orderCheck, type OrderDetail } from "@/lib/types-procurement";
import { InkImage } from "@/components/signature-pad";
import { approveInvoice, deleteInvoice, deleteInvoiceLine, deletePayment, unmarkInvoice } from "../finance-actions";
import { CancelForm, LineForm, PaymentForm } from "../invoice-forms";
import { MarksForm, PartnerAddressForm } from "../marks-form";
import { statusTone } from "../invoice-table";

export const metadata: Metadata = { title: "Faktúra" };

export default async function InvoicePage({ params }: { params: Promise<{ invoiceId: string }> }) {
  const { invoiceId } = await params;
  if (!/^[0-9a-f-]{36}$/.test(invoiceId)) notFound();
  const { membership } = await getActiveMembership();
  let inv: InvoiceDetail;
  try {
    inv = await api<InvoiceDetail>(`/invoices/${invoiceId}`);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
  const cur = inv.currency;
  const received = inv.direction === "received";
  const draft = inv.status === "draft";
  const canPay = can(membership, "invoice.pay") && inv.status === "approved";
  // Kódy z platného rozpočtu stavby na priradenie riadkov (iba ak ich používateľ smie vidieť).
  let codes: { code: string; name: string }[] = [];
  if (inv.can_edit && received) {
    try {
      const approved = (await api<Budget[]>(`/projects/${inv.project_id}/budgets`)).find((b) => b.status === "approved");
      if (approved) codes = (await api<BudgetDetail>(`/budgets/${approved.id}`)).items.map((i) => ({ code: i.code, name: i.name }));
    } catch { /* bez prístupu k rozpočtu sa kód zadá ručne */ }
  }
  const send = !received && inv.status === "approved" ? await api<SendOptions>(`/send/invoice/${inv.id}`).catch(() => null) : null;
  const order = inv.purchase_order_id && inv.status !== "cancelled" && inv.payment_state !== "paid" ? await api<OrderDetail>(`/purchase-orders/${inv.purchase_order_id}`).catch(() => null) : null;
  const check = order && orderCheck(order);
  const title = `${DIRECTION_LABEL[inv.direction]} faktúra ${inv.number ?? "(návrh)"}`;
  return (
    <>
      <PageHeader title={title} subtitle={`${inv.partner_name} · stavba ${inv.project_number ?? ""} ${inv.project_name ?? ""}`}
        actions={<Badge tone={statusTone(inv)}>{inv.status === "approved" ? (inv.overdue ? "Po splatnosti" : PAYMENT_STATE_LABEL[inv.payment_state]) : STATUS_LABEL[inv.status]}</Badge>} />
      <p className="-mt-3 mb-5 text-sm"><Link className="text-accent-700 hover:underline" href={`/projects/${inv.project_id}/invoices`}>← Faktúry stavby</Link></p>
      {inv.status === "cancelled" && <div className="mb-4"><Alert tone="warn">Faktúra je stornovaná: {inv.cancel_reason}</Alert></div>}
      {order && check && (check.overOrder > 0 || check.overReceived > 0) && (
        <div className="mb-4"><Alert tone="warn">
          Kontrola s objednávkou {order.number ?? ""}: faktúry k nej sú spolu {formatMoney(check.invoiced, cur)} bez DPH
          {check.overOrder > 0 && <>, objednané bolo {formatMoney(order.total_net, cur)}</>}
          {check.overReceived > 0 && <>, prijaté dodávky majú hodnotu {formatMoney(order.received_value, cur)}</>}.
          {draft ? " Overte to pred schválením." : " Overte to pred úhradou."}
        </Alert></div>
      )}
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex min-w-0 flex-col gap-6 xl:col-span-2">
          <Card title="Údaje faktúry">
            <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-3">
              <div><dt className="text-slate-500">{received ? "Dodávateľ" : "Odberateľ"}</dt><dd className="font-medium">{inv.partner_name}</dd></div>
              <div><dt className="text-slate-500">IČO / IČ DPH</dt><dd>{[inv.partner_ico, inv.partner_ic_dph].filter(Boolean).join(" · ") || "—"}</dd></div>
              {!received && <div><dt className="text-slate-500">Adresa</dt><dd>{inv.partner_address ?? "—"}</dd></div>}
              <div><dt className="text-slate-500">Variabilný symbol</dt><dd>{inv.variable_symbol ?? "—"}</dd></div>
              {inv.purchase_order_id && <div><dt className="text-slate-500">Objednávka</dt><dd><a className="text-accent-700 hover:underline" href={`/orders/${inv.purchase_order_id}`}>{inv.purchase_order_number ?? "zobraziť"}</a></dd></div>}
              <div><dt className="text-slate-500">Vystavená</dt><dd>{formatDate(inv.issue_date)}</dd></div>
              <div><dt className="text-slate-500">Dodanie (DUZP)</dt><dd>{formatDate(inv.tax_point_date)}</dd></div>
              <div><dt className="text-slate-500">Splatnosť</dt><dd className={inv.overdue ? "font-semibold text-crit-600" : undefined}>{formatDate(inv.due_date)}</dd></div>
              <div className="col-span-2"><dt className="text-slate-500">Režim DPH</dt><dd>{VAT_MODE_LABEL[inv.vat_mode]}</dd></div>
              {inv.approved_at && <div><dt className="text-slate-500">Schválená</dt><dd>{formatDateTime(inv.approved_at)}</dd></div>}
              {inv.note && <div className="col-span-full"><dt className="text-slate-500">Poznámka</dt><dd className="whitespace-pre-line">{inv.note}</dd></div>}
            </dl>
          </Card>

          <Card title={`Riadky (${inv.lines.length})`}>
            {inv.lines.length === 0 ? <EmptyState title="Bez riadkov" text="Pridajte aspoň jeden riadok, potom faktúru schváľte." /> : (
              <div className="overflow-x-auto">
                <table {...cardTable("w-full min-w-[680px] text-sm", "Popis", ...(received ? ["Náklad"] : []), "!Množstvo", "Cena/MJ", "DPH", "!Bez DPH", ...(inv.can_edit ? [""] : []))}>
                  <thead><tr className="text-left text-xs uppercase text-slate-500">
                    <th className="py-2 pr-3">Popis</th>{received && <th className="py-2 pr-3">Náklad</th>}
                    <th className="py-2 pr-3 text-right">Množstvo</th><th className="py-2 pr-3 text-right">Cena/MJ</th>
                    <th className="py-2 pr-3 text-right">DPH</th><th className="py-2 pr-3 text-right">Bez DPH</th>{inv.can_edit && <th />}
                  </tr></thead>
                  <Rows className="divide-y divide-slate-100">
                    {inv.lines.map((l) => (
                      <tr key={l.id}>
                        <td className="py-2 pr-3">{l.description}</td>
                        {received && <td className="py-2 pr-3 text-slate-500">{COST_TYPE_LABEL[l.cost_type]}{l.budget_code && <span className="font-mono text-xs"> · {l.budget_code}</span>}</td>}
                        <td className="py-2 pr-3 text-right tabular-nums">{formatNumber(l.quantity)} {l.unit}</td>
                        <td className="py-2 pr-3 text-right tabular-nums">{formatNumber(l.unit_price)}</td>
                        <td className="py-2 pr-3 text-right tabular-nums">{formatNumber(l.vat_rate, 1)} %</td>
                        <td className="py-2 pr-3 text-right font-medium tabular-nums">{formatMoney(l.net_amount, cur)}</td>
                        {inv.can_edit && <td className="py-1">
                          <ActionButton action={deleteInvoiceLine} variant="ghost" pendingText="…" fields={{ invoice_id: inv.id, line_id: l.id }}>Zmazať</ActionButton>
                        </td>}
                      </tr>
                    ))}
                  </Rows>
                </table>
              </div>
            )}
            <div className="mt-4 flex justify-end">
              <table className="text-sm">
                <caption className="sr-only">Rekapitulácia DPH</caption>
                <thead><tr className="text-right text-xs uppercase text-slate-500"><th className="py-1 pr-4 text-left">Sadzba</th><th className="py-1 pr-4">Základ</th><th className="py-1">DPH</th></tr></thead>
                <tbody>
                  {inv.vat_summary.map((r) => (
                    <tr key={r.vat_rate} className="text-right tabular-nums"><td className="py-1 pr-4 text-left">{formatNumber(r.vat_rate, 1)} %</td>
                      <td className="py-1 pr-4">{formatMoney(r.net, cur)}</td><td className="py-1">{formatMoney(r.vat, cur)}</td></tr>
                  ))}
                  <tr className="border-t border-slate-300 text-right font-semibold tabular-nums">
                    <td className="py-1 pr-4 text-left">Spolu</td><td className="py-1 pr-4">{formatMoney(inv.total_net, cur)}</td><td className="py-1">{formatMoney(inv.total_vat, cur)}</td>
                  </tr>
                  <tr className="text-right text-base font-bold tabular-nums"><td className="py-1 pr-4 text-left">K úhrade</td><td colSpan={2} className="py-1">{formatMoney(inv.total_gross, cur)}</td></tr>
                </tbody>
              </table>
            </div>
            {inv.vat_mode === "reverse_charge" && <p className="mt-2 text-xs text-slate-500">Prenesenie daňovej povinnosti – daň odvedie príjemca plnenia.</p>}
          </Card>

          {inv.status !== "draft" && (
            <Card title={`Úhrady (${inv.payments.length})`}
              actions={<span className="text-sm text-slate-600">Uhradené {formatMoney(inv.paid_amount, cur)} · zostáva <strong>{formatMoney(inv.remaining, cur)}</strong></span>}>
              {inv.payments.length === 0 ? <p className="text-sm text-slate-500">Zatiaľ bez úhrad.</p> : (
                <ul className="divide-y divide-slate-100 text-sm">
                  {inv.payments.map((p) => (
                    <li key={p.id} className="flex items-center gap-3 py-2">
                      <span className="w-24">{formatDate(p.paid_on)}</span>
                      <span className="w-24 text-slate-500">{METHOD_LABEL[p.method] ?? p.method}</span>
                      <span className="flex-1 text-slate-500">{p.note}</span>
                      <span className="font-medium tabular-nums">{formatMoney(p.amount, cur)}</span>
                      {can(membership, "invoice.pay") && <ActionButton action={deletePayment} variant="ghost" pendingText="…"
                        confirm="Zrušiť túto úhradu?" fields={{ invoice_id: inv.id, payment_id: p.id }}>Zrušiť</ActionButton>}
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          )}
        </div>

        <div className="flex min-w-0 flex-col gap-6">
          {!received && (
            <Card title="PDF faktúry">
              {/* Bežný odkaz: ide o stiahnutie súboru, nie o prechod v aplikácii. */}
              <a href={`/invoices/${inv.id}/pdf`} className="inline-flex min-h-11 items-center rounded-lg border border-slate-300 bg-surface px-4 text-sm font-semibold hover:bg-slate-50">
                {draft ? "Stiahnuť návrh v PDF" : "Stiahnuť PDF"}
              </a>
              {!draft && !inv.partner_address && <p className="mt-2 text-xs text-slate-500">Faktúra nemá zapísanú adresu odberateľa, v PDF bude chýbať.</p>}
            </Card>
          )}
          {send && (
            <Card title={inv.overdue ? "Poslať pripomienku" : "Poslať odberateľovi"}>
              <SendPanel kind="invoice" subjectId={inv.id} options={send} openLabel={inv.overdue ? "Poslať pripomienku" : "Poslať faktúru"} />
              <SendHistory items={send.history} />
            </Card>
          )}
          {!received && draft && inv.can_edit && <Card title="Odberateľ"><PartnerAddressForm key={inv.version} invoiceId={inv.id} version={inv.version} address={inv.partner_address} /></Card>}
          {inv.marks ? (
            <Card title="Pečiatka a podpis">
              <div className="flex flex-wrap items-center gap-4">
                {inv.marks.stamp && <InkImage data={inv.marks.stamp} alt="Pečiatka firmy" className="max-h-24 max-w-40 object-contain" />}
                {inv.marks.signature && <InkImage data={inv.marks.signature} alt="Vlastnoručný podpis" className="max-h-20 max-w-40 object-contain" />}
              </div>
              <p className="mt-3 text-xs text-slate-500">Pridal(a): {inv.marks.created_by_name ?? "—"} · {formatDateTime(inv.marks.created_at)}</p>
              {inv.can_mark && <ActionButton action={unmarkInvoice} variant="ghost" confirm="Odstrániť pečiatku a podpis z faktúry?" fields={{ invoice_id: inv.id }}>Odstrániť a podpísať znova</ActionButton>}
            </Card>
          ) : inv.can_mark && (
            <Card title="Pečiatka a podpis"><MarksForm invoiceId={inv.id} stampAvailable={inv.stamp_available} orgId={membership.organization_id} /></Card>
          )}
          {inv.can_edit && <ActionCard title="Pridať riadok"><LineForm invoiceId={inv.id} currency={cur} vatMode={inv.vat_mode} codes={codes} received={received} /></ActionCard>}
          {draft && inv.can_approve && (
            <Card title={received ? "Schválenie" : "Vystavenie"}>
              <p className="mb-3 text-sm text-slate-600">
                {received ? "Po schválení sa faktúra uzamkne a jej suma bez DPH sa zapíše ako náklad stavby."
                  : "Pri vystavení sa pridelí ďalšie číslo z číselnej rady a faktúra sa uzamkne."}
              </p>
              <ActionButton action={approveInvoice} variant="primary" fields={{ invoice_id: inv.id, project_id: inv.project_id, version: inv.version }}
                confirm={received ? "Schváliť faktúru a zapísať náklad do stavby?" : "Vystaviť faktúru a prideliť číslo?"}>
                {received ? "Schváliť faktúru" : "Vystaviť faktúru"}
              </ActionButton>
            </Card>
          )}
          {draft && inv.can_edit && (
            <ActionButton action={deleteInvoice} variant="ghost" confirm="Zmazať návrh faktúry?" fields={{ invoice_id: inv.id, project_id: inv.project_id }}>
              Zmazať návrh
            </ActionButton>
          )}
          {canPay && inv.payment_state !== "paid" && <ActionCard title="Zapísať úhradu"><PaymentForm invoiceId={inv.id} currency={cur} remaining={inv.remaining} /></ActionCard>}
          {inv.status === "approved" && inv.can_approve && (
            <Card title="Storno">
              {inv.payments.length > 0 ? <p className="text-sm text-slate-600">Faktúra má úhrady. Pred stornom ich zrušte.</p>
                : <CancelForm invoiceId={inv.id} projectId={inv.project_id} />}
            </Card>
          )}
        </div>
      </div>
    </>
  );
}
