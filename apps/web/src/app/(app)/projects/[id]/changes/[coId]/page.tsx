import { cardTable, Rows } from "@/components/data-table";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { formatDate, formatDateTime, formatMoney, formatNumber } from "@/lib/i18n";
import { CO_REASON_LABEL, CO_STATUS_LABEL, CO_STATUS_TONE, STEP_STATUS_LABEL, type ChangeDetail } from "@/lib/types-changes";
import { Alert, Badge, Card } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { ActionButton } from "@/components/action-button";
import { ChangeLineForm, ChangeStepWithText, EditChangeForm } from "@/components/change-forms";
import { changeStep, deleteChange, deleteChangeLine } from "../../../../changes-actions";
import { loadProject } from "../../context";
import { ExportLink } from "@/components/export-link";
import { SendHistory, SendPanel } from "@/components/send-panel";
import type { SendOptions } from "@/lib/types-outbound";
import type { ChangeLinks } from "@/lib/types-links";
import { ChangeInvoiceForm, ChangeScheduleForm } from "@/components/link-forms";

export const metadata: Metadata = { title: "Zmenový list" };

const STEP_TONE: Record<string, "neutral" | "warn" | "ok" | "crit"> = { waiting: "neutral", pending: "warn", approved: "ok", rejected: "crit", cancelled: "neutral" };

