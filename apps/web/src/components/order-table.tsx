import { cardLabels } from "@/components/data-table";
import Link from "next/link";
import { formatDate, formatMoney } from "@/lib/i18n";
import { PO_STATUS_LABEL, PO_STATUS_TONE, type OrderSummary } from "@/lib/types-procurement";
import { Badge } from "./ui";

export function OrderTable({ orders, showProject = true, showSupplier = true }: { orders: OrderSummary[]; showProject?: boolean; showSupplier?: boolean }) {
  return (
    <div className="overflow-x-auto">
      <table className="cards t2 w-full min-w-[720px] text-sm" style={cardLabels("Číslo", "Predmet", ...(showSupplier ? ["Dodávateľ"] : []), ...(showProject ? ["Stavba"] : []), "Dodanie", "Stav", "Bez DPH")}>
        <thead><tr className="text-left text-xs uppercase text-slate-500">
          <th className="py-2 pr-3">Číslo</th><th className="py-2 pr-3">Predmet</th>
          {showSupplier && <th className="py-2 pr-3">Dodávateľ</th>}{showProject && <th className="py-2 pr-3">Stavba</th>}
          <th className="py-2 pr-3">Dodanie</th><th className="py-2 pr-3">Stav</th><th className="py-2 pr-3 text-right">Bez DPH</th>
        </tr></thead>
        <tbody className="divide-y divide-slate-100">
          {orders.map((o) => (
            <tr key={o.id}>
              <td className="py-2 pr-3 whitespace-nowrap font-mono text-xs">
                <Link className="text-accent-700 hover:underline" href={`/orders/${o.id}`}>{o.number ?? "návrh"}</Link>
              </td>
              <td className="py-2 pr-3"><Link className="hover:underline" href={`/orders/${o.id}`}>{o.title}</Link>
                {o.rejection_reason && o.status === "draft" && <div className="text-xs text-crit-600">Vrátená: {o.rejection_reason}</div>}
              </td>
              {showSupplier && <td className="py-2 pr-3"><Link className="hover:underline" href={`/suppliers/${o.supplier_id}`}>{o.supplier_name}</Link></td>}
              {showProject && <td className="py-2 pr-3 text-slate-600">{o.project_number}</td>}
              <td className="py-2 pr-3 whitespace-nowrap">{o.delivery_date ? formatDate(o.delivery_date) : "—"}</td>
              <td className="py-2 pr-3 whitespace-nowrap"><Badge tone={PO_STATUS_TONE[o.status]}>{PO_STATUS_LABEL[o.status]}</Badge></td>
              <td className="py-2 pr-3 text-right font-medium tabular-nums whitespace-nowrap">{formatMoney(o.total_net, o.currency)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Stars({ value }: { value: string | null }) {
  if (value === null) return <span className="text-slate-400">bez hodnotenia</span>;
  const n = Math.round(Number(value));
  return <span title={`${value.replace(".", ",")} z 5`} className="whitespace-nowrap text-amber-500">{"★".repeat(n)}<span className="text-slate-300">{"★".repeat(5 - n)}</span>
    <span className="ml-1 text-xs text-slate-600">{Number(value).toFixed(1).replace(".", ",")}</span></span>;
}
