import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import { formatBytes, formatDate, formatNumber } from "@/lib/i18n";
import { EMPLOYMENT_LABEL, type Employee } from "@/lib/types-workforce";
import { DOC_TYPE_LABEL, EMPLOYMENT_STATUS_LABEL, type Balance, type CardView, type DocumentsView, type LeaveRequest } from "@/lib/types-hr";
import { Badge, Card, PageHeader } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { ActionButton } from "@/components/action-button";
import { BalanceForm, CardForm, DocumentForm } from "@/components/hr-forms";
import { LeaveList } from "@/components/leave-list";
import { archiveDocument, archiveHrFile } from "../../hr-actions";
import { TimesheetSend } from "@/components/timesheet-send";
import { HrFileUpload } from "@/components/hr-file-upload";

export const metadata: Metadata = { title: "Personálna karta" };

/** Sekcia, ku ktorej používateľ nemá oprávnenie (403), sa jednoducho nezobrazí. */
async function optional<T>(p: Promise<T>): Promise<T | null> {
  try {
    return await p;
  } catch (e) {
    if (e instanceof ApiError && e.status === 403) return null;
    throw e;
  }
}

function Item({ label, value }: { label: string; value: React.ReactNode }) {
  return <><dt className="text-slate-500">{label}</dt><dd className="text-slate-900">{value || "—"}</dd></>;
}

