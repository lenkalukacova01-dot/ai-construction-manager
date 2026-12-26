import type { Metadata } from "next";
import { api } from "@/lib/api";
import { formatDateTime, formatMoney, formatNumber } from "@/lib/i18n";
import { OPERATION, type StockRequest } from "@/lib/types-stock";
import { ActionButton } from "@/components/action-button";
import { Table, Td } from "@/components/data-table";
import { Badge, Card, EmptyState } from "@/components/ui";
import { cancelRequest } from "../actions";
import { stockAccess } from "../data";
import { DecisionForm } from "../forms";

export const metadata: Metadata = { title: "Schvaľovanie skladu" };

export default async function ApprovalsPage() {
  const { orgId, approve } = await stockAccess();
  const [open, done] = await Promise.all([true, false].map((pending) => api<StockRequest[]>(`/organizations/${orgId}/stock/requests`, { query: { pending: String(pending) } })));
  return (
    <div className="flex flex-col gap-6">
      {open.length === 0 ? <Card><EmptyState title="Nič nečaká na schválenie" text="Pohyby nad limitom a citlivé položky sa zobrazia tu. Do schválenia sa stav skladu nemení." /></Card> : (
        <div className="grid gap-4 lg:grid-cols-2">{open.map((r) => (
          <Card key={r.id} title={`${OPERATION[r.kind]}: ${r.material_name}`} actions={<strong className="tabular-nums">{formatNumber(r.quantity)} {r.unit}</strong>}>
            <p className="text-sm text-slate-600">{r.approval_reason}</p>
            <p className="mt-1 text-sm">{[r.warehouse_code, r.project, r.reason, r.note].filter(Boolean).join(" · ")}</p>
            <p className="mt-1 text-xs text-slate-500">{r.author_name}, {formatDateTime(r.created_at)}. Odhad hodnoty {formatMoney(r.estimated_value)}, na sklade {formatNumber(r.stock_quantity ?? 0)} {r.unit}.</p>
            {r.file_ids.map((f, i) => <a key={f} className="mr-3 text-sm font-semibold text-accent-700" href={`/stock/files/${f}`} target="_blank" rel="noreferrer">Príloha {i + 1}</a>)}
            <div className="mt-3">{approve && !r.mine ? <DecisionForm requestId={r.id} /> : r.mine ? <ActionButton action={cancelRequest} fields={{ request_id: r.id }}>Stiahnuť žiadosť</ActionButton> : <Badge tone="warn">čaká na schvaľovateľa</Badge>}</div>
          </Card>))}</div>
      )}
      {done.length > 0 && <Card title="Rozhodnuté"><Table head={["!Kedy", "!Operácia", "Položka", "!>Množstvo", "Žiadal", "Rozhodol", "!Výsledok"]} title={2}>{done.map((r) => (
        <tr key={r.id}><Td className="whitespace-nowrap">{r.decided_at && formatDateTime(r.decided_at)}</Td><Td>{OPERATION[r.kind]}</Td><Td>{r.material_name}</Td><Td r>{formatNumber(r.quantity)} {r.unit}</Td><Td>{r.author_name}</Td><Td>{r.decided_by_name}</Td>
          <Td><Badge tone={r.status === "done" ? "ok" : "neutral"}>{r.status === "done" ? `schválené ${r.doc_no ?? ""}` : r.status === "rejected" ? "zamietnuté" : "stiahnuté"}</Badge>{r.decision_note && <span className="block text-xs text-slate-500">{r.decision_note}</span>}</Td></tr>))}</Table></Card>}
    </div>
  );
}
