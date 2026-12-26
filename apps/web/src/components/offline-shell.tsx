import { ArrowLeft } from "lucide-react";

/** Rám stránok, ktoré sa otvoria aj bez signálu (skenovanie, zápis do denníka). */
export function OfflineShell({ title, back, backLabel, org, status, children }: { title: string; back: string; backLabel: string; org?: string; status?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="min-h-dvh bg-slate-50 pb-10">
      <header className="sticky top-0 z-10 flex items-center gap-2 bg-navy-900 px-3 py-2 text-white">
        <a href={back} aria-label={backLabel} className="grid h-11 w-11 place-items-center rounded-lg hover:bg-white/10"><ArrowLeft size={22} /></a>
        <div className="min-w-0 flex-1"><h1 className="font-bold leading-tight">{title}</h1>{org && <p className="truncate text-xs text-white/75">{org}</p>}</div>{status}
      </header>
      <main className="mx-auto max-w-xl px-3 pt-3">{children}</main>
    </div>
  );
}
