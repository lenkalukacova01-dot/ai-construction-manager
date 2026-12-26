import type { Metadata } from "next";
import { Mail, Phone } from "lucide-react";
import { apiPublicRaw } from "@/lib/api";
import { formatBytes, formatDate, formatDateTime, formatMoney, formatNumber } from "@/lib/i18n";
import { DOC_CATEGORY_LABEL } from "@/lib/types-economy";
import { answerText, type LastAnswer, type PublicIssue, type PublicOrder, type PublicSupplierPortal } from "@/lib/types-portal";
import { SEVERITY_LABEL, SEVERITY_TONE } from "@/lib/types-quality";
import { Badge, Card } from "@/components/ui";
import { AnswerForm } from "./answer-form";

export const metadata: Metadata = { title: "Podklady k stavbe", robots: { index: false, follow: false }, referrer: "no-referrer" };

const Answered = ({ a, order }: { a: LastAnswer; order: boolean }) => (
  <p className="rounded-lg bg-slate-50 px-3 py-2 text-sm [overflow-wrap:anywhere]">Vaša posledná odpoveď: <b>{answerText(a, order)}</b> ({a.name}, {formatDateTime(a.created_at)}){a.note && <>. {a.note}</>}</p>
);
const Reply = ({ children }: { children: React.ReactNode }) => (
  <details className="group"><summary className="inline-flex min-h-11 cursor-pointer items-center rounded-lg bg-accent-600 px-4 text-sm font-semibold text-on-accent hover:bg-accent-500 group-open:mb-3">Odpovedať</summary>{children}</details>
);

function Issue({ i, token }: { i: PublicIssue; token: string }) {
  return (
    <li className="flex flex-col gap-3 py-4 first:pt-0 last:pb-0">
      <div>
        <div className="flex flex-wrap items-start gap-2"><h3 className="min-w-40 flex-1 font-semibold text-slate-900 [overflow-wrap:anywhere]">{i.title}</h3>
          {i.status === "resolved" ? <Badge tone="info">Čaká na kontrolu</Badge> : <Badge tone={SEVERITY_TONE[i.severity]}>Závažnosť: {SEVERITY_LABEL[i.severity].toLowerCase()}</Badge>}</div>
        <p className="mt-1 text-sm text-slate-600 [overflow-wrap:anywhere]">{[i.location, i.due_date && `odstrániť do ${formatDate(i.due_date)}`].filter(Boolean).join(" · ")}</p>
      </div>
      {i.description && <p className="whitespace-pre-line text-sm [overflow-wrap:anywhere]">{i.description}</p>}
      {i.corrective_action && <p className="whitespace-pre-line text-sm [overflow-wrap:anywhere]"><b>Čo treba urobiť:</b> {i.corrective_action}</p>}
      {i.reopen_reason && i.status === "open" && <p className="text-sm text-crit-600 [overflow-wrap:anywhere]"><b>Vrátené po kontrole:</b> {i.reopen_reason}</p>}
      {i.photos.length > 0 && <ul className="grid grid-cols-3 gap-2 sm:grid-cols-4">
        {i.photos.map((f, n) => (
          <li key={f}><a href={`/share/supplier/${token}/files/${f}`} target="_blank" rel="noreferrer">
            {/* eslint-disable-next-line @next/next/no-img-element -- zmenšená kópia cez overenú trasu */}
            <img src={`/share/supplier/${token}/files/${f}?nahlad=1`} alt={`Fotka ${n + 1}: ${i.title}`} loading="lazy" className="aspect-square w-full rounded-lg border border-slate-200 object-cover" /></a></li>
        ))}
      </ul>}
      {i.answer && <Answered a={i.answer} order={false} />}
      {i.status === "open" && <Reply><AnswerForm token={token} kind="quality_issue" subjectId={i.id} due={i.due_date} /></Reply>}
    </li>
  );
}

