import type { Metadata } from "next";
import Link from "next/link";
import { Mail, Phone } from "lucide-react";
import type { ReactNode } from "react";
import { apiPublicRaw } from "@/lib/api";
import { formatBytes, formatDate } from "@/lib/i18n";
import { ASSET_KIND, dueTone, FILE_CATEGORY, REVISION_RESULT, REVISION_TONE, warrantyActive, type PublicFile, type PublicPassport } from "@/lib/types-passport";
import { Badge, Card } from "@/components/ui";

export const metadata: Metadata = { title: "Pas budovy", robots: { index: false, follow: false }, referrer: "no-referrer" };

/** Stránka po naskenovaní QR kódu na zariadení. Bez prihlásenia; zobrazí iba to, čo firma zverejnila. */
export default async function PublicPassportPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  const res = /^[0-9a-f]{24}$/.test(token) ? await apiPublicRaw(`/public/passports/${token}`) : null;
  if (!res?.ok) {
    const down = !!res && res.status >= 500;
    return (
      <main className="mx-auto max-w-xl p-6">
        <h1 className="text-xl font-semibold">{down ? "Pas budovy sa nepodarilo načítať" : "Tento QR kód nič nezobrazuje"}</h1>
        <p className="mt-2 text-slate-600">{down ? "Skúste stránku o chvíľu obnoviť." : "Pas budovy ešte nie je zverejnený alebo bol štítok vymenený za nový. Obráťte sa na firmu, ktorá budovu odovzdala."}</p>
        {!down && /^[0-9a-f]{24}$/.test(token) && <StaffLink token={token} />}
      </main>
    );
  }
  const p = (await res.json()) as PublicPassport;
  const a = p.asset;
  return (
    <main className="mx-auto flex max-w-2xl flex-col gap-4 p-4 pb-10">
      <header className="pt-2">
        <p className="text-sm text-slate-500">{[p.building.name, p.building.address].filter(Boolean).join(", ")}</p>
        <h1 className="text-2xl font-bold text-slate-900">{a ? a.name : p.building.name}</h1>
        <p className="mt-1 text-sm text-slate-600">{a ? [ASSET_KIND[a.kind], a.location].filter(Boolean).join(" · ") : "Pas budovy"}</p>
        {a && <div className="mt-3 flex flex-wrap gap-2">
          {a.warranty_until && <Badge tone={warrantyActive(a.warranty_until) ? "ok" : "neutral"}>{warrantyActive(a.warranty_until) ? "V záruke do" : "Záruka skončila"} {formatDate(a.warranty_until)}</Badge>}
          {a.next_due && <Badge tone={dueTone(a.next_due)}>{dueTone(a.next_due) === "crit" ? "Revízia mala byť do" : "Ďalšia revízia do"} {formatDate(a.next_due)}</Badge>}
        </div>}
      </header>
      {a ? <AssetView token={token} a={a} /> : (
        <Card title={`Zariadenia a miesta (${p.assets.length})`}>
          <ul className="divide-y divide-slate-100">{p.assets.map((x) => (
            <li key={x.token}><Link href={`/pas/${x.token}`} prefetch={false} className="flex min-h-14 flex-col justify-center py-3">
              <span className="font-semibold text-accent-700">{x.name}</span>
              <span className="text-sm text-slate-600">{[ASSET_KIND[x.kind], x.location].filter(Boolean).join(" · ")}</span>
              {x.next_due && <span className="mt-1"><Badge tone={dueTone(x.next_due)}>Revízia do {formatDate(x.next_due)}</Badge></span>}
            </Link></li>))}</ul>
        </Card>
      )}
      <Card title="Kontakt">
        <p className="font-semibold">{p.company.name}</p>
        {p.company.contact_name && <p className="text-sm text-slate-600">{p.company.contact_name}</p>}
        <div className="mt-3 flex flex-wrap gap-2">
          {p.company.phone && <a className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-accent-600 px-4 text-sm font-semibold text-on-accent" href={`tel:${p.company.phone.replace(/ /g, "")}`}><Phone size={16} />{p.company.phone}</a>}
          {p.company.email && <a className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-slate-300 px-4 text-sm font-semibold" href={`mailto:${p.company.email}?subject=${encodeURIComponent(`${p.building.name}${a ? `: ${a.name}` : ""}`)}`}><Mail size={16} />{p.company.email}</a>}
        </div>
        {p.building.intro && <p className="mt-3 whitespace-pre-line text-sm">{p.building.intro}</p>}
        {p.building.handover_date && <p className="mt-3 text-xs text-slate-500">Budova odovzdaná {formatDate(p.building.handover_date)}</p>}
      </Card>
      <StaffLink token={token} />
    </main>
  );
}

function StaffLink({ token }: { token: string }) {
  return <p className="mt-2 text-xs text-slate-500">Pracujete vo firme, ktorá pas spravuje? <a className="text-accent-700 underline" href={`/passports/open/${token}`}>Otvoriť v aplikácii</a></p>;
}

function AssetView({ token, a }: { token: string; a: NonNullable<PublicPassport["asset"]> }) {
  const href = (f: PublicFile) => `/pas/${token}/files/${f.id}`;
  const images = a.files.filter((f) => f.mime_type.startsWith("image/"));
  const hidden = images.filter((f) => f.category === "hidden");
  const photos = images.filter((f) => f.category !== "hidden" && !f.revision_id);
  const docs = a.files.filter((f) => !f.mime_type.startsWith("image/") && !f.revision_id);
  const row = (label: string, value: ReactNode) => value ? <div><dt className="text-slate-500">{label}</dt><dd className="font-medium">{value}</dd></div> : null;
  const gallery = (title: string, files: PublicFile[]) => files.length > 0 && (
    <Card title={title}>
      <ul className="grid grid-cols-2 gap-3">{files.map((f) => (
        <li key={f.id}><a href={href(f)} target="_blank" rel="noreferrer" className="block text-sm">
          {/* eslint-disable-next-line @next/next/no-img-element -- zmenšená kópia cez overenú trasu */}
          <img src={`${href(f)}?nahlad=1`} alt={f.caption ?? FILE_CATEGORY[f.category]} loading="lazy" className="aspect-[4/3] w-full rounded-lg border border-slate-200 object-cover" />
          {f.caption && <span className="mt-1 block">{f.caption}</span>}
        </a></li>))}</ul>
    </Card>
  );
  const link = (f: PublicFile) => <a key={f.id} href={href(f)} target="_blank" rel="noreferrer" className="flex min-h-11 items-center justify-between gap-3 text-sm">
    <span className="font-semibold text-accent-700">{f.caption ?? FILE_CATEGORY[f.category]}</span><span className="whitespace-nowrap text-xs text-slate-500">{f.mime_type === "application/pdf" ? "PDF" : "Fotka"}, {formatBytes(f.size_bytes)}</span></a>;
  return (
    <>
      {(a.manufacturer || a.model || a.serial_number || a.installed_on || a.warranty_note) && <Card title="Zariadenie">
        <dl className="grid grid-cols-2 gap-3 text-sm">
          {row("Výrobca", a.manufacturer)}{row("Typ", a.model)}{row("Výrobné číslo", a.serial_number)}{row("V prevádzke od", a.installed_on && formatDate(a.installed_on))}
        </dl>
        {a.warranty_note && <p className="mt-3 text-sm"><span className="text-slate-500">Podmienky záruky: </span>{a.warranty_note}</p>}
      </Card>}
      {gallery("Zakryté rozvody", hidden)}
      {a.revisions.length > 0 && <Card title="Revízie a servis">
        <ul className="divide-y divide-slate-100 text-sm">{a.revisions.map((r) => (
          <li key={r.id} className="py-3 first:pt-0 last:pb-0">
            <div className="flex flex-wrap items-center justify-between gap-2"><p className="font-semibold">{r.title}</p><Badge tone={REVISION_TONE[r.result]}>{REVISION_RESULT[r.result]}</Badge></div>
            <p className="text-slate-600">{formatDate(r.performed_on)}{r.performed_by ? `, ${r.performed_by}` : ""}</p>
            {r.note && <p className="mt-1 whitespace-pre-line">{r.note}</p>}
            {a.files.filter((f) => f.revision_id === r.id).map(link)}
          </li>))}</ul>
      </Card>}
      {a.instructions && <Card title="Obsluha a údržba"><p className="whitespace-pre-line text-sm">{a.instructions}</p></Card>}
      {docs.length > 0 && <Card title="Dokumenty">{docs.map(link)}</Card>}
      {gallery("Fotky", photos)}
    </>
  );
}
