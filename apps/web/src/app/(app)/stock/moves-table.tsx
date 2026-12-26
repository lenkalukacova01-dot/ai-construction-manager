import Link from "next/link";
import { formatDate, formatMoney, formatNumber } from "@/lib/i18n";
import { KIND_LABEL, type Movement } from "@/lib/types-stock";
import { Table, Td } from "@/components/data-table";
import { Badge } from "@/components/ui";

export function KindBadge({ m }: { m: Movement }) {
  return <Badge tone={m.reverses_id ? "neutral" : m.kind === "receipt" || m.kind === "return" ? "ok" : m.kind === "issue" || m.kind === "transfer" ? "info" : "warn"}>{m.reverses_id ? "Storno" : KIND_LABEL[m.kind]}</Badge>;
}
/** História pohybov; stornovaný pohyb ostáva viditeľný. */
export function MovesTable({ moves, item = true }: { moves: Movement[]; item?: boolean }) {
  if (moves.length === 0) return <p className="text-sm text-slate-500">Žiadne pohyby.</p>;
  return (
    <Table min={860} head={["!Dátum", "Pohyb", "Doklad", ...(item ? ["!Položka"] : []), "Sklad", "Stavba, osoba, dôvod", "!>Množstvo", ">Pred → po", "!>Suma"]} title={1}>
      {moves.map((m) => (
        <tr key={m.id} className={m.reversed_by_id ? "text-slate-400" : undefined}>
          <Td className="whitespace-nowrap">{formatDate(m.movement_date)}</Td><Td><KindBadge m={m} />{m.reversed_by_id && <span className="ml-1 text-xs">stornované</span>}</Td>
          <Td className="whitespace-nowrap"><Link className="font-medium text-accent-700" href={`/stock/movements/${m.id}`}>{m.doc_no ?? `č. ${m.seq}`}</Link></Td>
          {item && <Td><Link className="hover:underline" href={`/stock/items/${m.material_id}`}>{m.material_name}</Link></Td>}
          <Td className="whitespace-nowrap">{m.warehouse_code}{m.location_code && ` / ${m.location_code}`}</Td>
          <Td className="text-slate-500">{[m.project_number, m.person_name, m.supplier_name, m.reason ?? m.note].filter(Boolean).join(" · ") || "—"}</Td>
          <Td r>{Number(m.quantity) > 0 && "+"}{formatNumber(m.quantity)} {m.unit}</Td><Td r className="text-slate-500">{m.quantity_before === null ? "—" : `${formatNumber(m.quantity_before)} → ${formatNumber(m.quantity_after)}`}</Td><Td r>{formatMoney(m.amount, m.currency)}</Td>
        </tr>
      ))}
    </Table>
  );
}
