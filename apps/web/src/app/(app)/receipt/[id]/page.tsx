import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { UUID } from "@/lib/form-data";
import { formatDate, formatDateTime, formatNumber } from "@/lib/i18n";
import { ActionButton } from "@/components/action-button";
import { Dl } from "@/components/data-table";
import { Alert, Card, PageHeader } from "@/components/ui";
import { confirmReceipt } from "../../stock/actions";

export const metadata: Metadata = { title: "Prevzatie materiálu" };
type Receipt = { id: string; doc_no: string | null; movement_date: string; material: string; quantity: string; unit: string; warehouse: string; project: string | null; note: string | null; issued_by: string | null; confirmed_at: string | null; can_confirm: boolean; reversed: boolean };

/** Potvrdenie prevzatia; otvorí ho aj pracovník bez prístupu do skladu, ale iba svoju výdajku. */
export default async function ReceiptPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!UUID.test(id)) notFound();
  const r = await api<Receipt>(`/stock/receipts/${id}`).catch((e) => { if (e instanceof ApiError && e.status === 404) notFound(); throw e; });
  return <div className="max-w-xl"><PageHeader title="Prevzatie materiálu" subtitle={r.doc_no ?? undefined} />
    <Card title={r.material} actions={<strong className="tabular-nums">{formatNumber(r.quantity)} {r.unit}</strong>}>
      <Dl items={[["Stavba", r.project], ["Zo skladu", r.warehouse], ["Dátum", formatDate(r.movement_date)], ["Vydal", r.issued_by], ["Poznámka", r.note]]} />
      <div className="mt-5">{r.reversed ? <Alert tone="warn">Výdajka bola stornovaná.</Alert> : r.confirmed_at ? <Alert tone="ok">Prevzatie potvrdené {formatDateTime(r.confirmed_at)}.</Alert> : r.can_confirm ? <ActionButton action={confirmReceipt} fields={{ movement_id: id }} variant="primary">Potvrdiť prevzatie</ActionButton> : <Alert tone="info">Čaká na potvrdenie osobou, ktorá materiál prevzala.</Alert>}</div>
    </Card></div>;
}