export default async function ChangePage({ params }: { params: Promise<{ id: string; coId: string }> }) {
  const { id, coId } = await params;
  if (!/^[0-9a-f-]{36}$/.test(coId)) notFound();
  const { may } = await loadProject(id);
  if (!may("change.read")) notFound();
  let c: ChangeDetail;
  try {
    c = await api<ChangeDetail>(`/change-orders/${coId}`);
  } catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 403)) notFound();
    throw e;
  }
  if (c.project_id !== id) notFound();
  const send = c.status === "approved" ? await api<SendOptions>(`/send/change_order/${c.id}`).catch(() => null) : null;
  const links = c.status === "approved" ? await api<ChangeLinks>(`/change-orders/${c.id}/links`).catch(() => null) : null;
  const day = (n: number) => new Date(new Date().getTime() + n * 86400000).toISOString().slice(0, 10);
  const cur = c.currency;
  const edit = c.can_write && c.status === "draft";
  const v = { co_id: c.id, version: c.version };
  const rounds = [...new Set(c.steps.map((s) => s.round))];
  const more = c.lines.filter((l) => Number(l.net_amount) > 0).reduce((a, l) => a + Number(l.net_amount), 0);
  const less = c.lines.filter((l) => Number(l.net_amount) < 0).reduce((a, l) => a + Number(l.net_amount), 0);

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Link className="text-sm text-accent-700 hover:underline" href={`/projects/${id}/changes`}>← Zmenové listy</Link>
        <h2 className="text-lg font-semibold">{c.code} · {c.title}</h2>
        <Badge tone={CO_STATUS_TONE[c.status]}>{CO_STATUS_LABEL[c.status]}</Badge>
        <ExportLink href={`/exports/file/change/${c.id}`}>PDF pre investora</ExportLink>
      </div>
      {c.status === "draft" && c.rejection_reason && <div className="mb-4"><Alert tone="warn">Vrátené na prepracovanie: {c.rejection_reason}</Alert></div>}
      {c.status === "cancelled" && c.cancel_reason && <div className="mb-4"><Alert tone="crit">Stornované: {c.cancel_reason}</Alert></div>}
      {c.status === "approved" && <div className="mb-4"><Alert tone="ok">Schválený zmenový list je uzamknutý. Prípadnú opravu urobte novým zmenovým listom.</Alert></div>}

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex min-w-0 flex-col gap-6 xl:col-span-2">
          <Card title="Položky" actions={<span className="text-sm text-slate-600">Zmena spolu bez DPH <strong>{formatMoney(c.total_net, cur)}</strong></span>}>
            {c.lines.length === 0 ? <p className="text-sm text-slate-500">Bez položiek{c.days_extension ? " – iba zmena termínu" : ""}.</p> : (
              <div className="overflow-x-auto">
                <table {...cardTable("w-full min-w-[600px] text-sm", "Popis", "!Množstvo", "Cena/MJ", "!Spolu", ...(edit ? [""] : []))}>
                  <thead><tr className="text-left text-xs uppercase text-slate-500">
                    <th className="py-2 pr-3">Popis</th><th className="py-2 pr-3 text-right">Množstvo</th><th className="py-2 pr-3 text-right">Cena/MJ</th>
                    <th className="py-2 pr-3 text-right">Spolu</th>{edit && <th />}
                  </tr></thead>
                  <Rows className="divide-y divide-slate-100">
                    {c.lines.map((l) => (
                      <tr key={l.id}>
                        <td className="py-2 pr-3">{l.description}{l.budget_code && <div className="text-xs text-slate-500">rozpočet {l.budget_code}</div>}
                          {l.cost_amount !== null && <div className="text-xs text-slate-500">odhad nákladu {formatMoney(l.cost_amount, cur)}</div>}</td>
                        <td className="py-2 pr-3 text-right tabular-nums whitespace-nowrap">{formatNumber(l.quantity)} {l.unit}</td>
                        <td className="py-2 pr-3 text-right tabular-nums">{formatNumber(l.unit_price)}</td>
                        <td className={`py-2 pr-3 text-right font-medium tabular-nums whitespace-nowrap ${Number(l.net_amount) < 0 ? "text-crit-600" : ""}`}>{formatMoney(l.net_amount, cur)}</td>
                        {edit && <td className="py-1"><ActionButton action={deleteChangeLine} fields={{ line_id: l.id }} variant="ghost" confirm="Odstrániť položku?">Odstrániť</ActionButton></td>}
                      </tr>
                    ))}
                  </Rows>
                  <tfoot className="border-t border-slate-200">
                    <tr><td colSpan={3} className="py-1 pr-3 text-right text-slate-500">Práce naviac</td><td className="py-1 pr-3 text-right tabular-nums">{formatMoney(more, cur)}</td></tr>
                    <tr><td colSpan={3} className="py-1 pr-3 text-right text-slate-500">Menej práce</td><td className="py-1 pr-3 text-right tabular-nums text-crit-600">{formatMoney(less, cur)}</td></tr>
                  </tfoot>
                </table>
              </div>
            )}
          </Card>

          {rounds.length > 0 && (
            <Card title="Schvaľovanie">
              {c.workflow_name && <p className="mb-3 text-sm text-slate-600">Postup: <strong>{c.workflow_name}</strong></p>}
              {rounds.map((r) => (
                <div key={r} className="mb-4 last:mb-0">
                  {rounds.length > 1 && <p className="mb-1 text-xs font-semibold uppercase text-slate-500">Kolo {r}</p>}
                  <ol className="flex flex-col gap-2">
                    {c.steps.filter((s) => s.round === r).map((s) => (
                      <li key={s.id} className="flex flex-wrap items-center gap-2 text-sm">
                        <span className="w-6 text-center font-semibold text-slate-500">{s.position}.</span>
                        <span className="min-w-32 font-medium">{s.label}</span>
                        <Badge tone={STEP_TONE[s.status] ?? "neutral"}>{STEP_STATUS_LABEL[s.status] ?? s.status}</Badge>
                        {s.decided_by_name && <span className="text-slate-500">{s.decided_by_name}{s.decided_at && ` · ${formatDateTime(s.decided_at)}`}</span>}
                        {s.comment && <span className="w-full pl-8 text-slate-600">„{s.comment}“</span>}
                      </li>
                    ))}
                  </ol>
                </div>
              ))}
            </Card>
          )}
        </div>

        <div className="flex min-w-0 flex-col gap-6">
          {send && (
            <Card title="Súhlas objednávateľa">
              <p className="mb-3 text-sm text-slate-600">Objednávateľ dostane odkaz, zmenový list si pozrie a podpíše ho prstom alebo myšou. Podpis sa doplní do PDF.</p>
              <SendPanel kind="change_order" subjectId={c.id} options={send} openLabel="Poslať na podpis" />
              <SendHistory items={send.history} />
            </Card>
          )}
          {links && (links.activity || links.invoice || links.can_schedule || links.can_invoice) && (
            <Card title="Harmonogram a fakturácia">
              <div className="flex flex-col gap-5 text-sm">
                {links.activity
                  ? <p>V harmonograme: <Link className="text-accent-700 hover:underline" href={`/projects/${id}/schedule`}>{links.activity.name}</Link>, {formatDate(links.activity.start_date)} – {formatDate(links.activity.end_date)}</p>
                  : links.can_schedule && <ChangeScheduleForm coId={c.id} start={day(1)} end={day(Math.max(c.days_extension, 1))} />}
                {links.invoice
                  ? <p>Vo faktúre: <Link className="text-accent-700 hover:underline" href={`/invoices/${links.invoice.id}`}>{links.invoice.number ?? "návrh faktúry"}</Link></p>
                  : links.can_invoice && <ChangeInvoiceForm coId={c.id} />}
              </div>
            </Card>
          )}
          <Card title="Údaje">
            <dl className="mb-4 grid gap-2 text-sm">
              <div><dt className="text-slate-500">Dôvod</dt><dd>{CO_REASON_LABEL[c.reason]}</dd></div>
              <div><dt className="text-slate-500">Zmena termínu</dt><dd>{c.days_extension ? `${c.days_extension > 0 ? "+" : ""}${c.days_extension} dní` : "bez zmeny"}</dd></div>
              {c.client_reference && <div><dt className="text-slate-500">Dodatok / požiadavka investora</dt><dd>{c.client_reference}</dd></div>}
              {c.description && <div><dt className="text-slate-500">Popis</dt><dd className="whitespace-pre-line">{c.description}</dd></div>}
              <div><dt className="text-slate-500">Vytvoril</dt><dd>{c.created_by_name} · {formatDateTime(c.created_at)}</dd></div>
              {c.submitted_by_name && c.submitted_at && <div><dt className="text-slate-500">Odoslal</dt><dd>{c.submitted_by_name} · {formatDateTime(c.submitted_at)}</dd></div>}
            </dl>
            <div className="flex flex-wrap gap-2">
              {edit && <ActionButton action={changeStep} fields={{ ...v, step: "submit" }} variant="primary"
                confirm={`Odoslať zmenový list (${formatMoney(c.total_net, cur)} bez DPH) na schválenie? Potom ho už nebude možné upravovať.`}>Odoslať na schválenie</ActionButton>}
              {c.can_decide && <ChangeStepWithText coId={c.id} version={c.version} step="approve" label={`Schváliť krok: ${c.current_step}`} confirm="Schváliť" required={false} variant="primary" />}
              {c.can_decide && <ChangeStepWithText coId={c.id} version={c.version} step="reject" label="Vrátiť" confirm="Vrátiť na prepracovanie" />}
              {c.can_write && (c.status === "draft" || c.status === "submitted") && <ChangeStepWithText coId={c.id} version={c.version} step="cancel" label="Stornovať" confirm="Stornovať zmenový list" />}
              {edit && c.steps.length === 0 && <ActionButton action={deleteChange} fields={{ co_id: c.id, project_id: id }} variant="ghost" confirm="Zmazať návrh?">Zmazať návrh</ActionButton>}
            </div>
            {c.status === "submitted" && !c.can_decide && <p className="mt-3 text-xs text-slate-500">Aktuálny krok „{c.current_step}“ schvaľuje osoba s príslušnou rolou – nie autor a nie ten, kto už v tomto kole schválil iný krok.</p>}
          </Card>
          {edit && <ActionCard title="Pridať položku"><ChangeLineForm coId={c.id} currency={cur} /></ActionCard>}
          {edit && <Card title="Upraviť zmenový list"><EditChangeForm co={c} /></Card>}
        </div>
      </div>
    </>
  );
}
