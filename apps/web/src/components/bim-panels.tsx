"use client";
import { cardLabels } from "@/components/data-table";
import Link from "next/link";
import { useState } from "react";
import {
  carryBimLinks, deleteBimModel, linkBimElements, processBimModel, searchBimTargets, unlinkBimElement,
} from "@/app/(app)/bim-actions";
import { formatNumber } from "@/lib/i18n";
import { BASIS_LABEL, classLabel, type BimElement, type BimTarget } from "@/lib/types-bim";
import { Alert, Badge, Button, Input, Select, cx } from "./ui";

/** Spracovanie nahratej IFC verzie dokumentu na BIM model (prvky, podlažia, množstvá). */
export function ProcessBimButton({ projectId, versionId }: { projectId: string; versionId: string }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function go() {
    setBusy(true);
    setErr(null);
    const r = await processBimModel(projectId, versionId);   // pri úspechu server presmeruje na model
    setBusy(false);
    if (r && !r.ok) setErr(r.message);
  }
  return (
    <span className="flex flex-col gap-1">
      <Button variant="secondary" onClick={go} disabled={busy} aria-busy={busy}>{busy ? "Spracúvam model…" : "Spracovať BIM model"}</Button>
      {err && <span className="text-xs text-crit-600" role="alert">{err}</span>}
    </span>
  );
}

export function DeleteBimModel({ projectId, modelId }: { projectId: string; modelId: string }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function go() {
    if (!window.confirm("Odstrániť spracovaný model aj jeho prepojenia? IFC súbor v dokumentácii zostane.")) return;
    setBusy(true);
    const r = await deleteBimModel(projectId, modelId);   // pri úspechu server presmeruje na zoznam
    setBusy(false);
    if (r && !r.ok) setErr(r.message);
  }
  return (
    <span className="flex flex-col gap-1">
      <Button variant="ghost" onClick={go} disabled={busy}>Odstrániť model</Button>
      {err && <span className="text-xs text-crit-600" role="alert">{err}</span>}
    </span>
  );
}

export function CarryLinks({ projectId, modelId, fromModelId }: { projectId: string; modelId: string; fromModelId: string }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  async function go() {
    setBusy(true);
    const r = await carryBimLinks(projectId, modelId, fromModelId);
    setBusy(false);
    if (!r.ok) return setMsg({ ok: false, text: r.message });
    const d = r.data;
    setMsg({ ok: true, text: `Prenesené prepojenia: ${d.copied}. Už existovali: ${d.already}. Prvok v novej verzii chýba: ${d.missing_elements}.` });
  }
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm text-slate-600">Prepojenia z predchádzajúcej verzie modelu sa prenesú na prvky s rovnakým GlobalId. Prvky, ktoré v novej verzii nie sú, sa vynechajú.</p>
      <div><Button variant="secondary" onClick={go} disabled={busy}>{busy ? "Prenášam…" : "Preniesť prepojenia z predchádzajúcej verzie"}</Button></div>
      {msg && <Alert tone={msg.ok ? "ok" : "crit"}>{msg.text}</Alert>}
    </div>
  );
}

function qty(e: BimElement) {
  const parts = [
    e.length_m != null && `${formatNumber(e.length_m, 2)} m`,
    e.area_m2 != null && `${formatNumber(e.area_m2, 2)} m²`,
    e.volume_m3 != null && `${formatNumber(e.volume_m3, 3)} m³`,
  ].filter(Boolean);
  return parts.length ? parts.join(" · ") : "—";
}

