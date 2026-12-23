import { formatDate, formatNumber } from "@/lib/i18n";
import { LEAVE_STATUS_LABEL, LEAVE_STATUS_TONE, LEAVE_TYPE_LABEL, type LeaveRequest } from "@/lib/types-hr";
import { cancelLeave } from "@/app/(app)/hr-actions";
import { ActionButton } from "./action-button";
import { AnswerForm, DecideForm } from "./hr-forms";
import { Badge } from "./ui";

const period = (r: LeaveRequest) => r.date_from === r.date_to
  ? `${formatDate(r.date_from)}${r.half_day ? " (poldeň)" : ""}` : `${formatDate(r.date_from)} – ${formatDate(r.date_to)}`;

/** Zoznam žiadostí: termín, rozsah v pracovných dňoch, stav, konflikty kapacít a akcie podľa oprávnení. */
export function LeaveList({ items, showEmployee = true }: { items: LeaveRequest[]; showEmployee?: boolean }) {
  return (
    <ul className="divide-y divide-slate-100">
      {items.map((r) => (
        <li key={r.id} className="flex flex-wrap items-start gap-3 py-3">
          <div className="min-w-56 flex-1">
            <p className="font-medium text-slate-900">
              {showEmployee && <>{r.employee_name} · </>}{LEAVE_TYPE_LABEL[r.leave_type]}
            </p>
            <p className="mt-0.5 text-sm text-slate-600">{period(r)} · {formatNumber(r.days, 1)} prac. {Number(r.days) === 1 ? "deň" : "dní"}</p>
            {r.note && <p className="mt-1 text-sm text-slate-600">„{r.note}“</p>}
            {r.question && (r.status === "pending" || r.answer) && (
              <div className="mt-2 rounded-lg bg-orange-50 px-3 py-2 text-sm text-slate-700">
                <p><b>Treba doplniť:</b> {r.question}</p>
                {r.answer ? <p><b>Odpoveď:</b> {r.answer}</p> : r.own ? <AnswerForm leaveId={r.id} /> : <p className="text-xs text-slate-500">Čaká sa na odpoveď pracovníka.</p>}
              </div>
            )}
            {r.status === "rejected" && r.rejection_reason && <p className="mt-1 text-sm text-crit-600">Dôvod zamietnutia: {r.rejection_reason}</p>}
            {r.decided_by_name && r.status !== "pending" && <p className="mt-0.5 text-xs text-slate-500">Rozhodol(a): {r.decided_by_name}, {formatDate(r.decided_at)}</p>}
            {(r.status === "pending" || r.status === "approved") && (r.team_overlap > 0 || Number(r.recorded_hours) > 0 || (r.balance_after !== null && Number(r.balance_after) < 0)) && (
              <ul className="mt-1 flex flex-col gap-0.5 text-xs text-warn-600">
                {r.team_overlap > 0 && <li>⚠ V rovnakom čase chýba aj: {r.overlap_names.join(", ")}</li>}
                {Number(r.recorded_hours) > 0 && <li>⚠ V tomto období je zapísaných {formatNumber(r.recorded_hours, 2)} h dochádzky</li>}
                {r.balance_after !== null && Number(r.balance_after) < 0 && <li>⚠ Po schválení bude zostatok dovolenky záporný ({formatNumber(r.balance_after, 1)} dní)</li>}
              </ul>
            )}
            {r.status === "pending" && r.balance_after !== null && Number(r.balance_after) >= 0 && (
              <p className="mt-0.5 text-xs text-slate-500">Zostatok dovolenky po schválení: {formatNumber(r.balance_after, 1)} dní</p>
            )}
          </div>
          <Badge tone={LEAVE_STATUS_TONE[r.status]}>{LEAVE_STATUS_LABEL[r.status]}</Badge>
          <div className="flex flex-wrap items-center gap-2">
            {r.can_decide && <DecideForm leaveId={r.id} />}
            {r.can_cancel && (
              <ActionButton action={cancelLeave} variant="ghost" pendingText="…" fields={{ leave_id: r.id, version: r.version }}
                confirm={r.status === "approved" ? "Zrušiť už schválenú neprítomnosť?" : undefined}>Zrušiť</ActionButton>
            )}
          </div>
        </li>
      ))}
    </ul>
  );
}
