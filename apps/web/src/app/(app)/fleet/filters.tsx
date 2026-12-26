import type { ReactNode } from "react";
import type { Option } from "@/lib/types-fleet";
import { Button, Input, Select } from "@/components/ui";

/** Filtre v adrese (GET formulár): dajú sa zdieľať a fungujú bez JavaScriptu. */
export function Filters({ children }: { children: ReactNode }) {
  return <form method="get" className="mb-5 grid grid-cols-2 items-end gap-3 rounded-xl sm:flex sm:flex-wrap border border-slate-200 bg-surface p-3">{children}<Button variant="secondary" className="col-span-2">Filtrovať</Button></form>;
}
export function FSelect({ name, label, value, options, all }: { name: string; label: string; value?: string; options: Option[] | Record<string, string>; all?: string }) {
  const list = Array.isArray(options) ? options : Object.entries(options).map(([id, l]) => ({ id, label: l }));
  return (
    <label className="flex min-w-0 flex-col sm:min-w-36 sm:max-w-56 gap-1 text-xs font-medium text-slate-600">{label}
      <Select id={`f-${name}`} name={name} defaultValue={value ?? ""}>{all !== undefined && <option value="">{all}</option>}{list.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}</Select>
    </label>
  );
}
export function FInput({ name, label, ...p }: { name: string; label: string } & React.ComponentProps<"input">) {
  return <label className="flex min-w-0 flex-col gap-1 text-xs font-medium text-slate-600">{label}<Input id={`f-${name}`} name={name} {...p} /></label>;
}
export function FPeriod({ from, to }: { from: string; to: string }) {
  return <><FInput name="from" label="Od" type="date" defaultValue={from} /><FInput name="to" label="Do" type="date" defaultValue={to} /></>;
}
