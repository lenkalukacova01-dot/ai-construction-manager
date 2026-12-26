import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { canAny } from "@/lib/permissions";
import { PO_STATUSES, PO_STATUS_LABEL, type OrderSummary, type PoStatus } from "@/lib/types-procurement";
import { Card, EmptyState, PageHeader, cx } from "@/components/ui";
import { OrderTable } from "@/components/order-table";
import { ExportLink } from "@/components/export-link";

export const metadata: Metadata = { title: "Objednávky" };

export default async function OrdersPage({ searchParams }: { searchParams: Promise<{ status?: string }> }) {
  const { membership: m } = await getActiveMembership();
  if (!canAny(m, "purchase.read.all", "purchase.read.assigned")) notFound();
  const org = m.organization_id;
  const wanted = (await searchParams).status;
  const status = PO_STATUSES.includes(wanted as PoStatus) ? (wanted as PoStatus) : undefined;
  const approver = canAny(m, "purchase.approve.all", "purchase.approve.assigned");
  const [orders, queue] = await Promise.all([
    api<OrderSummary[]>(`/organizations/${org}/purchase-orders`, { query: { status } }),
    approver ? api<OrderSummary[]>(`/organizations/${org}/purchase-orders`, { query: { scope: "approve" } }) : Promise.resolve([]),
  ]);
  return (
    <>
      <PageHeader title="Objednávky" subtitle="Nákup materiálu a služieb: návrh → schválenie → dodávka → faktúra"
        actions={<Link className="text-sm text-accent-700 hover:underline" href="/suppliers">Dodávatelia →</Link>} />
      {queue.length > 0 && (
        <Card className="mb-6" title={`Čaká na vaše schválenie (${queue.length})`}><OrderTable orders={queue} /></Card>
      )}
      <nav aria-label="Filtrovať podľa stavu" className="mb-4 flex flex-wrap gap-2">
        {[undefined, ...PO_STATUSES].map((s) => (
          <a key={s ?? "all"} href={s ? `?status=${s}` : "?"} aria-current={s === status ? "page" : undefined}
            className={cx("rounded-full px-3 py-1 text-sm", s === status ? "bg-accent-600 text-on-accent" : "bg-slate-100 text-slate-700 hover:bg-slate-200")}>
            {s ? PO_STATUS_LABEL[s] : "Všetky"}
          </a>
        ))}
      </nav>
      <Card title={`Objednávky (${orders.length})`} actions={orders.length > 0 && <ExportLink href={`/exports/lists/orders${status ? `?status=${status}` : ""}`} />}>
        {orders.length === 0 ? <EmptyState title="Žiadne objednávky" text="Novú objednávku vytvoríte v karte Objednávky na stavbe." /> : <OrderTable orders={orders} />}
      </Card>
    </>
  );
}
