import { cx } from "./ui";

const Bar = ({ className }: { className: string }) => <div className={cx("rounded-lg bg-slate-200/80", className)} />;

/** Zástupný tvar stránky počas načítavania: nadpis, karta s riadkami. */
export function PageSkeleton({ header = true, tabs = false }: { header?: boolean; tabs?: boolean }) {
  return (
    <div role="status" aria-label="Načítavam" className="motion-safe:animate-pulse">
      {header && <div className="mb-6 flex items-end justify-between gap-4"><div className="flex flex-col gap-2"><Bar className="h-8 w-48" /><Bar className="h-4 w-64" /></div></div>}
      {tabs && <div className="mb-5 flex gap-1.5 overflow-hidden py-1">{["w-24", "w-28", "w-20", "w-32", "w-28"].map((w, i) => <Bar key={i} className={cx("h-10 shrink-0 !rounded-full", w)} />)}</div>}
      <div className="rounded-xl border border-slate-200/70 bg-surface p-5 shadow-sm">
        <Bar className="mb-5 h-5 w-40" />
        <div className="flex flex-col gap-3">
          {["w-full", "w-11/12", "w-full", "w-10/12", "w-full"].map((w, i) => (
            <div key={i} className="flex items-center gap-3 rounded-lg border border-slate-200/70 p-3"><Bar className="h-10 w-10 shrink-0" /><div className="flex flex-1 flex-col gap-2"><Bar className={cx("h-4 max-w-md", w)} /><Bar className="h-3 w-1/2 max-w-60" /></div></div>
          ))}
        </div>
      </div>
    </div>
  );
}