/** Tabuľka prvkov s výberom a prepojením na položku rozpočtu alebo činnosť harmonogramu. */
export function BimElementTable({ projectId, modelId, items, canManage, canBudget, canSchedule }: {
  projectId: string; modelId: string; items: BimElement[]; canManage: boolean; canBudget: boolean; canSchedule: boolean;
}) {
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [kind, setKind] = useState<"budget" | "activity">(canBudget ? "budget" : "activity");
  const [q, setQ] = useState("");
  const [targets, setTargets] = useState<BimTarget[] | null>(null);
  const [target, setTarget] = useState<BimTarget | null>(null);
  const [basis, setBasis] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const canLink = canManage && (canBudget || canSchedule);
  const allOn = items.length > 0 && items.every((e) => sel.has(e.id));

  function toggle(id: string) {
    setSel((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  }

  async function search() {
    setBusy(true);
    const r = await searchBimTargets(modelId, kind, q);
    setBusy(false);
    if (!r.ok) return setMsg({ ok: false, text: r.message });
    setTargets(r.data);
    setTarget(null);
  }

  async function link() {
    if (!target || sel.size === 0) return;
    setBusy(true);
    setMsg(null);
    const r = await linkBimElements(projectId, modelId, {
      element_ids: [...sel],
      ...(kind === "budget" ? { budget_item_id: target.id, ...(basis ? { basis } : {}) } : { activity_id: target.id }),
    });
    setBusy(false);
    if (!r.ok) return setMsg({ ok: false, text: r.message });
    setMsg({ ok: true, text: `Prepojené prvky: ${r.data.created}${r.data.already ? `, už prepojené: ${r.data.already}` : ""}${r.data.basis ? ` · základ: ${BASIS_LABEL[r.data.basis]}` : ""}.` });
    setSel(new Set());
  }

  async function unlink(linkId: string) {
    setBusy(true);
    const r = await unlinkBimElement(projectId, modelId, linkId);
    setBusy(false);
    if (!r.ok) setMsg({ ok: false, text: r.message });
  }

  return (
    <div className="flex flex-col gap-4">
      {canLink && (
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
          <p className="text-sm font-medium">Prepojiť vybrané prvky ({sel.size})</p>
          <div className="mt-2 flex flex-wrap items-end gap-2">
            <Select name="kind" aria-label="Prepojiť s" value={kind} className="w-auto"
              onChange={(e) => { setKind(e.target.value as "budget" | "activity"); setTargets(null); setTarget(null); }}>
              {canBudget && <option value="budget">položkou rozpočtu (5D)</option>}
              {canSchedule && <option value="activity">činnosťou harmonogramu (4D)</option>}
            </Select>
            <Input name="q" aria-label="Hľadať kód alebo názov" placeholder="Kód alebo názov" value={q} className="w-56"
              onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); search(); } }} />
            <Button variant="secondary" onClick={search} disabled={busy}>Hľadať</Button>
          </div>
          {targets && (
            targets.length === 0 ? <p className="mt-2 text-sm text-slate-500">Nič sa nenašlo.</p> : (
              <ul className="mt-2 max-h-48 divide-y divide-slate-200 overflow-y-auto rounded-lg border border-slate-200 bg-surface text-sm">
                {targets.map((t) => (
                  <li key={t.id}>
                    <button type="button" onClick={() => { setTarget(t); setBasis(""); }}
                      className={cx("flex w-full justify-between gap-3 px-3 py-2 text-left hover:bg-slate-50", target?.id === t.id && "bg-accent-50")}>
                      <span><span className="font-mono text-xs text-slate-500">{t.code ?? "—"}</span> {t.name}</span>
                      <span className="whitespace-nowrap text-xs text-slate-500">
                        {t.unit ? `${formatNumber(t.quantity, 3)} ${t.unit}` : t.group}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )
          )}
          {target && (
            <div className="mt-3 flex flex-wrap items-end gap-2">
              <p className="text-sm">Vybrané: <strong>{target.code ? `${target.code} – ` : ""}{target.name}</strong></p>
              {kind === "budget" && (
                <Select name="basis" aria-label="Základ množstva" value={basis} onChange={(e) => setBasis(e.target.value)} className="w-auto">
                  <option value="">{target.basis ? `podľa jednotky: ${BASIS_LABEL[target.basis]}` : "zvoľte základ množstva"}</option>
                  {Object.entries(BASIS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </Select>
              )}
              <Button onClick={link} disabled={busy || sel.size === 0 || (kind === "budget" && !target.basis && !basis)}>
                Prepojiť {sel.size} {sel.size === 1 ? "prvok" : sel.size >= 2 && sel.size <= 4 ? "prvky" : "prvkov"}
              </Button>
            </div>
          )}
          <p className="mt-2 text-xs text-slate-500">Prepojenie nemení rozpočet ani harmonogram. Slúži na porovnanie množstiev a na 4D pohľad.</p>
        </div>
      )}
      {msg && <Alert tone={msg.ok ? "ok" : "crit"}>{msg.text}</Alert>}

      <div className="overflow-x-auto">
        <table className="cards t2 w-full text-sm" style={cardLabels(...(canLink ? [""] : []), "Prvok", "Podlažie", "Materiál", "Množstvá z modelu", "Prepojenia")}>
          <thead className="text-left text-xs uppercase tracking-wide text-slate-500">
            <tr>
              {canLink && (
                <th className="w-8 py-2">
                  <input type="checkbox" aria-label="Vybrať všetky na strane" checked={allOn}
                    onChange={() => setSel(allOn ? new Set() : new Set(items.map((e) => e.id)))} />
                </th>
              )}
              <th className="py-2 pr-3">Prvok</th>
              <th className="py-2 pr-3">Podlažie</th>
              <th className="py-2 pr-3">Materiál</th>
              <th className="py-2 pr-3">Množstvá z modelu</th>
              <th className="py-2">Prepojenia</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {items.map((e) => (
              <tr key={e.id} className={cx(sel.has(e.id) && "bg-accent-50")}>
                {canLink && (
                  <td className="py-2 align-top">
                    <input type="checkbox" aria-label={`Vybrať ${e.name ?? e.global_id}`} checked={sel.has(e.id)} onChange={() => toggle(e.id)} />
                  </td>
                )}
                <td className="py-2 pr-3 align-top">
                  <p className="font-medium">{e.name ?? "(bez názvu)"}</p>
                  <p className="text-xs text-slate-500">{classLabel(e.ifc_class)}{e.type_name ? ` · ${e.type_name}` : ""}</p>
                  <Link className="font-mono text-[11px] text-accent-700 hover:underline" href={`/projects/${projectId}/bim/${modelId}/3d?select=${encodeURIComponent(e.global_id)}`}>
                    {e.global_id} · 3D
                  </Link>
                </td>
                <td className="py-2 pr-3 align-top">{e.storey ?? "—"}</td>
                <td className="py-2 pr-3 align-top">{e.material ?? "—"}</td>
                <td className="whitespace-nowrap py-2 pr-3 align-top">{qty(e)}</td>
                <td className="py-2 align-top">
                  <ul className="flex flex-col gap-1">
                    {e.links.map((l) => (
                      <li key={l.id} className="flex items-center gap-1">
                        <Badge tone={l.kind === "budget" ? "info" : "warn"}>{l.kind === "budget" ? "5D" : "4D"}</Badge>
                        <span className="text-xs">{l.code ? `${l.code} ` : ""}{l.name}{l.basis ? ` (${BASIS_LABEL[l.basis]})` : ""}</span>
                        {canManage && (
                          <button type="button" onClick={() => unlink(l.id)} disabled={busy} aria-label="Zrušiť prepojenie"
                            className="ml-1 rounded px-1 text-xs text-slate-400 hover:bg-slate-100 hover:text-crit-600">✕</button>
                        )}
                      </li>
                    ))}
                    {e.links.length === 0 && <li className="text-xs text-slate-400">bez prepojenia</li>}
                  </ul>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
