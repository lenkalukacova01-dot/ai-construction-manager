import { cardLabels } from "@/components/data-table";
import Link from "next/link";
import { formatDate, formatMoney } from "@/lib/i18n";
import { sumMoney } from "@/lib/money";
import { Badge } from "@/components/ui";
import { DIRECTION_LABEL, PAYMENT_STATE_LABEL, STATUS_LABEL, type Invoice } from "@/lib/types-finance";

export function statusTone(i: Invoice) {
  if (i.status === "cancelled") return "neutral" as const;
  if (i.status === "draft") return "info" as const;
  if (i.payment_state === "paid") return "ok" as const;
  return i.overdue ? ("crit" as const) : ("warn" as const);
}

export function InvoiceTable({ invoices, showProject }: { invoices: Invoice[]; showProject: boolean }) {
  // Súčty len pre jednu menu; pri viacerých menách sa nesčítava naprieč menami.
  const currencies = [...new Set(invoices.map((i) => i.currency))];
  const live = invoices.filter((i) => i.status === "approved");
  return (
    <div className="overflow-x-auto">
      <table className="cards w-full min-w-[820px] text-sm" style={cardLabels("Číslo", "Typ", "Partner", ...(showProject ? ["Stavba"] : []), "Splatnosť", "Stav", "Spolu s DPH", "Zostáva")}>
        <thead><tr className="text-left text-xs uppercase text-slate-500">
          <th className="py-2 pr-3">Číslo</th><th className="py-2 pr-3">Typ</th><th className="py-2 pr-3">Partner</th>
          {showProject && <th className="py-2 pr-3">Stavba</th>}
          <th className="py-2 pr-3">Splatnosť</th><th className="py-2 pr-3">Stav</th>
          <th className="py-2 pr-3 text-right">Spolu s DPH</th><th className="py-2 pr-3 text-right">Zostáva</th>
        </tr></thead>
        <tbody className="divide-y divide-slate-100">
          {invoices.map((i) => (
            <tr key={i.id} className={i.status === "cancelled" ? "text-slate-400" : undefined}>
              <td className="py-2 pr-3 font-medium">
                <Link href={`/invoices/${i.id}`} className="text-accent-700 hover:underline">{i.number ?? "(návrh)"}</Link>
              </td>
              <td className="py-2 pr-3">{DIRECTION_LABEL[i.direction]}</td>
              <td className="py-2 pr-3">{i.partner_name}</td>
              {showProject && <td className="py-2 pr-3 text-slate-500">{i.project_number}</td>}
              <td className="py-2 pr-3 whitespace-nowrap">{formatDate(i.due_date)}</td>
              <td className="py-2 pr-3 whitespace-nowrap">
                <Badge tone={statusTone(i)}>
                  {i.status === "approved" ? (i.overdue ? "Po splatnosti" : PAYMENT_STATE_LABEL[i.payment_state]) : STATUS_LABEL[i.status]}
                </Badge>
              </td>
              <td className="py-2 pr-3 text-right tabular-nums">{formatMoney(i.total_gross, i.currency)}</td>
              <td className="py-2 pr-3 text-right font-medium tabular-nums">{i.status === "approved" ? formatMoney(i.remaining, i.currency) : "—"}</td>
            </tr>
          ))}
        </tbody>
        {currencies.length === 1 && live.length > 0 && (
          <tfoot><tr className="border-t border-slate-300 font-semibold">
            <td className="py-2 pr-3" colSpan={showProject ? 6 : 5}>Spolu schválené ({live.length})</td>
            <td data-label="Spolu s DPH" className="py-2 pr-3 text-right tabular-nums">{formatMoney(sumMoney(live.map((i) => i.total_gross)), currencies[0])}</td>
            <td data-label="Zostáva" className="py-2 pr-3 text-right tabular-nums">{formatMoney(sumMoney(live.map((i) => i.remaining)), currencies[0])}</td>
          </tr></tfoot>
        )}
      </table>
    </div>
  );
}
