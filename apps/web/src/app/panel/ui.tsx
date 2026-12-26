import type { ComponentProps, ReactNode } from "react";
import { ArrowLeft } from "lucide-react";
import { cx } from "@/components/ui";

const tones = {
  green: "bg-green-700 text-white active:bg-green-800", red: "bg-red-600 text-white active:bg-red-700", orange: "bg-orange-600 text-white active:bg-orange-700",
  navy: "bg-navy-900 text-white active:bg-navy-800", blue: "bg-accent-600 text-on-accent active:bg-accent-500", white: "bg-surface text-slate-900 ring-1 ring-slate-200 active:bg-slate-100",
};
export type Tone = keyof typeof tones;

export function BigButton({ tone = "navy", className, ...p }: ComponentProps<"button"> & { tone?: Tone }) {
  return <button type="button" {...p} className={cx("inline-flex min-h-16 items-center justify-center gap-3 rounded-2xl px-8 text-xl font-bold shadow-sm transition disabled:opacity-40", tones[tone], className)} />;
}
export function Tile({ tone, icon, label, note, className, ...p }: ComponentProps<"button"> & { tone: Tone; icon: ReactNode; label: string; note?: string }) {
  return (
    <button type="button" {...p} className={cx("flex min-h-32 flex-col items-center justify-center gap-2 rounded-3xl p-4 text-center shadow-sm transition disabled:opacity-40", tones[tone], className)}>
      {icon}<span className="text-2xl font-bold leading-tight">{label}</span>{note && <span className="text-base opacity-90">{note}</span>}
    </button>
  );
}
export function Screen({ title, onBack, children, actions }: { title: string; onBack: () => void; children: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mx-auto flex w-full max-w-5xl flex-1 flex-col gap-5 p-5 landscape:p-6">
      <div className="flex items-center gap-4">
        <button type="button" onClick={onBack} aria-label="Späť" className="grid h-14 w-14 shrink-0 place-items-center rounded-2xl bg-surface shadow-sm ring-1 ring-slate-200 active:bg-slate-100"><ArrowLeft size={28} /></button>
        <h1 className="flex-1 text-2xl font-bold text-slate-900">{title}</h1>{actions}
      </div>
      {children}
    </div>
  );
}
export function Note({ tone = "info", children }: { tone?: "info" | "bad" | "ok" | "warn"; children: ReactNode }) {
  const c = { info: "bg-blue-50 text-blue-700 ring-blue-200", bad: "bg-red-50 text-crit-600 ring-red-200", ok: "bg-green-50 text-ok-600 ring-green-200", warn: "bg-amber-50 text-warn-600 ring-amber-200" }[tone];
  return <p role={tone === "bad" ? "alert" : "status"} className={cx("rounded-2xl px-5 py-4 text-lg ring-1", c)}>{children}</p>;
}
export const panelInput = "min-h-14 w-full rounded-2xl border border-slate-300 bg-surface px-4 text-lg focus:border-accent-600 focus:outline-none";
export const dmy = (v: string) => { const [y, m, d] = v.slice(0, 10).split("-").map(Number); return `${d}. ${m}. ${y}`; };
export const hhmm = (v: string | null, tz: string) => (v ? new Date(v).toLocaleTimeString("sk-SK", { hour: "2-digit", minute: "2-digit", timeZone: tz }) : "—");
