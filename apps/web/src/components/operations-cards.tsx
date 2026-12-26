import Link from "next/link";
import { AlertTriangle } from "lucide-react";
import { formatDate, formatMoney, formatNumber } from "@/lib/i18n";
import type { Operations } from "@/lib/types-ops";
import { Card } from "./ui";

const late = (v: string) => Number(v) > 0; // iba na zvýraznenie, nie na výpočty

function Row({ label, value, warn, note, sub }: { label: string; value: string; warn?: boolean; note?: string; sub?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-1.5">
      <dt className={`text-sm text-slate-600 ${sub ? "pl-4 text-xs" : ""}`}>{label}{note && <span className="ml-1 text-xs text-slate-400">{note}</span>}</dt>
      <dd className={`flex items-center gap-1 font-semibold tabular-nums ${warn ? "text-crit-600" : "text-slate-900"}`}>
        {warn && <AlertTriangle size={14} aria-label="upozornenie" />}{value}
      </dd>
    </div>
  );
}

/** Prevádzkové karty MVP 2: faktúry a cash flow mesiaca, sklad, čakajúce schválenia. Sekcie bez oprávnenia sa nezobrazia. */
export function OperationsCards({ ops }: { ops: Operations }) {
  const { invoices, stock, attendance, diary } = ops;
  const hr = ops.hr ?? null;
  const pending = (attendance && attendance.to_approve_entries > 0) || (diary && diary.unsigned_entries > 0)
    || (invoices && invoices.drafts_to_approve > 0) || (hr && hr.leave_to_approve > 0);
  if (!invoices && !stock && !attendance && !diary && !hr) return null;
  return (
    <div className="mb-6 grid gap-6 lg:grid-cols-2 xl:grid-cols-3">
      {invoices && (
        <Card title={invoices.company_wide ? "Faktúry a peniaze" : "Faktúry vašich stavieb"}
          actions={<Link href="/invoices" className="text-sm text-accent-700 hover:underline">Faktúry</Link>}>
          {invoices.totals.length === 0 ? <p className="text-sm text-slate-500">Žiadne otvorené faktúry ani úhrady v tomto mesiaci.</p> :
            invoices.totals.map((t) => (
              <dl key={t.currency} className="divide-y divide-slate-100">
                <Row label="Pohľadávky" value={formatMoney(t.receivables_open, t.currency)} />
                <Row sub label="z toho po splatnosti" value={formatMoney(t.receivables_overdue, t.currency)} warn={late(t.receivables_overdue)} />
                <Row label="Záväzky" value={formatMoney(t.payables_open, t.currency)} />
                <Row sub label="z toho po splatnosti" value={formatMoney(t.payables_overdue, t.currency)} warn={late(t.payables_overdue)} />
                <Row label="Prijaté tento mesiac" value={formatMoney(t.income_month, t.currency)} />
                <Row label="Zaplatené tento mesiac" value={formatMoney(t.expense_month, t.currency)} />
              </dl>
            ))}
          {invoices.overdue.length > 0 && (
            <div className="mt-3 border-t border-slate-200 pt-3">
              <p className="mb-1 text-xs font-semibold uppercase text-slate-500">Najdlhšie po splatnosti</p>
              <ul className="text-sm">
                {invoices.overdue.map((i) => (
                  <li key={i.id} className="flex justify-between gap-2 py-0.5">
                    <Link href={`/invoices/${i.id}`} className="truncate text-accent-700 hover:underline">
                      {i.direction === "issued" ? "↗" : "↘"} {i.partner_name} {i.number ? `· ${i.number}` : ""}
                    </Link>
                    <span className="whitespace-nowrap tabular-nums text-slate-600">{formatDate(i.due_date)} · {formatMoney(i.remaining, i.currency)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {invoices.company_wide && <p className="mt-3 text-sm"><Link href="/cash-flow" className="text-accent-700 hover:underline">Cash flow po mesiacoch →</Link></p>}
        </Card>
      )}
      {stock && (
        <Card title="Sklad" actions={<Link href="/stock" className="text-sm text-accent-700 hover:underline">Sklad</Link>}>
          <dl className="divide-y divide-slate-100">
            {Object.keys(stock.value_by_currency).length === 0 ? <Row label="Hodnota zásob" value={formatMoney("0")} /> :
              Object.entries(stock.value_by_currency).map(([c, v]) => <Row key={c} label="Hodnota zásob" value={formatMoney(v, c)} />)}
            <Row label="Materiál pod minimom" value={String(stock.low_stock_count)} warn={stock.low_stock_count > 0} />
          </dl>
          {stock.low_stock.length > 0 && (
            <ul className="mt-2 text-sm">
              {stock.low_stock.map((m) => (
                <li key={m.material_id} className="flex justify-between gap-2 py-0.5">
                  <span className="truncate">{m.name}</span>
                  <span className="whitespace-nowrap tabular-nums text-slate-600">{formatNumber(m.quantity)} / {formatNumber(m.min_quantity)} {m.unit}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}
      {hr && (
        <Card title="Ľudia" actions={<Link href="/leave" className="text-sm text-accent-700 hover:underline">Neprítomnosti</Link>}>
          <dl className="divide-y divide-slate-100">
            <Row label="Dnes neprítomní" value={String(hr.absent_today)} />
            {hr.documents_expired !== null && <Row label="Neplatné doklady (BOZP, prehliadky…)" value={String(hr.documents_expired)} warn={hr.documents_expired > 0} />}
            {hr.documents_expiring !== null && <Row label="Doklady s končiacou platnosťou" value={String(hr.documents_expiring)} warn={hr.documents_expiring > 0} />}
          </dl>
          {hr.absent_names.length > 0 && <p className="mt-2 text-sm text-slate-600">{hr.absent_names.join(", ")}{hr.absent_today > hr.absent_names.length ? " …" : ""}</p>}
          {hr.documents_expired !== null && (hr.documents_expired > 0 || (hr.documents_expiring ?? 0) > 0) && (
            <p className="mt-2 text-sm"><Link href="/employees" className="text-accent-700 hover:underline">Zobraziť doklady →</Link></p>
          )}
        </Card>
      )}
      {(attendance || diary || (invoices && invoices.drafts_to_approve > 0) || (hr && hr.leave_to_approve > 0)) && (
        <Card title="Čaká na vás">
          {!pending ? <p className="text-sm text-slate-500">Nič nečaká na schválenie ani podpis.</p> : (
            <ul className="flex flex-col gap-2 text-sm">
              {attendance && attendance.to_approve_entries > 0 && (
                <li><Link href="/attendance" className="text-accent-700 hover:underline">
                  Schváliť hodiny: {attendance.to_approve_entries} záznamov ({formatNumber(attendance.to_approve_hours, 2)} h)</Link></li>
              )}
              {diary && diary.unsigned_entries > 0 && (
                <li><Link href="/projects" className="text-accent-700 hover:underline">
                  Podpísať denník: {diary.unsigned_entries} záznamov{diary.oldest_unsigned ? `, najstarší ${formatDate(diary.oldest_unsigned)}` : ""}</Link></li>
              )}
              {hr && hr.leave_to_approve > 0 && (
                <li><Link href="/leave" className="text-accent-700 hover:underline">Schváliť neprítomnosti: {hr.leave_to_approve}</Link></li>
              )}
              {invoices && invoices.drafts_to_approve > 0 && (
                <li><Link href="/invoices?f=draft" className="text-accent-700 hover:underline">Schváliť faktúry: {invoices.drafts_to_approve}</Link></li>
              )}
            </ul>
          )}
        </Card>
      )}
    </div>
  );
}