function Order({ o, token }: { o: PublicOrder; token: string }) {
  return (
    <li className="flex flex-col gap-3 py-4 first:pt-0 last:pb-0">
      <div><h3 className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{o.number} {o.title}</h3>
        <p className="mt-1 text-sm text-slate-600 [overflow-wrap:anywhere]">{formatMoney(o.total_net, o.currency)} bez DPH{o.delivery_date && ` · dodanie ${formatDate(o.delivery_date)}`}{o.delivery_address && ` · ${o.delivery_address}`}</p></div>
      <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 px-3 text-sm">
        {o.lines.map((l, n) => <li key={n} className="flex flex-wrap justify-between gap-x-3 py-2"><span className="min-w-40 flex-1 [overflow-wrap:anywhere]">{l.description}</span>
          <span className="tabular-nums text-slate-600">{formatNumber(l.quantity)} {l.unit} · {formatMoney(l.net_amount, o.currency)}</span></li>)}
      </ul>
      {o.answer && <Answered a={o.answer} order />}
      {o.can_respond ? <Reply><AnswerForm token={token} kind="purchase_order" subjectId={o.id} due={o.delivery_date} /></Reply> : <p className="text-sm text-slate-500">Dodané.</p>}
    </li>
  );
}

/** Portál subdodávateľa: bez prihlásenia, iba veci jednej firmy na jednej stavbe. */
export default async function SupplierSharePage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  const res = /^[0-9a-f]{64}$/.test(token) ? await apiPublicRaw(`/public/supplier-portals/${token}`) : null;
  if (!res?.ok) {
    const down = !!res && res.status >= 500;
    return (
      <main className="mx-auto max-w-xl p-8">
        <h1 className="text-xl font-semibold">{down ? "Portál sa nepodarilo otvoriť" : "Odkaz nie je platný"}</h1>
        <p className="mt-2 text-slate-600">{down ? "Skúste to, prosím, o chvíľu znova." : "Odkaz neexistuje alebo jeho platnosť skončila. Požiadajte stavebnú firmu o nový."}</p>
      </main>
    );
  }
  const p = (await res.json()) as PublicSupplierPortal;
  const open = p.issues.filter((i) => i.status === "open").length;
  const empty = p.issues.length + p.orders.length + p.activities.length + p.documents.length === 0;
  return (
    <main className="mx-auto flex max-w-3xl flex-col gap-5 p-4 pb-10 sm:p-8">
      <header>
        <p className="text-sm text-slate-500">{p.organization} pre {p.supplier}</p>
        <h1 className="text-2xl font-bold text-slate-900 [overflow-wrap:anywhere]">{p.name}</h1>
        {p.address && <p className="mt-1 text-sm text-slate-600">{p.address}</p>}
      </header>
      {empty && <Card title="Zatiaľ tu nič nie je"><p className="text-sm text-slate-600">Keď vám firma niečo pridelí, nájdete to na tejto stránke.</p></Card>}
      {p.issues.length > 0 && <Card title={open ? `Nedostatky na odstránenie (${open})` : "Nedostatky"}>
        <ul className="divide-y divide-slate-200">{p.issues.map((i) => <Issue key={i.id} i={i} token={token} />)}</ul></Card>}
      {p.orders.length > 0 && <Card title={`Objednávky (${p.orders.length})`}>
        <ul className="divide-y divide-slate-200">{p.orders.map((o) => <Order key={o.id} o={o} token={token} />)}</ul></Card>}
      {p.activities.length > 0 && <Card title="Vaše termíny">
        <ul className="divide-y divide-slate-100">{p.activities.map((a) => (
          <li key={a.id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 py-2 text-sm"><span className="min-w-40 flex-1 [overflow-wrap:anywhere]"><b>{a.name}</b>
            <span className="block text-slate-600">{a.start_date === a.end_date ? formatDate(a.start_date) : `${formatDate(a.start_date)} – ${formatDate(a.end_date)}`}</span></span>
            {a.done ? <Badge tone="ok">Hotovo</Badge> : a.progress_pct > 0 ? <Badge tone="info">{a.progress_pct} %</Badge> : <Badge>Naplánované</Badge>}</li>))}</ul></Card>}
      {p.documents.length > 0 && <Card title={`Výkresy a dokumenty (${p.documents.length})`}>
        <p className="mb-2 text-sm text-slate-600">Tu je vždy platná verzia. Pred prácou si ju otvorte znova.</p>
        <ul className="divide-y divide-slate-100">{p.documents.map((d) => (
          <li key={d.id}><a href={`/share/supplier/${token}/files/${d.id}`} className="flex min-h-14 flex-col justify-center py-2 text-sm">
            <span className="font-semibold text-accent-700 [overflow-wrap:anywhere]">{d.title}</span>
            <span className="text-xs text-slate-500">{DOC_CATEGORY_LABEL[d.category]} · verzia {d.version_no} · {formatDate(d.uploaded_at)} · {formatBytes(d.size_bytes)}</span></a></li>))}</ul></Card>}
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
