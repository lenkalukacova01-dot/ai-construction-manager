import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { UUID } from "@/lib/form-data";
import { formatDate, formatDateTime, formatMoney, formatNumber } from "@/lib/i18n";
import type { Movement } from "@/lib/types-stock";
import { ActionButton } from "@/components/action-button";
import { Dl } from "@/components/data-table";
import { Alert, Card } from "@/components/ui";
import { confirmReceipt } from "../../actions";
import { stockAccess } from "../../data";
import { ReverseForm } from "../../forms";
import { KindBadge } from "../../moves-table";

export const metadata: Metadata = { title: "Skladový doklad" };

export default async function MovementPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!UUID.test(id)) notFound();
  const { manage, approve } = await stockAccess();
  const m = await api<Movement>(`/stock-movements/${id}`).catch((e) => { if (e instanceof ApiError && e.status === 404) notFound(); throw e; });
  const reversible = manage && !m.reverses_id && !m.reversed_by_id && !["transfer", "return"].includes(m.kind) && (approve || !(m.inventory_id || ["adjustment", "writeoff"].includes(m.kind)));
  return (
    <div className="max-w-3xl">
      <Card title={<>{m.doc_no ?? `Pohyb č. ${m.seq}`} <KindBadge m={m} /></>} actions={<a className="text-sm font-semibold text-accent-700" href={`/stock/movements/${id}/document`}>Stiahnuť PDF</a>}>
        {m.reversed_by_id && <div className="mb-4"><Alert tone="warn">Pohyb bol stornovaný. <Link className="underline" href={`/stock/movements/${m.reversed_by_id}`}>Zobraziť storno</Link></Alert></div>}
        <Dl items={[
          ["Položka", <Link key="m" className="text-accent-700" href={`/stock/items/${m.material_id}`}>{m.material_code} · {m.material_name}</Link>], ["Množstvo", `${formatNumber(m.quantity)} ${m.unit}`],
          ["Stav pred", m.quantity_before === null ? null : `${formatNumber(m.quantity_before)} ${m.unit}`], ["Stav po", m.quantity_after === null ? null : `${formatNumber(m.quantity_after)} ${m.unit}`],
          ["Sklad a pozícia", `${m.warehouse_code}${m.location_code ? ` / ${m.location_code}` : ""}`], ["Suma", formatMoney(m.amount, m.currency)], ["Dátum", formatDate(m.movement_date)], ["Zapísané", formatDateTime(m.created_at)],
          ["Vykonané v teréne", m.occurred_at && formatDateTime(m.occurred_at)], ["Zapísal", m.author_name], ["Osoba", m.person_name], ["Stavba", m.project_number], ["Položka rozpočtu", m.budget_code],
          ["Vozidlo", m.vehicle_id && <Link key="v" className="text-accent-700" href={`/fleet/${m.vehicle_id}`}>{m.vehicle_code}</Link>], ["Dodávateľ", m.supplier_name], ["Číslo dokladu", m.document_number], ["Dôvod", m.reason], ["Poznámka", m.note],
          ["Inventúra", m.inventory_id && <Link key="i" className="text-accent-700" href={`/stock/inventories/${m.inventory_id}`}>zobraziť</Link>],
          ...(m.kind === "issue" && !m.reverses_id ? [["Prevzatie", m.confirmed_at ? `${m.confirmed_by_name}, ${formatDateTime(m.confirmed_at)}` : "nepotvrdené"] as [string, string]] : []),
        ]} />
        {m.file_ids.length > 0 && <ul className="mt-4 flex flex-wrap gap-3 text-sm">{m.file_ids.map((f, i) => <li key={f}><a className="font-semibold text-accent-700" href={`/stock/files/${f}`} target="_blank" rel="noreferrer">Príloha {i + 1}</a></li>)}</ul>}
        <div className="mt-5 flex flex-wrap items-start gap-4">
          {m.can_confirm && <ActionButton action={confirmReceipt} fields={{ movement_id: id }} variant="primary">Potvrdiť prevzatie</ActionButton>}
          {reversible && <ReverseForm movementId={id} />}
        </div>
      </Card>
    </div>
  );
}
