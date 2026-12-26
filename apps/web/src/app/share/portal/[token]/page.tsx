import Link from "next/link";
import { Mail, Phone } from "lucide-react";
import { formatBytes, formatDate, formatDateTime, formatMoney } from "@/lib/i18n";
import { DOC_CATEGORY_LABEL } from "@/lib/types-economy";
import { daysText, type PublicActivity, type PublicPhase } from "@/lib/types-portal";
import { Badge, Card } from "@/components/ui";
import { loadPortal, portalMetadata } from "./load";

export const metadata = portalMetadata;

function Progress({ value, label }: { value: number; label: string }) {
  return (
    <div role="progressbar" aria-label={label} aria-valuenow={value} aria-valuemin={0} aria-valuemax={100} className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
      <div className={value >= 100 ? "h-full bg-ok-solid" : "h-full bg-accent-600"} style={{ width: `${value}%` }} />
    </div>
  );
}

const dates = (x: { start_date: string; end_date: string }) => x.start_date === x.end_date ? formatDate(x.start_date) : `${formatDate(x.start_date)} – ${formatDate(x.end_date)}`;

function ActivityRow({ a }: { a: PublicActivity }) {
  const done = a.done || a.progress_pct >= 100;
  return (
    <li className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 py-2 text-sm">
      <span className="min-w-40 flex-1 [overflow-wrap:anywhere]">{a.name}{a.is_milestone && <span className="text-slate-500"> (míľnik)</span>}
        <span className="block text-xs text-slate-500">{dates(a)}</span></span>
      {done ? <Badge tone="ok">Hotovo</Badge> : a.progress_pct > 0 ? <Badge tone="info">{a.progress_pct} %</Badge> : <Badge>Naplánované</Badge>}
    </li>
  );
}

function Phase({ p }: { p: PublicPhase }) {
  return (
    <li className="py-4 first:pt-0 last:pb-0">
      <div className="mb-2 flex items-baseline justify-between gap-3"><h3 className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{p.name}</h3><span className="text-sm tabular-nums">{p.progress_pct} %</span></div>
      <Progress value={p.progress_pct} label={p.name} />
      <p className="mt-1 text-xs text-slate-500">{dates(p)}</p>
      {p.activities.length > 0 && <ul className="mt-2 divide-y divide-slate-100">{p.activities.map((a) => <ActivityRow key={a.id} a={a} />)}</ul>}
    </li>
  );
}

