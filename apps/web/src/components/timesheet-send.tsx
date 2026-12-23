"use client";
import { useState } from "react";
import { SendPanel } from "./send-panel";
import { Field, Select } from "./ui";

/** Výkaz hodín pracovníkovi: výber mesiaca a spoločné tlačidlo Poslať. Predvolený je minulý mesiac. */
export function TimesheetSend({ employeeId }: { employeeId: string }) {
  const now = new Date();
  const months = Array.from({ length: 12 }, (_, i) => {
    const d = new Date(now.getFullYear(), now.getMonth() - i, 1);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
  });
  const [period, setPeriod] = useState(months[1]);
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-slate-600">Pracovník dostane hodiny podľa dní a stavieb. Sadzby v ňom nie sú.</p>
      <Field label="Mesiac" name="timesheet-month">
        <Select id="timesheet-month" value={period} onChange={(e) => setPeriod(e.target.value)}>
          {months.map((m) => <option key={m} value={m}>{m.slice(5)}/{m.slice(0, 4)}</option>)}
        </Select>
      </Field>
      <SendPanel key={period} kind="timesheet" subjectId={employeeId} period={period} openLabel="Poslať výkaz" />
    </div>
  );
}