export default async function EmployeeDetail({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ archived?: string }> }) {
  const { id } = await params;
  if (!/^[0-9a-f-]{36}$/.test(id)) notFound();
  const showArchived = (await searchParams).archived === "1";
  const { membership: m } = await getActiveMembership();
  const year = new Date().getFullYear();
  let emp: Employee;
  try {
    emp = await api<Employee>(`/employees/${id}`);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
  const [cardView, docs, balance, leaves, colleagues] = await Promise.all([
    optional(api<CardView>(`/employees/${id}/card`)),
    optional(api<DocumentsView>(`/employees/${id}/documents`, { query: { include_archived: showArchived ? "true" : undefined } })),
    optional(api<Balance>(`/employees/${id}/leave-balance`, { query: { year: String(year) } })),
    api<LeaveRequest[]>(`/organizations/${emp.organization_id}/leave-requests`, { query: { employee_id: id } }),
    can(m, "hr.cards.manage") ? api<Employee[]>(`/organizations/${emp.organization_id}/employees`) : Promise.resolve([]),
  ]);
  const card = cardView?.card ?? null;

  return (
    <>
      <PageHeader title={`${emp.last_name} ${emp.first_name}`}
        subtitle={[emp.personal_number && `Osobné č. ${emp.personal_number}`, emp.position, EMPLOYMENT_LABEL[emp.employment_type]].filter(Boolean).join(" · ")}
        actions={<>{!emp.is_active && <Badge>neaktívny</Badge>}{can(m, "employees.read") && <Link href="/employees" className="text-sm text-accent-700 hover:underline">← Zamestnanci</Link>}</>} />
      {!cardView && !docs && !balance && <p className="mb-6 text-sm text-slate-500">Personálne údaje tohto zamestnanca vidí iba HR.</p>}
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex flex-col gap-6 xl:col-span-2">
          {docs && (
            <Card title={`Personálne doklady (${docs.items.length})`}
              actions={<a className="text-sm text-accent-700 hover:underline" href={showArchived ? "?" : "?archived=1"}>{showArchived ? "Skryť archivované" : "Zobraziť aj archivované"}</a>}>
              {docs.items.length === 0 ? <p className="text-sm text-slate-500">Zatiaľ žiadne doklady.</p> : (
                <ul className="divide-y divide-slate-100">
                  {docs.items.map((d) => (
                    <li key={d.id} className={`flex flex-wrap items-start gap-3 py-2.5 ${d.archived ? "opacity-60" : ""}`}>
                      <div className="min-w-0 flex-1">
                        <p className="font-medium text-slate-900">{d.title}</p>
                        <p className="text-xs text-slate-500">{DOC_TYPE_LABEL[d.doc_type]}{d.doc_number ? ` · č. ${d.doc_number}` : ""}{d.issuer ? ` · ${d.issuer}` : ""}{d.issued_on ? ` · vydaný ${formatDate(d.issued_on)}` : ""}</p>
                        {((d.files?.length ?? 0) > 0 || (docs.can_manage && !d.archived)) && (
                          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
                            {(d.files ?? []).map((f) => (
                              <span key={f.id} className="inline-flex items-center gap-1 text-xs">
                                <a href={`/employees/files/${f.id}`} className="text-accent-700 hover:underline" title="Otvoriť sken (zobrazenie sa zaznamená)">
                                  📎 {f.file_name}</a>
                                <span className="text-slate-400">{formatBytes(f.size_bytes)}</span>
                                {docs.can_manage && <ActionButton action={archiveHrFile} variant="ghost" pendingText="…" confirm={`Odstrániť sken ${f.file_name}?`}
                                  className="inline" fields={{ file_id: f.id, version: f.version }}>×</ActionButton>}
                              </span>
                            ))}
                            {docs.can_manage && !d.archived && <HrFileUpload documentId={d.id} />}
                          </div>
                        )}
                      </div>
                      <span className="text-sm tabular-nums text-slate-600">{d.valid_until ? `do ${formatDate(d.valid_until)}` : "bez obmedzenia"}</span>
                      {d.archived ? <Badge>archivovaný</Badge>
                        : d.expiry === "expired" ? <Badge tone="crit">⚠ Neplatný ({-(d.days_left ?? 0)} d po termíne)</Badge>
                        : d.expiry === "expiring" ? <Badge tone="warn">⚠ Končí o {d.days_left} d</Badge>
                        : d.expiry === "valid" ? <Badge tone="ok">Platný</Badge> : null}
                      {docs.can_manage && (
                        <ActionButton action={archiveDocument} variant="ghost" pendingText="…" fields={{ document_id: d.id, version: d.version, archived: String(!d.archived) }}>
                          {d.archived ? "Obnoviť" : "Archivovať"}
                        </ActionButton>
                      )}
                    </li>
                  ))}
                </ul>
              )}
              <p className="mt-2 text-xs text-slate-500">Upozornenie na koniec platnosti sa zobrazí {docs.warning_days} dní vopred.</p>
            </Card>
          )}
          <Card title={`Neprítomnosti (${leaves.length})`}>
            {leaves.length === 0 ? <p className="text-sm text-slate-500">Žiadne žiadosti o neprítomnosť.</p> : <LeaveList items={leaves} showEmployee={false} />}
          </Card>
          {cardView?.can_manage && (
            <Card title={card ? "Upraviť personálnu kartu" : "Založiť personálnu kartu"}>
              <CardForm employeeId={id} card={card} colleagues={colleagues.map((c) => ({ id: c.id, name: `${c.last_name} ${c.first_name}` }))} />
            </Card>
          )}
        </div>
        <div className="flex flex-col gap-6">
          {cardView && (
            <Card title="Personálna karta">
              {!card ? <p className="text-sm text-slate-500">Karta zatiaľ nie je založená.</p> : (
                <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
                  <Item label="Stav" value={EMPLOYMENT_STATUS_LABEL[card.employment_status]} />
                  <Item label="Útvar" value={card.department} />
                  <Item label="Nadriadený" value={card.supervisor_name} />
                  <Item label="Nástup" value={card.hire_date && formatDate(card.hire_date)} />
                  {card.termination_date && <Item label="Skončenie" value={formatDate(card.termination_date)} />}
                  <Item label="Zmluva" value={card.contract_type} />
                  <Item label="Úväzok" value={`${formatNumber(String(Number(card.work_fraction) * 100), 1)} %${card.weekly_hours ? ` · ${formatNumber(card.weekly_hours, 1)} h/týž.` : ""}`} />
                  <Item label="Rozvrh" value={card.work_schedule} />
                  <Item label="Telefón" value={card.phone} />
                  <Item label="E-mail" value={card.email} />
                  <Item label="V núdzi" value={card.emergency_contact} />
                  {card.qualification && <Item label="Kvalifikácia" value={<span className="whitespace-pre-line">{card.qualification}</span>} />}
                </dl>
              )}
            </Card>
          )}
          {can(m, "attendance.read.all") && <Card title="Výkaz hodín"><TimesheetSend employeeId={id} /></Card>}
          {balance && (
            <Card title={`Dovolenka ${year}`}>
              <dl className="mb-3 grid grid-cols-2 gap-y-1 text-sm">
                <dt className="text-slate-600">Nárok + prenesené</dt>
                <dd className="text-right tabular-nums">{balance.entitlement_days === null ? "nenastavený" : `${formatNumber(balance.entitlement_days, 1)} + ${formatNumber(balance.carried_over_days, 1)}`}</dd>
                <dt className="text-slate-600">Čerpané</dt><dd className="text-right tabular-nums">{formatNumber(balance.used_days, 1)}</dd>
                <dt className="text-slate-600">Čaká na schválenie</dt><dd className="text-right tabular-nums">{formatNumber(balance.pending_days, 1)}</dd>
                <dt className="font-semibold">Zostáva</dt><dd className="text-right font-semibold tabular-nums">{balance.remaining_days === null ? "—" : formatNumber(balance.remaining_days, 1)}</dd>
              </dl>
              {balance.can_manage && <BalanceForm employeeId={id} year={year} entitlement={balance.entitlement_days} carried={balance.carried_over_days} />}
            </Card>
          )}
          {docs?.can_manage && <ActionCard title="Nový doklad"><DocumentForm employeeId={id} /></ActionCard>}
        </div>
      </div>
    </>
  );
}
