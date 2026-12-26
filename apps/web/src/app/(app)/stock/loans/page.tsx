import type { Metadata } from "next";
import Link from "next/link";
import { api } from "@/lib/api";
import { formatDate, formatNumber } from "@/lib/i18n";
import type { Catalog } from "@/lib/types-stock";
import { Table, Td } from "@/components/data-table";
import { Card, EmptyState } from "@/components/ui";
import { stockAccess } from "../data";
import { WebOperation } from "../forms";

export const metadata: Metadata = { title: "Výpožičky" };
type Loan = { employee_id: string; name: string | null; material_id: string; code: string; material_name: string; unit: string; quantity: string; since: string };

export default async function LoansPage() {
  const { orgId } = await stockAccess();
  const [loans, catalog] = await Promise.all([api<Loan[]>(`/organizations/${orgId}/stock/loans`), api<Catalog>(`/organizations/${orgId}/stock/catalog`)]);
  const tools = { ...catalog, materials: catalog.materials.filter((m) => m.item_type !== "consumable") };
  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <Card className="min-w-0 xl:col-span-2" title={`Vypožičané (${loans.length})`}>
        {loans.length === 0 ? <EmptyState title="Nič nie je vypožičané" text="Výpožička eviduje, kto má pri sebe náradie, drobný inventár alebo vratný obal." /> : (
          <Table head={["Osoba", "!Položka", "!>Množstvo", "+Od"]} min={460}>{loans.map((l) => <tr key={l.employee_id + l.material_id}><Td className="font-medium">{l.name}</Td><Td><Link className="text-accent-700" href={`/stock/items/${l.material_id}`}>{l.code} · {l.material_name}</Link></Td><Td r>{formatNumber(l.quantity)} {l.unit}</Td><Td>{formatDate(l.since)}</Td></tr>)}</Table>
        )}
      </Card>
      {catalog.permissions.includes("stock.transfer") && tools.materials.length > 0 && <Card title="Vypožičať alebo vrátiť"><WebOperation catalog={tools} kinds={["lend", "lend_return"]} /></Card>}
    </div>
  );
}
