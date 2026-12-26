import { PageActions } from "../action-card";
import { EmptyIcon } from "../empty-icon";
import Link from "next/link";
import type { ComponentProps, ReactNode } from "react";

export function cx(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(" ");
}

const btn = {
  primary: "bg-accent-600 text-on-accent hover:bg-accent-500 disabled:bg-slate-200 disabled:text-slate-500",
  secondary: "bg-surface text-slate-800 border border-slate-300 hover:bg-slate-50 disabled:text-slate-400",
  danger: "bg-crit-solid text-white hover:bg-crit-solid/90 disabled:bg-slate-200 disabled:text-slate-500",
  ghost: "text-slate-700 hover:bg-slate-100",
};

export function Button({ variant = "primary", className, ...p }: ComponentProps<"button"> & { variant?: keyof typeof btn }) {
  return (
    <button
      {...p}
      className={cx("inline-flex min-h-11 items-center justify-center gap-2 rounded-lg px-4 text-sm font-semibold transition active:scale-[0.98] disabled:cursor-not-allowed", btn[variant], className)}
    />
  );
}

export function ButtonLink({ variant = "primary", className, ...p }: ComponentProps<typeof Link> & { variant?: keyof typeof btn }) {
  return <Link {...p} className={cx("inline-flex min-h-11 items-center justify-center gap-2 rounded-lg px-4 text-sm font-semibold transition active:scale-[0.98]", btn[variant], className)} />;
}

/** Filter v podobe štítka. */
export const chip = (on: boolean) => cx("inline-flex min-h-11 items-center rounded-full px-4 text-sm font-medium lg:min-h-9 lg:px-3.5", on ? "bg-accent-600 text-on-accent" : "bg-slate-100 text-slate-700 hover:bg-slate-200");

export function Field({ label, name, error, hint, children }: { label: string; name: string; error?: string; hint?: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={name} className="text-sm font-medium text-slate-700">{label}</label>
      {children}
      {hint && !error && <p className="text-xs text-slate-500">{hint}</p>}
      {error && <p className="text-xs font-medium text-crit-600" role="alert">{error}</p>}
    </div>
  );
}

const inputCls = "min-h-11 w-full min-w-0 rounded-lg border border-slate-300 bg-surface px-3 text-sm shadow-sm focus:border-accent-600 focus:outline-none aria-[invalid=true]:border-crit-600";

export function Input({ className, ...p }: ComponentProps<"input">) {
  return <input id={p.id ?? p.name} {...p} className={cx(inputCls, className)} />;
}
export function Select({ className, ...p }: ComponentProps<"select">) {
  return <select id={p.id ?? p.name} {...p} className={cx(inputCls, className)} />;
}
export function Textarea({ className, ...p }: ComponentProps<"textarea">) {
  return <textarea id={p.id ?? p.name} {...p} className={cx(inputCls, "min-h-24 py-2", className)} />;
}

export function Card({ title, actions, children, className }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cx("min-w-0 rounded-xl border border-slate-200/70 bg-surface shadow-sm", className)}>
      {(title || actions) && (
        <header className="flex min-h-13 flex-wrap items-center justify-between gap-x-3 gap-y-2 border-b border-slate-100 px-5 py-3">
          <h2 className="text-base font-semibold text-slate-900">{title}</h2>
          {actions}
        </header>
      )}
      <div className="p-5">{children}</div>
    </section>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <>
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight sm:text-[1.75rem] text-slate-900">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
    <PageActions />
    </>
  );
}

const tones = {
  neutral: "bg-slate-100 text-slate-700",
  ok: "bg-green-50 text-ok-600 ring-1 ring-green-200",
  warn: "bg-amber-50 text-warn-600 ring-1 ring-amber-200",
  crit: "bg-red-50 text-crit-600 ring-1 ring-red-200",
  info: "bg-blue-50 text-blue-700 ring-1 ring-blue-200",
};
export function Badge({ tone = "neutral", children }: { tone?: keyof typeof tones; children: ReactNode }) {
  return <span className={cx("inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold", tones[tone])}>{children}</span>;
}

export function Alert({ tone = "crit", children }: { tone?: "crit" | "ok" | "warn" | "info"; children: ReactNode }) {
  return <div role={tone === "crit" ? "alert" : "status"} className={cx("rounded-lg px-4 py-3 text-sm", tones[tone])}>{children}</div>;
}

export function EmptyState({ title, text, action }: { title: string; text?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-1.5 py-8 text-center">
      <EmptyIcon />
      <p className="font-semibold text-slate-800">{title}</p>
      {text && <p className="max-w-md text-sm text-slate-500">{text}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}
