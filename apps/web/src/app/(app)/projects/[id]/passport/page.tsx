import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/i18n";
import { ASSET_KIND, dueTone, warrantyActive, type ProjectPassport } from "@/lib/types-passport";
import { ActionButton } from "@/components/action-button";
import { AssetForm, PassportForm, PassportLabels } from "@/components/passport-forms";
import { Alert, Badge, Card, EmptyState } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { publishPassport, renewCode } from "../../../passport-actions";
import { loadProject } from "../context";

export const metadata: Metadata = { title: "Pas budovy" };

function HandoverCard({ id }: { id: string }) {
  return (
    <Card title="Odovzdanie stavby">
      <p className="mb-3 text-sm text-slate-600">Pas, dokumenty a protokoly v jednom ZIP pre investora alebo správcu, s kontrolou, čo ešte chýba.</p>
      <Link className="inline-flex min-h-11 items-center rounded-lg border border-slate-300 bg-surface px-4 text-sm font-semibold hover:bg-slate-50" href={`/projects/${id}/passport/handover`}>Pripraviť dokumentáciu</Link>
    </Card>
  );
}

export default async function ProjectPassportPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { project, may } = await loadProject(id);
  if (!may("passport.read")) notFound();
  const { passport: p, assets, can_write, can_publish } = await api<ProjectPassport>(`/projects/${id}/passport`);
  if (!p) {
    return (
      <div className="flex max-w-2xl flex-col gap-6">
        <Card title="Pas budovy">
          <p className="mb-4 text-sm text-slate-600">Po odovzdaní stavby naskenuje správca QR kód na kotolni či rozvádzači a uvidí výrobcu, záruku, revízie a fotky zakrytých rozvodov. Bez prihlásenia a bez interných údajov firmy.</p>
          {can_write ? <PassportForm projectId={id} passport={null} defaults={{ name: project.name, address: project.site_address }} /> : <EmptyState title="Pas ešte nebol založený" text="Založí ho vedenie stavby. Potom ho uvidíte tu." />}
        </Card>
        {can_publish && <HandoverCard id={id} />}
      </div>
    );
  }
  const active = assets.filter((a) => !a.archived);
  const archived = assets.filter((a) => a.archived);
  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <div className="flex min-w-0 flex-col gap-6 xl:col-span-2">
        {p.is_published ? <Alert tone="ok">Pas je zverejnený od {formatDate(p.published_at)}. QR kódy fungujú pre každého, kto ich naskenuje.</Alert>
          : <Alert tone="info">Pas nie je zverejnený. Štítky môžete vytlačiť už teraz, po naskenovaní však zatiaľ nič nezobrazia.</Alert>}
        <Card title={`Zariadenia a miesta (${active.length})`}>
          {active.length === 0 ? <EmptyState title="Zatiaľ nič" text="Pridajte kotolňu, rozvádzač alebo miesto so zakrytými rozvodmi." /> : (
            <ul className="divide-y divide-slate-100">{active.map((a) => (
              <li key={a.id} className="flex flex-wrap items-start justify-between gap-3 py-3 text-sm">
                <div className="min-w-0">
                  <Link href={`/passports/assets/${a.id}`} className="text-base font-semibold text-accent-700 hover:underline">{a.name}</Link>
                  <p className="text-slate-600">{[ASSET_KIND[a.kind], a.location, [a.manufacturer, a.model].filter(Boolean).join(" ")].filter(Boolean).join(" · ")}</p>
                  <p className="text-xs text-slate-500">Súbory: {a.files_total}, z toho viditeľné po naskenovaní: {a.files_public} · revízie: {a.revisions_total} · naskenované: {a.scan_count}×</p>
                </div>
                <div className="flex flex-wrap gap-2">
                  {a.next_due && <Badge tone={dueTone(a.next_due)}>Revízia do {formatDate(a.next_due)}</Badge>}
                  {a.warranty_until && <Badge tone={warrantyActive(a.warranty_until) ? "ok" : "neutral"}>{warrantyActive(a.warranty_until) ? "Záruka do" : "Záruka skončila"} {formatDate(a.warranty_until)}</Badge>}
                </div>
              </li>))}</ul>
          )}
          {archived.length > 0 && <details className="mt-4 text-sm"><summary className="cursor-pointer text-slate-600">Vyradené z pasu ({archived.length})</summary>
            <ul className="mt-2">{archived.map((a) => <li key={a.id}><Link className="text-accent-700 hover:underline" href={`/passports/assets/${a.id}`}>{a.name}</Link></li>)}</ul></details>}
        </Card>
        {can_write && <ActionCard title="Pridať zariadenie alebo miesto"><AssetForm projectId={id} /></ActionCard>}
      </div>
      <div className="flex min-w-0 flex-col gap-6">
        <Card title="QR kód budovy">
          <div className="flex gap-4">
            {/* eslint-disable-next-line @next/next/no-img-element -- vygenerovaný SVG obrázok */}
            <img src={p.code.qr} alt="QR kód budovy" className="h-32 w-32 shrink-0 bg-white" />
            <div className="min-w-0 text-sm text-slate-600">
              <p>Zobrazí zoznam všetkých zariadení v budove. Kód na zariadení zobrazí iba to jedno zariadenie.</p>
              {p.is_published && <a className="mt-2 inline-block font-semibold text-accent-700 hover:underline" href={p.code.url} target="_blank" rel="noreferrer">Pozrieť očami správcu</a>}
            </div>
          </div>
          {can_publish && (
            <div className="mt-4 flex flex-wrap gap-2">
              <ActionButton action={publishPassport} fields={{ project_id: id, version: p.version, published: String(!p.is_published) }} variant={p.is_published ? "secondary" : "primary"}
                confirm={p.is_published ? "Skryť pas? Vytlačené QR kódy prestanú zobrazovať údaje, kým ho znova nezverejníte." : "Zverejniť pas? Údaje uvidí každý, kto naskenuje QR kód."}>
                {p.is_published ? "Skryť pas" : "Zverejniť pas"}</ActionButton>
              <ActionButton action={renewCode} fields={{ project_id: id }} variant="ghost" confirm="Vymeniť QR kód budovy? Už vytlačený štítok budovy prestane fungovať.">Vymeniť kód</ActionButton>
            </div>
          )}
        </Card>
        {can_publish && <HandoverCard id={id} />}
        <Card title="Tlač štítkov"><PassportLabels projectId={id} assets={active} /></Card>
        {can_write && <Card title="Údaje o budove"><PassportForm key={p.version} projectId={id} passport={p} /></Card>}
      </div>
    </div>
  );
}
