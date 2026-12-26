import { formatDate, formatDateTime, formatMoney, formatNumber } from "@/lib/i18n";
import { COST_KIND, FAULT_STATUS, MAINT, SEVERITY, type Fault, type FleetCost, type Fuel, type Maintenance, type Option } from "@/lib/types-fleet";
import { ActionButton } from "@/components/action-button";
import { Table, Td } from "@/components/data-table";
import { Badge } from "@/components/ui";
import { cancelMaintenance } from "./actions";
import { AllocateForm, CompleteForm, FaultStatusForm, MaintenanceForm, ReasonForm } from "./forms";
import { FleetFileUpload } from "./file-upload";

export function FuelTable({ rows, manage, vehicle = true, upload }: { rows: Fuel[]; manage: boolean; vehicle?: boolean; upload?: boolean }) {
  if (rows.length === 0) return <p className="text-sm text-slate-500">Zatiaľ bez tankovaní.</p>;
  return (
    <Table head={["Dátum", ...(vehicle ? ["Vozidlo"] : []), "!Stanica / doklad", "Vodič", "+>Litre", ">Cena/l", "!>Spolu", ">Stav km", ">Spotreba", ""]} min={900}>
      {rows.map((f) => (
        <tr key={f.id} className={f.status === "active" ? undefined : "text-slate-400 line-through"}>
          <Td className="whitespace-nowrap">{formatDateTime(f.fueled_at)}</Td>{vehicle && <Td>{f.vehicle_code}</Td>}<Td>{[f.station, f.document_number, f.project_number].filter(Boolean).join(" · ") || "—"}</Td><Td>{f.driver_name ?? "—"}</Td>
          <Td r>{formatNumber(f.liters, 2)}{f.sensor_liters && <span className="block text-xs text-slate-500">senzor {formatNumber(f.sensor_liters, 0)}</span>}</Td><Td r>{formatNumber(f.price_per_liter, 3)}</Td><Td r className="font-medium">{formatMoney(f.total_net, f.currency)}</Td><Td r>{formatNumber(f.odometer_km, 0)}</Td>
          <Td r>{f.liters_100km ? `${formatNumber(f.liters_100km, 1)} l/100 km` : f.liters_hour ? `${formatNumber(f.liters_hour, 1)} l/mth` : "—"}</Td>
          <Td className="no-underline">{f.receipt_file_id ? <a className="text-accent-700" target="_blank" href={`/fleet/files/${f.receipt_file_id}`}>Bloček</a> : upload && f.status === "active" && <FleetFileUpload vehicleId={f.vehicle_id} kind="receipt" refId={f.id} label="+ Bloček" />}
            {manage && f.status === "active" && f.cost_id && <ReasonForm kind="cost" fields={{ cost_id: f.cost_id }} label="Zrušiť" submit="Zrušiť" />}</Td>
        </tr>
      ))}
    </Table>
  );
}

export function CostTable({ rows, manage, projects, vehicle = true }: { rows: FleetCost[]; manage: boolean; projects: Option[]; vehicle?: boolean }) {
  if (rows.length === 0) return <p className="text-sm text-slate-500">Žiadne náklady.</p>;
  return (
    <Table head={["Dátum", ...(vehicle ? ["Vozidlo"] : []), "!Druh a popis", "Stavby", "!>Suma", ""]} min={820}>
      {rows.map((c) => (
        <tr key={c.id} className={c.status === "active" ? undefined : "text-slate-400 line-through"}>
          <Td className="whitespace-nowrap">{formatDate(c.cost_date)}</Td>{vehicle && <Td>{c.vehicle_code}</Td>}
          <Td><strong>{COST_KIND[c.kind]}</strong> · {c.description}<span className="block text-xs text-slate-500">{[c.supplier_name, c.document_number, c.on_invoice && "na prijatej faktúre"].filter(Boolean).join(" · ")}</span></Td>
          <Td>{c.allocations.length ? c.allocations.map((x) => <span key={x.project_id} className="block">{x.project_number} · {formatMoney(x.amount, c.currency)}</span>) : <span className="text-slate-500">réžia firmy</span>}
            {manage && c.status === "active" && <details className="mt-1 no-underline"><summary className="cursor-pointer text-xs font-semibold text-accent-700">Rozdeliť na stavby</summary><div className="mt-2 min-w-72"><AllocateForm key={c.version} cost={c} projects={projects} /></div></details>}</Td>
          <Td r className="font-medium">{formatMoney(c.amount, c.currency)}</Td><Td>{manage && c.status === "active" && <ReasonForm kind="cost" fields={{ cost_id: c.id }} label="Zrušiť" submit="Zrušiť" />}</Td>
        </tr>
      ))}
    </Table>
  );
}

