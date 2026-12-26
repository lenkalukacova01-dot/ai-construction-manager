import Link from "next/link";
import { notFound } from "next/navigation";
import { formatDateTime, formatMoney } from "@/lib/i18n";
import { daysText } from "@/lib/types-portal";
import { ConsentForm } from "@/components/consent-form";
import { Alert, Card } from "@/components/ui";
import { loadPortal, portalMetadata } from "../../load";
import { answerChange } from "../../actions";

export const metadata = portalMetadata;

export default async function PortalChangePage({ params }: { params: Promise<{ token: string; itemId: string }> }) {
  const { token, itemId } = await params;
  const r = await loadPortal(token);
  if ("error" in r) return r.error;
  const c = r.portal.changes.find((x) => x.id === itemId);
  if (!c) notFound();
  const base = `/share/portal/${token}`;
  return (
    <main className="mx-auto flex max-w-xl flex-col gap-5 p-4 sm:p-8">
      <Link prefetch={false} href={base} className="text-sm text-accent-700 underline">Späť na stavbu</Link>
      <header>
        <p className="text-sm text-slate-500">{r.portal.name}</p>
        <h1 className="text-2xl font-bold text-slate-900 [overflow-wrap:anywhere]">Zmenový list {c.code}: {c.title}</h1>
        <p className="mt-1 text-slate-600">{formatMoney(c.total_net, c.currency)} bez DPH · {daysText(c.days_extension)}</p>
      </header>
      <a href={`${base}/files/${c.id}`} target="_blank" rel="noreferrer" className="inline-flex min-h-12 items-center justify-center rounded-lg bg-accent-600 px-4 font-semibold text-on-accent hover:bg-accent-500">Otvoriť PDF</a>
      {c.can_respond ? <Card title="Vaše vyjadrenie"><ConsentForm action={answerChange} hidden={{ token, item_id: c.id }} /></Card>
        : <Alert tone="ok">Odpoveď je odoslaná: <b>{c.response === "approved" ? "zmenu ste schválili" : "zmenu ste zamietli"}</b> ({c.response_name}, {formatDateTime(c.responded_at)}).</Alert>}
    </main>
  );
}