/** Portál investora: bez prihlásenia, iba to, čo firma vybrala. Zmenové listy vidí iba odkaz s právom podpisovať. */
export default async function PortalPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  const r = await loadPortal(token);
  if ("error" in r) return r.error;
  const p = r.portal;
  const base = `/share/portal/${token}`;
  const waiting = p.changes.filter((c) => c.can_respond).length;
  return (
    <main className="mx-auto flex max-w-3xl flex-col gap-5 p-4 pb-10 sm:p-8">
      <header>
        <p className="text-sm text-slate-500">{p.organization}</p>
        <h1 className="text-2xl font-bold text-slate-900 [overflow-wrap:anywhere]">{p.name}</h1>
        {p.address && <p className="mt-1 text-sm text-slate-600">{p.address}</p>}
      </header>
      {p.message && <p className="whitespace-pre-line rounded-lg bg-blue-50 px-4 py-3 text-slate-800 [overflow-wrap:anywhere]">{p.message}</p>}
      {p.changes.length > 0 && <Card title={waiting ? `Čaká na váš podpis (${waiting})` : "Zmeny"}>
        <ul className="divide-y divide-slate-100">
          {p.changes.map((c) => (
            <li key={c.id} className="flex flex-wrap items-center gap-3 py-3 first:pt-0 last:pb-0">
              <div className="min-w-48 flex-1 text-sm [overflow-wrap:anywhere]">
                <p className="font-semibold">{c.code} {c.title}</p>
                <p className="text-slate-600">{formatMoney(c.total_net, c.currency)} bez DPH · {daysText(c.days_extension)}</p>
                {c.responded_at && <p className="text-xs text-slate-500">{c.response === "approved" ? "Schválené podpisom" : "Zamietnuté"}: {c.response_name}, {formatDateTime(c.responded_at)}</p>}
              </div>
              {c.can_respond ? <Link prefetch={false} href={`${base}/change/${c.id}`} className="inline-flex min-h-11 items-center rounded-lg bg-accent-600 px-4 text-sm font-semibold text-on-accent hover:bg-accent-500">Pozrieť a podpísať</Link>
                : <a href={`${base}/files/${c.id}`} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center text-sm text-accent-700 underline">Otvoriť PDF</a>}
            </li>
          ))}
        </ul>
      </Card>}
      <Card title="Postup a termíny">
        {p.progress_pct === null ? <p className="text-sm text-slate-500">Harmonogram ešte nie je zverejnený.</p> : <>
          <div className="mb-5">
            <div className="mb-2 flex items-baseline justify-between gap-3"><span className="text-sm text-slate-600">Hotové</span><span className="text-3xl font-bold tabular-nums text-slate-900">{p.progress_pct} %</span></div>
            <Progress value={p.progress_pct} label="Postup celej stavby" />
            <p className="mt-2 text-sm text-slate-600">Začiatok {formatDate(p.start_date)}, plánované dokončenie <b className="text-slate-900">{formatDate(p.end_date)}</b></p>
          </div>
          <ul className="divide-y divide-slate-200 border-t border-slate-200 pt-4">{p.phases.map((x) => <Phase key={x.id ?? "bez"} p={x} />)}</ul>
        </>}
      </Card>
      {p.photos.length > 0 && <Card title={`Fotky zo stavby (${p.photos.length})`}>
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          {p.photos.map((f) => (
            <li key={f.id}><a href={`${base}/files/${f.id}`} target="_blank" rel="noreferrer" className="block text-sm">
              {/* eslint-disable-next-line @next/next/no-img-element -- zmenšená kópia cez overenú trasu */}
              <img src={`${base}/files/${f.id}?nahlad=1`} alt={f.caption ?? "Fotka zo stavby"} loading="lazy" className="aspect-[4/3] w-full rounded-lg border border-slate-200 object-cover" />
              <span className="mt-1 block [overflow-wrap:anywhere]">{f.caption}</span><span className="text-xs text-slate-500">{formatDate(f.taken_on)}</span></a></li>
          ))}
        </ul>
      </Card>}
      {p.documents.length > 0 && <Card title={`Dokumenty (${p.documents.length})`}>
        <ul className="divide-y divide-slate-100">
          {p.documents.map((d) => (
            <li key={d.id}><a href={`${base}/files/${d.id}`} className="flex min-h-14 flex-col justify-center py-2 text-sm">
              <span className="font-semibold text-accent-700 [overflow-wrap:anywhere]">{d.title}</span>
              <span className="text-xs text-slate-500">{DOC_CATEGORY_LABEL[d.category]} · {formatDate(d.uploaded_at)} · {formatBytes(d.size_bytes)}</span></a></li>
          ))}
        </ul>
      </Card>}
      {(p.contact_name || p.contact_phone || p.contact_email) && <Card title="Kontakt">
        {p.contact_name && <p className="font-semibold">{p.contact_name}</p>}
        <div className="mt-3 flex flex-wrap gap-2">
          {p.contact_phone && <a className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-accent-600 px-4 text-sm font-semibold text-on-accent" href={`tel:${p.contact_phone.replace(/[^+0-9]/g, "")}`}><Phone size={16} aria-hidden />{p.contact_phone}</a>}
          {p.contact_email && <a className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-slate-300 px-4 text-sm font-semibold [overflow-wrap:anywhere]" href={`mailto:${p.contact_email}?subject=${encodeURIComponent(p.name)}`}><Mail size={16} aria-hidden />{p.contact_email}</a>}
        </div>
      </Card>}
      <p className="text-xs text-slate-500">Odkaz je určený iba vám a platí do {formatDate(p.expires_at)}.</p>
    </main>
  );
}