const DUE: Record<string, { l: string; t: "crit" | "warn" | "ok" | "neutral" }> = { overdue: { l: "zmeškané", t: "crit" }, soon: { l: "blíži sa", t: "warn" }, ok: { l: "naplánované", t: "ok" }, done: { l: "vykonané", t: "neutral" }, cancelled: { l: "zrušené", t: "neutral" } };
export function MaintenanceTable({ rows, manage, projects, vehicle = true }: { rows: Maintenance[]; manage: boolean; projects: Option[]; vehicle?: boolean }) {
  if (rows.length === 0) return <p className="text-sm text-slate-500">Žiadne záznamy.</p>;
  return (
    <Table head={["!Stav", ...(vehicle ? ["Vozidlo"] : []), "Úkon", "!Termín / vykonané", ">Cena", ""]} min={820} title={vehicle ? 2 : 1}>
      {rows.map((m) => (
        <tr key={m.id}>
          <Td><Badge tone={DUE[m.due_state]?.t}>{DUE[m.due_state]?.l}</Badge></Td>{vehicle && <Td>{m.vehicle_code} · {m.vehicle_name}</Td>}
          <Td><strong>{m.title}</strong><span className="block text-xs text-slate-500">{[MAINT[m.kind], m.supplier_name, m.document_number, m.note].filter(Boolean).join(" · ")}</span></Td>
          <Td>{(m.status === "done" ? [formatDate(m.done_date), m.done_km && `${formatNumber(m.done_km, 0)} km`, m.done_hours && `${formatNumber(m.done_hours, 0)} mth`]
            : [m.due_date && formatDate(m.due_date), m.due_km && `${formatNumber(m.due_km, 0)} km`, m.due_hours && `${formatNumber(m.due_hours, 0)} mth`]).filter(Boolean).join(" alebo ")}
            {(m.interval_months || m.interval_km || m.interval_hours) && <span className="block text-xs text-slate-500">opakuje sa po {[m.interval_months && `${m.interval_months} mes.`, m.interval_km && `${formatNumber(m.interval_km)} km`, m.interval_hours && `${m.interval_hours} mth`].filter(Boolean).join(" / ")}</span>}</Td>
          <Td r>{m.cost_net ? formatMoney(m.cost_net, m.currency) : "—"}</Td>
          <Td>{manage && m.status === "planned" && <details><summary className="cursor-pointer text-xs font-semibold text-accent-700">Dokončiť alebo zrušiť</summary><div className="mt-2 min-w-80 rounded-lg bg-slate-50 p-3"><CompleteForm m={m} projects={projects} />
            <ActionButton className="mt-2" action={cancelMaintenance} variant="ghost" fields={{ maintenance_id: m.id, version: m.version }} confirm="Zrušiť tento termín?">Zrušiť termín</ActionButton></div></details>}</Td>
        </tr>
      ))}
    </Table>
  );
}

export function FaultList({ rows, manage }: { rows: Fault[]; manage: boolean }) {
  if (rows.length === 0) return <p className="text-sm text-slate-500">Žiadne nahlásené poruchy.</p>;
  return (
    <ul className="divide-y divide-slate-100 text-sm">
      {rows.map((f) => (
        <li key={f.id} className="flex flex-col gap-1 py-3">
          <div className="flex flex-wrap items-center gap-2"><Badge tone={f.severity === "critical" ? "crit" : f.severity === "medium" ? "warn" : "neutral"}>{SEVERITY[f.severity]}</Badge><strong className="flex-1">{f.vehicle_code} · {f.title}</strong><Badge tone={f.status === "resolved" ? "ok" : "info"}>{FAULT_STATUS[f.status]}</Badge></div>
          {f.description && <p>{f.description}</p>}
          <p className="text-xs text-slate-500">{formatDateTime(f.created_at)} · nahlásené: {f.reported_by ?? "používateľ"}{f.resolution ? ` · riešenie: ${f.resolution}` : ""}</p>
          <div className="flex flex-wrap items-center gap-3">{f.file_ids.map((id, i) => <a key={id} target="_blank" className="text-accent-700" href={`/fleet/files/${id}`}>Fotka {i + 1}</a>)}{f.status !== "resolved" && <FleetFileUpload vehicleId={f.vehicle_id} kind="fault" refId={f.id} label="+ Fotka" />}</div>
          {manage && f.status !== "resolved" && <details><summary className="cursor-pointer text-xs font-semibold text-accent-700">Riešiť poruchu</summary><div className="mt-2 grid gap-3 rounded-lg bg-slate-50 p-3 lg:grid-cols-2"><FaultStatusForm f={f} /><MaintenanceForm vehicleId={f.vehicle_id} faultId={f.id} title={f.title} /></div></details>}
        </li>
      ))}
    </ul>
  );
}
