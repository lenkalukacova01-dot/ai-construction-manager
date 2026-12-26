import { cardLabels } from "@/components/data-table";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { formatDate, formatDateTime, formatNumber } from "@/lib/i18n";
import {
  BASIS_LABEL, STATE_LABEL, classLabel, type BimBudgetReport, type BimElementPage, type BimGroup, type BimScheduleRow, type BimSummary,
} from "@/lib/types-bim";
import { Alert, Badge, ButtonLink, Card, Input, Select, cx } from "@/components/ui";
import { BimElementTable, CarryLinks, DeleteBimModel } from "@/components/bim-panels";
import { loadProject } from "../../context";

export const metadata: Metadata = { title: "BIM model" };
const PAGE = 100;
type SP = { storey?: string; cls?: string; q?: string; linked?: string; page?: string };

function GroupTable({ rows, label, base, param }: { rows: BimGroup[]; label: string; base: string; param: "storey" | "cls" }) {
  return (
    <table className="cards w-full text-sm" style={cardLabels(label, "Prvky", "m²", "m³", "Prepojené")}>
      <thead className="text-left text-xs uppercase tracking-wide text-slate-500">
        <tr><th className="py-1.5 pr-2">{label}</th><th className="py-1.5 pr-2 text-right">Prvky</th><th className="py-1.5 pr-2 text-right">m²</th>
          <th className="py-1.5 pr-2 text-right">m³</th><th className="py-1.5 text-right">Prepojené</th></tr>
      </thead>
      <tbody className="divide-y divide-slate-100">
        {rows.map((g) => (
          <tr key={g.key}>
            <td className="py-1.5 pr-2">
              <Link className="text-accent-700 hover:underline" href={`${base}?${param}=${encodeURIComponent(param === "storey" && g.key === "(nezaradené)" ? "" : g.key)}`}>
                {param === "cls" ? classLabel(g.key) : g.key}
              </Link>
            </td>
            <td className="py-1.5 pr-2 text-right tabular-nums">{formatNumber(g.count, 0)}</td>
            <td className="py-1.5 pr-2 text-right tabular-nums">{formatNumber(g.area_m2, 2)}</td>
            <td className="py-1.5 pr-2 text-right tabular-nums">{formatNumber(g.volume_m3, 3)}</td>
            <td className="py-1.5 text-right tabular-nums">{formatNumber(g.linked, 0)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default async function BimModelPage({ params, searchParams }: { params: Promise<{ id: string; modelId: string }>; searchParams: Promise<SP> }) {
  const { id, modelId } = await params;
  const sp = await searchParams;
  const { may } = await loadProject(id);
  if (!may("document.read") || !/^[0-9a-f-]{36}$/.test(modelId)) notFound();
  let s: BimSummary;
  try {
    s = await api<BimSummary>(`/bim-models/${modelId}`);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
  if (s.model.project_id !== id) notFound();
  const page = Math.max(1, Math.min(500, Number(sp.page) || 1));
  const linked = sp.linked === "yes" ? "true" : sp.linked === "no" ? "false" : undefined;
  const [els, report, schedule] = await Promise.all([
    api<BimElementPage>(`/bim-models/${modelId}/elements`, {
      query: { ...(sp.storey === "" ? { no_storey: "true" } : sp.storey && sp.storey !== "__all" ? { storey: sp.storey } : {}), ifc_class: sp.cls || undefined, q: sp.q?.slice(0, 100) || undefined,
        linked, limit: String(PAGE), offset: String((page - 1) * PAGE) },
    }),
    s.can_budget ? api<BimBudgetReport>(`/bim-models/${modelId}/budget-report`) : Promise.resolve(null),
    s.can_schedule ? api<{ activities: BimScheduleRow[] }>(`/bim-models/${modelId}/schedule`) : Promise.resolve(null),
  ]);
  // Prázdne podlažie = prvky bez podlažia (posiela sa ako no_storey, prázdne hodnoty sa do API neposielajú).
  const base = `/projects/${id}/bim/${modelId}`;
  const pages = Math.max(1, Math.ceil(els.total / PAGE));
  const qs = (p: number) => {
    const u = new URLSearchParams();
    for (const [k, v] of Object.entries(sp)) if (v !== undefined && k !== "page") u.set(k, v);
    u.set("page", String(p));
    return `${base}?${u}`;
  };
  const m = s.model;
  return (
    <div className="flex flex-col gap-6">
      <Card title={`${m.document_title} · verzia ${m.version_no}`}
        actions={<span className="flex gap-2"><ButtonLink href={`${base}/3d`}>Otvoriť 3D</ButtonLink>{s.can_manage && <DeleteBimModel projectId={id} modelId={modelId} />}</span>}>
        <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
          <div><dt className="text-slate-500">Súbor</dt><dd className="font-medium">{m.file_name}</dd></div>
          <div><dt className="text-slate-500">IFC</dt><dd className="font-medium">{m.ifc_schema}{m.ifc_project ? ` · ${m.ifc_project}` : ""}</dd></div>
          <div><dt className="text-slate-500">Prvky</dt><dd className="font-medium">{formatNumber(m.element_count, 0)} · prepojení {formatNumber(m.link_count, 0)}</dd></div>
          <div><dt className="text-slate-500">Spracoval</dt><dd className="font-medium">{m.created_by_name ?? "—"} · {formatDateTime(m.created_at)}</dd></div>
        </dl>
        <div className="mt-4 flex flex-col gap-2">
          {m.truncated && <Alert tone="warn">Model má viac ako 50 000 prvkov. Načítalo sa prvých 50 000.</Alert>}
          {s.without_quantities > 0 && (
            <Alert tone="info">{formatNumber(s.without_quantities, 0)} prvkov nemá v modeli uložené množstvá (Qto). Aplikácia ich nedopočítava. Ak ich potrebujete, požiadajte projektanta o export IFC s množstvami.</Alert>
          )}
        </div>
        {s.previous_model_id && s.can_manage && <div className="mt-4"><CarryLinks projectId={id} modelId={modelId} fromModelId={s.previous_model_id} /></div>}
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Podľa podlaží"><GroupTable rows={s.by_storey} label="Podlažie" base={base} param="storey" /></Card>
        <Card title="Podľa typu prvku"><GroupTable rows={s.by_class} label="Typ" base={base} param="cls" /></Card>
      </div>

      <Card title={`Prvky (${formatNumber(els.total, 0)})`}>
        <form className="mb-4 flex flex-wrap items-end gap-2" action={base}>
          <Select name="storey" aria-label="Podlažie" defaultValue={sp.storey ?? "__all"} className="w-auto">
            <option value="__all">všetky podlažia</option>
            {s.by_storey.map((g) => <option key={g.key} value={g.key === "(nezaradené)" ? "" : g.key}>{g.key}</option>)}
          </Select>
          <Select name="cls" aria-label="Typ prvku" defaultValue={sp.cls ?? ""} className="w-auto">
            <option value="">všetky typy</option>
            {s.by_class.map((g) => <option key={g.key} value={g.key}>{classLabel(g.key)}</option>)}
          </Select>
          <Select name="linked" aria-label="Prepojenie" defaultValue={sp.linked ?? ""} className="w-auto">
            <option value="">s prepojením aj bez</option><option value="no">bez prepojenia</option><option value="yes">prepojené</option>
          </Select>
          <Input name="q" aria-label="Hľadať" placeholder="Názov, typ, materiál, GlobalId" defaultValue={sp.q ?? ""} className="w-64" />
          <button className="min-h-11 rounded-lg border border-slate-300 bg-surface px-4 text-sm font-semibold hover:bg-slate-50">Filtrovať</button>
          {((sp.storey !== undefined && sp.storey !== "__all") || sp.cls || sp.q || sp.linked) && <Link href={base} className="px-2 text-sm text-accent-700 hover:underline">Zrušiť filter</Link>}
        </form>
        <BimElementTable projectId={id} modelId={modelId} items={els.items} canManage={s.can_manage} canBudget={s.can_budget} canSchedule={s.can_schedule} />
        {pages > 1 && (
          <nav className="mt-4 flex items-center gap-3 text-sm" aria-label="Strany">
            {page > 1 && <Link href={qs(page - 1)} className="text-accent-700 hover:underline">← predchádzajúca</Link>}
            <span>strana {page} z {pages}</span>
            {page < pages && <Link href={qs(page + 1)} className="text-accent-700 hover:underline">ďalšia →</Link>}
          </nav>
        )}
      </Card>

      {report && (
        <Card title="5D: množstvá z modelu oproti rozpočtu">
          <p className="mb-3 text-sm text-slate-600">{report.note}</p>
          <p className="mb-3 text-xs text-slate-500">Prepojené s rozpočtom: {formatNumber(report.elements_linked, 0)} z {formatNumber(report.elements_total, 0)} prvkov · tolerancia ±{formatNumber(report.tolerance_pct, 1)} %</p>
          {report.rows.length === 0 ? <p className="text-sm text-slate-500">Zatiaľ nie sú prvky prepojené s položkami rozpočtu.</p> : (
            <div className="overflow-x-auto">
              <table className="cards w-full text-sm" style={cardLabels("Položka", "Rozpočet", "Model", "Rozdiel", "Prvky", "Stav")}>
                <thead className="text-left text-xs uppercase tracking-wide text-slate-500">
                  <tr><th className="py-2 pr-3">Položka</th><th className="py-2 pr-3 text-right">Rozpočet</th><th className="py-2 pr-3 text-right">Model</th>
                    <th className="py-2 pr-3 text-right">Rozdiel</th><th className="py-2 pr-3">Prvky</th><th className="py-2">Stav</th></tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {report.rows.map((r) => (
                    <tr key={r.budget_item_id}>
                      <td className="py-2 pr-3"><span className="font-mono text-xs text-slate-500">{r.code}</span> {r.name}
                        <p className="text-xs text-slate-500">{r.budget_name} · {r.bases.map((b) => BASIS_LABEL[b]).join(", ")}</p></td>
                      <td className="whitespace-nowrap py-2 pr-3 text-right tabular-nums">{formatNumber(r.budget_quantity, 3)} {r.unit}</td>
                      <td className="whitespace-nowrap py-2 pr-3 text-right tabular-nums">{formatNumber(r.model_quantity, 3)} {r.unit}</td>
                      <td className={cx("whitespace-nowrap py-2 pr-3 text-right tabular-nums", r.state === "model_more" && "text-crit-600", r.state === "model_less" && "text-warn-600")}>
                        {r.difference > 0 ? "+" : ""}{formatNumber(r.difference, 3)}{r.difference_pct != null ? ` (${r.difference_pct > 0 ? "+" : ""}${formatNumber(r.difference_pct, 1)} %)` : ""}
                      </td>
                      <td className="py-2 pr-3 text-xs">{r.elements}{r.elements_without_quantity ? `, bez množstva ${r.elements_without_quantity}` : ""}</td>
                      <td className="py-2"><Badge tone={STATE_LABEL[r.state][1]}>{STATE_LABEL[r.state][0]}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      {schedule && (
        <Card title="4D: prvky podľa harmonogramu" actions={<ButtonLink variant="secondary" href={`${base}/3d?mode=4d`}>4D v 3D</ButtonLink>}>
          {schedule.activities.length === 0 ? <p className="text-sm text-slate-500">Zatiaľ nie sú prvky prepojené s činnosťami harmonogramu.</p> : (
            <ul className="divide-y divide-slate-100 text-sm">
              {schedule.activities.map((a) => (
                <li key={a.activity_id} className="flex flex-wrap justify-between gap-2 py-2">
                  <span>{a.code ? <span className="font-mono text-xs text-slate-500">{a.code} </span> : null}{a.name}</span>
                  <span className="text-slate-600">{formatDate(a.start_date)} – {formatDate(a.end_date)} · {formatNumber(a.progress_pct, 0)} % · {a.global_ids.length} prvkov</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}
    </div>
  );
}
