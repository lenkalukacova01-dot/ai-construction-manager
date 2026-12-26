import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { formatDate, formatDateTime, formatMoney } from "@/lib/i18n";
import { DOC_CATEGORY_LABEL } from "@/lib/types-economy";
import { daysText, type Portal } from "@/lib/types-portal";
import { ActionButton } from "@/components/action-button";
import { PortalChangeForm, PortalDocumentForm, PortalLinkForm, PortalPhotoPicker, PortalSettingsForm } from "@/components/portal-forms";
import { PortalSwitch } from "@/components/portal-switch";
import { Badge, Card } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { addPortalDocument, removePortalItem, revokePortalLink } from "../../../portal-actions";
import { loadProject } from "../context";

export const metadata: Metadata = { title: "Portál investora" };

export default async function PortalPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { may } = await loadProject(id);
  if (!may("diary.share")) notFound();
  const p = await api<Portal>(`/projects/${id}/portal`);
  const remove = (itemId: string, label: string) => (
    <ActionButton action={removePortalItem} fields={{ item_id: itemId }} variant="ghost" pendingText="…" confirm={`Odobrať z portálu: ${label}?`}>Odobrať</ActionButton>
  );
  return (<>
    <PortalSwitch projectId={id} active="investor" />
    <div className="grid gap-6 xl:grid-cols-3">
      <div className="flex min-w-0 flex-col gap-6 xl:col-span-2">
        <Card title="Čo investor vidí">
          <p className="mb-4 text-sm text-slate-600">
            Postup a termíny sa berú priamo z <Link className="text-accent-700 underline" href={`/projects/${id}/schedule`}>harmonogramu</Link>
            {p.activities === 0 ? ", ktorý je zatiaľ prázdny" : ""}. Fotky, dokumenty a zmeny vyberáte vy. Náklady, rozpočet, faktúry a mená pracovníkov v portáli nie sú.
          </p>
          <PortalSettingsForm key={p.settings.version} projectId={id} s={p.settings} />
        </Card>
        <Card title={`Fotky (${p.photos.length})`}>
          {p.photos.length > 0 && <ul className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {p.photos.map((f) => (
              <li key={f.id} className="flex flex-col gap-1 text-xs">
                {/* eslint-disable-next-line @next/next/no-img-element -- krátkodobý podpísaný odkaz */}
                {f.url && <img src={f.url} alt={f.caption ?? "Fotka zo stavby"} loading="lazy" className="aspect-[4/3] w-full rounded-lg border border-slate-200 object-cover" />}
                <span className="[overflow-wrap:anywhere]">{f.caption ?? "Bez popisu"}<span className="block text-slate-500">{formatDate(f.taken_on)}</span></span>
                {remove(f.id, f.caption ?? "fotka")}
              </li>
            ))}
          </ul>}
          <PortalPhotoPicker projectId={id} photos={p.more_photos} />
        </Card>
        <Card title={`Dokumenty (${p.documents.length})`}>
          {p.documents.length > 0 && <ul className="mb-4 divide-y divide-slate-100">
            {p.documents.map((d) => (
              <li key={d.id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                <span className="min-w-40 flex-1 [overflow-wrap:anywhere]"><span className="font-medium">{d.title}</span>
                  <span className="block text-xs text-slate-500">{DOC_CATEGORY_LABEL[d.category]} · verzia {d.version_no}</span></span>
                {d.current_version_no > d.version_no && <>
                  <Badge tone="warn">je novšia verzia {d.current_version_no}</Badge>
                  <ActionButton action={addPortalDocument} fields={{ project_id: id, document_id: d.document_id }} pendingText="…">Zverejniť novšiu</ActionButton></>}
                {remove(d.id, d.title)}
              </li>
            ))}
          </ul>}
          <PortalDocumentForm projectId={id} documents={p.more_documents} />
        </Card>
        {(p.changes.length > 0 || p.can_sign_links) && <Card title={`Zmenové listy na podpis (${p.changes.length})`}>
          {p.changes.length > 0 && <ul className="mb-4 divide-y divide-slate-100">
            {p.changes.map((c) => (
              <li key={c.item_id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                <span className="min-w-40 flex-1 [overflow-wrap:anywhere]">
                  <Link className="font-medium text-accent-700 hover:underline" href={`/projects/${id}/changes/${c.change_id}`}>{c.code} {c.title}</Link>
                  <span className="block text-xs text-slate-500">{formatMoney(c.total_net, c.currency)} bez DPH · {daysText(c.days_extension)}</span>
                  {c.responded_at && <span className="block text-xs text-slate-600">{c.response_name}, {formatDateTime(c.responded_at)}{c.response_note && `: ${c.response_note}`}</span>}
                </span>
                <Badge tone={c.response === "approved" ? "ok" : c.response === "rejected" ? "crit" : "warn"}>{c.response === "approved" ? "Podpísané" : c.response === "rejected" ? "Zamietnuté" : "Čaká na podpis"}</Badge>
                {remove(c.item_id, c.code)}
              </li>
            ))}
          </ul>}
          {p.changes.length === 0 && p.more_changes.length === 0 && <p className="text-sm text-slate-500">Zatiaľ nie je schválený žiadny zmenový list.</p>}
          <PortalChangeForm projectId={id} changes={p.more_changes} />
          {p.changes.some((c) => c.can_respond) && !p.links.some((l) => l.active && l.can_sign) && <p className="mt-3 text-sm text-warn-600">Podpísať ich zatiaľ nemá kto. Vytvorte odkaz s právom podpisovať.</p>}
        </Card>}
      </div>
      <div className="flex min-w-0 flex-col gap-6">
        <ActionCard title="Nový odkaz"><PortalLinkForm projectId={id} canSign={p.can_sign_links} /></ActionCard>
        <Card title={`Odkazy (${p.links.length})`}>
          {p.links.length === 0 ? <p className="text-sm text-slate-500">Portál zatiaľ nikto nevidí. Vytvorte prvý odkaz.</p> : (
            <ul className="divide-y divide-slate-100">
              {p.links.map((l) => (
                <li key={l.id} className="flex flex-wrap items-start gap-2 py-2">
                  <div className="min-w-0 flex-1 text-sm">
                    <p className="font-medium [overflow-wrap:anywhere]">{l.label}</p>
                    <p className="text-xs text-slate-500">{l.can_sign ? "môže podpisovať zmeny" : "iba prezerá"} · {l.active ? `platí do ${formatDate(l.expires_at)}` : "neplatný"}
                      {" · "}{l.access_count === 0 ? "ešte neotvorený" : `otvorený ${l.access_count}×, naposledy ${formatDateTime(l.last_accessed_at)}`}</p>
                  </div>
                  {l.active ? <ActionButton action={revokePortalLink} fields={{ link_id: l.id }} variant="ghost" pendingText="…" confirm={`Zrušiť odkaz ${l.label}? Prestane okamžite fungovať.`}>Zrušiť</ActionButton>
                    : <Badge>neaktívny</Badge>}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  </>);
}
