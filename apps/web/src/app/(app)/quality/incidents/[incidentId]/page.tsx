import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { INCIDENT_KIND_LABEL, SEVERITY_LABEL, SEVERITY_TONE, type IncidentDetail } from "@/lib/types-quality";
import { Badge, Card, PageHeader } from "@/components/ui";
import { AttachmentList } from "@/components/quality-lists";
import { CloseIncidentForm, EditIncidentForm, QualityUpload } from "@/components/quality-forms";

export const metadata: Metadata = { title: "Záznam BOZP" };

export default async function IncidentPage({ params }: { params: Promise<{ incidentId: string }> }) {
  const { incidentId } = await params;
  if (!/^[0-9a-f-]{36}$/.test(incidentId)) notFound();
  let x: IncidentDetail;
  try {
    x = await api<IncidentDetail>(`/safety-incidents/${incidentId}`);
  } catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 403)) notFound();
    throw e;
  }
  const row = (label: string, value: React.ReactNode) => value ? <div><dt className="text-slate-500">{label}</dt><dd className="whitespace-pre-line">{value}</dd></div> : null;
  return (
    <>
      <PageHeader title={`${INCIDENT_KIND_LABEL[x.kind]} – ${formatDateTime(x.occurred_at)}`} subtitle={`BOZP · stavba ${x.project_number ?? ""}${x.location ? " · " + x.location : ""}`}
        actions={<div className="flex gap-2"><Badge tone={SEVERITY_TONE[x.severity]}>{SEVERITY_LABEL[x.severity]}</Badge><Badge tone={x.status === "open" ? "warn" : "ok"}>{x.status === "open" ? "Otvorený" : "Uzavretý"}</Badge></div>} />
      <p className="mb-4 text-sm"><Link className="text-accent-700 hover:underline" href={`/projects/${x.project_id}/safety`}>← BOZP stavby</Link></p>
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex flex-col gap-6 xl:col-span-2">
          <Card title="Hlásenie">
            <dl className="grid gap-3 text-sm sm:grid-cols-2">
              {row("Popis", x.description)}
              {row("Okamžité opatrenie", x.immediate_action)}
              {row("Nahlásil", `${x.reported_by_name ?? "—"} · ${formatDateTime(x.created_at)}`)}
              {row("Prijaté opatrenie", x.closing_measure)}
              {row("Uzavrel", x.closed_at && `${x.closed_by_name} · ${formatDateTime(x.closed_at)}`)}
            </dl>
          </Card>
          {x.kind === "injury" && (
            <Card title="Údaje o zranení">
              {x.injury_visible ? (
                <dl className="grid gap-3 text-sm sm:grid-cols-2">
                  {row("Zranený", x.injured_name ?? "neuvedený")}
                  {row("Zranenie", x.injury_description ?? "neuvedené")}
                </dl>
              ) : <p className="text-sm text-slate-500">Osobné údaje o zranení vidí iba nahlasovateľ, projektový manažér, personalista a vlastník.</p>}
              <p className="mt-3 text-xs text-slate-500">Registrácia a hlásenie pracovného úrazu podľa zákona o BOZP zostáva na zodpovednej osobe; aplikácia ho nenahrádza.</p>
            </Card>
          )}
          <Card title={`Fotodokumentácia (${x.attachments.length})`} actions={x.can_attach ? <QualityUpload target="incident" targetId={x.id} /> : undefined}>
            <AttachmentList files={x.attachments} />
          </Card>
        </div>
        <div className="flex flex-col gap-6">
          {x.can_close && <Card title="Uzavrieť s opatrením"><CloseIncidentForm inc={x} /></Card>}
          {x.can_edit && <Card title="Upraviť záznam"><EditIncidentForm inc={x} /></Card>}
          {x.status === "open" && !x.can_close && <Card title="Stav"><p className="text-sm text-slate-600">Hlásenie dostalo stavbyvedenie e-mailom. Uzavrie ho s prijatým opatrením.</p></Card>}
        </div>
      </div>
    </>
  );
}
