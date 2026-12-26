"use client";
import { cardLabels } from "@/components/data-table";
import { useActionState, useState } from "react";
import { entriesAction } from "@/app/(app)/attendance-actions";
import { formatDate, formatNumber } from "@/lib/i18n";
import { sumMoney } from "@/lib/money";
import { ENTRY_STATUS_LABEL, ENTRY_STATUS_TONE, WORK_TYPE_LABEL, type TimeEntry } from "@/lib/types-workforce";
import { Badge, Button, Input } from "./ui";
import { FormMessage } from "./form-message";

/** Tabuľka hodín s hromadnými akciami. Tlačidlá sa ponúkajú podľa toho, čo API dovolí (can_edit / can_decide). */
export function TimeEntryTable({ entries, showProject = false, showEmployee = true }: { entries: TimeEntry[]; showProject?: boolean; showEmployee?: boolean }) {
  const [state, action, pending] = useActionState(entriesAction, undefined);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [rejecting, setRejecting] = useState(false);
  const chosen = entries.filter((e) => sel.has(e.id));
  const canSubmit = chosen.some((e) => e.can_edit && e.status === "draft");
  const canDecide = chosen.length > 0 && chosen.every((e) => e.can_decide);
  const canDelete = chosen.length > 0 && chosen.every((e) => e.can_edit);
  const selectable = entries.filter((e) => e.can_edit || e.can_decide);
  const toggle = (id: string) => setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const total = sumMoney(entries.filter((e) => e.status !== "rejected").map((e) => e.hours));

  return (
    <form action={(fd) => { action(fd); setSel(new Set()); setRejecting(false); }} className="flex flex-col gap-3">
      <FormMessage state={state} />
      <div className="overflow-x-auto">
        <table className="cards t2 w-full min-w-[680px] text-sm" style={cardLabels("", "Dátum", ...(showEmployee ? ["Pracovník"] : []), ...(showProject ? ["Stavba"] : []), "Druh", "Položka", "Poznámka", "Hodiny", "Stav")}>
          <thead><tr className="text-left text-xs uppercase text-slate-500">
            <th className="w-8 py-2 pr-2">
              <input type="checkbox" aria-label="Označiť všetko" className="h-4 w-4"
                checked={selectable.length > 0 && selectable.every((e) => sel.has(e.id))}
                onChange={(ev) => setSel(ev.target.checked ? new Set(selectable.map((e) => e.id)) : new Set())} />
            </th>
            <th className="py-2 pr-3">Dátum</th>
            {showEmployee && <th className="py-2 pr-3">Pracovník</th>}
            {showProject && <th className="py-2 pr-3">Stavba</th>}
            <th className="py-2 pr-3">Druh</th><th className="py-2 pr-3">Položka</th><th className="py-2 pr-3">Poznámka</th>
            <th className="py-2 pr-3 text-right">Hodiny</th><th className="py-2">Stav</th>
          </tr></thead>
          <tbody className="divide-y divide-slate-100">
            {entries.map((e) => (
              <tr key={e.id} className={e.status === "rejected" ? "text-slate-500" : undefined}>
                <td className="py-2 pr-2">
                  {(e.can_edit || e.can_decide) && <input type="checkbox" name="ids" value={e.id} className="h-4 w-4"
                    aria-label={`Označiť ${formatDate(e.work_date)} ${e.employee_name ?? ""}`} checked={sel.has(e.id)} onChange={() => toggle(e.id)} />}
                </td>
                <td className="py-2 pr-3 whitespace-nowrap">{formatDate(e.work_date)}</td>
                {showEmployee && <td className="py-2 pr-3">{e.employee_name ?? "—"}</td>}
                {showProject && <td className="py-2 pr-3">{e.project_number} <span className="text-slate-500">{e.project_name}</span></td>}
                <td className="py-2 pr-3">{WORK_TYPE_LABEL[e.work_type]}</td>
                <td className="py-2 pr-3 font-mono text-xs">{e.budget_code ?? "—"}</td>
                <td className="py-2 pr-3 text-slate-600">{e.note ?? ""}{e.rejection_reason && <span className="block text-xs text-crit-600">Dôvod zamietnutia: {e.rejection_reason}</span>}</td>
                <td className="py-2 pr-3 text-right font-medium tabular-nums">{formatNumber(e.hours, 2)}</td>
                <td className="py-2"><Badge tone={ENTRY_STATUS_TONE[e.status]}>{ENTRY_STATUS_LABEL[e.status]}</Badge></td>
              </tr>
            ))}
          </tbody>
          <tfoot><tr className="border-t border-slate-200 font-semibold">
            <td colSpan={2 + (showEmployee ? 1 : 0) + (showProject ? 1 : 0) + 3} className="py-2 pr-3 text-right text-slate-600">Spolu (bez zamietnutých)</td>
            <td className="py-2 pr-3 text-right tabular-nums">{formatNumber(total, 2)} h</td><td />
          </tr></tfoot>
        </table>
      </div>
      {selectable.length > 0 && (
        <div className="flex flex-wrap items-end gap-2 border-t border-slate-100 pt-3">
          <span className="mr-2 text-sm text-slate-600">Označené: {chosen.length}</span>
          <Button name="op" value="submit" variant="secondary" disabled={!canSubmit || pending}>Odoslať na schválenie</Button>
          <Button name="op" value="approve" disabled={!canDecide || pending}>Schváliť</Button>
          {!rejecting ? (
            <Button type="button" variant="secondary" disabled={!canDecide || pending} onClick={() => setRejecting(true)}>Zamietnuť…</Button>
          ) : (
            <span className="flex flex-wrap items-end gap-2">
              <Input name="reason" required minLength={3} maxLength={500} placeholder="Dôvod zamietnutia" aria-label="Dôvod zamietnutia" className="w-64" />
              <Button name="op" value="reject" variant="danger" disabled={!canDecide || pending}>Potvrdiť zamietnutie</Button>
            </span>
          )}
          <Button name="op" value="delete" variant="ghost" disabled={!canDelete || pending}
            onClick={(ev) => { if (!window.confirm("Zmazať označené záznamy?")) ev.preventDefault(); }}>Zmazať</Button>
        </div>
      )}
    </form>
  );
}
