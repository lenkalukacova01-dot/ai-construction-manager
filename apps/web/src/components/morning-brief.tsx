"use client";
import { AlarmClock, BanknoteX, ChevronRight, CircleCheck, ClipboardCheck, RefreshCw, Sparkles, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { writeBriefing } from "@/app/(app)/briefing-actions";
import { formatDate, formatMoney } from "@/lib/i18n";
import type { Briefing, BriefSection } from "@/lib/types-briefing";
import { cx } from "./ui";

const LOOK: Record<BriefSection["key"], { icon: LucideIcon; tone: string; empty: string; all: string | null; due: string }> = {
  late: { icon: AlarmClock, tone: "text-crit-600", empty: "Nič nemešká.", all: null, due: "termín" },
  unpaid: { icon: BanknoteX, tone: "text-crit-600", empty: "Nič nie je po splatnosti.", all: "/invoices?f=overdue", due: "splatná" },
  approve: { icon: ClipboardCheck, tone: "text-accent-700", empty: "Nič nečaká na schválenie.", all: "/approvals", due: "do" },
};

/** Ranný súhrn: zoznamy sú z údajov aplikácie, text nad nimi píše AI, ak ju firma má nastavenú. */
export function MorningBrief({ brief }: { brief: Briefing }) {
  const [text, setText] = useState(brief.text);
  const [busy, setBusy] = useState(brief.ai_ready && !brief.text);
  const [error, setError] = useState<string>();
  const [shown, setShown] = useState<BriefSection["key"]>((brief.sections.find((s) => s.count > 0) ?? brief.sections[0]).key);
  const calm = brief.sections.every((s) => s.count === 0);
  const asked = useRef(false);
  async function write(refresh: boolean) {
    setBusy(true);
    setError(undefined);
    const r = await writeBriefing(refresh).catch(() => ({ error: "Text od AI sa nepodarilo načítať.", text: undefined }));
    if (r.text) setText(r.text);
    setError(r.error);
    setBusy(false);
  }
  useEffect(() => {
    if (!brief.ai_ready || brief.text || calm || asked.current) return;
    asked.current = true;
    void write(false);
  });
  return (
    <section aria-labelledby="brief-h" className="mb-6 overflow-hidden rounded-xl border border-slate-200/70 bg-surface shadow-sm">
      <header className="flex items-center justify-between gap-3 px-5 pt-4">
        <h2 id="brief-h" className="text-base font-semibold text-slate-900">Ranný súhrn <span className="font-normal text-slate-500">{formatDate(brief.day)}</span></h2>
        {brief.ai_ready && text && (
          <button type="button" onClick={() => write(true)} disabled={busy} aria-label="Napísať súhrn znova" title="Napísať znova" className="-mr-2 grid h-11 w-11 place-items-center rounded-full text-slate-600 hover:bg-slate-100 disabled:opacity-60">
            <RefreshCw size={17} aria-hidden className={busy ? "animate-spin" : undefined} /></button>
        )}
      </header>
      {brief.ai_ready && !calm && (
        <div aria-live="polite" className="px-5 pt-2 text-[15px] leading-relaxed text-slate-800">
          {text ? (
            <p className="max-w-[75ch] whitespace-pre-line"><Sparkles size={16} aria-hidden className="mr-1.5 inline text-accent-600" />{text.text}
              {" "}<Link href={`/ai/${text.conversation_id}`} className="font-medium text-accent-700 hover:underline">Opýtať sa viac</Link></p>
          ) : busy ? (
            <p className="flex items-center gap-2 text-sm text-slate-600"><Sparkles size={16} aria-hidden className="animate-pulse text-accent-600" />AI píše súhrn…</p>
          ) : null}
          {error && <p className="text-sm text-slate-600">{error}</p>}
        </div>
      )}
      {calm ? (
        <p className="flex items-center gap-2 px-5 pb-5 pt-3 text-sm text-slate-700"><CircleCheck size={18} aria-hidden className="text-ok-600" />Nič nemešká, nie je po splatnosti ani nečaká na schválenie.</p>
      ) : (
        <>
          <div role="group" aria-label="Časť súhrnu" className="grid gap-2 px-5 pt-3 md:hidden" style={{ gridTemplateColumns: `repeat(${brief.sections.length}, minmax(0, 1fr))` }}>
            {brief.sections.map((s) => (
              <button key={s.key} type="button" aria-pressed={shown === s.key} onClick={() => setShown(s.key)}
                className={cx("flex min-h-18 flex-col items-start gap-1.5 rounded-lg border p-2.5 text-left transition-colors", shown === s.key ? "border-slate-900 bg-slate-50" : "border-slate-200")}>
                <span className={cx("text-2xl font-semibold leading-none tabular-nums", s.count > 0 ? LOOK[s.key].tone : "text-slate-500")}>{s.count}</span>
                <span className="text-xs font-medium leading-tight text-slate-700">{s.label}</span>
              </button>
            ))}
          </div>
          <div className="grid gap-x-8 px-5 pb-4 pt-3 md:grid-flow-col md:auto-cols-fr">
            {brief.sections.map((s) => {
              const look = LOOK[s.key], more = s.key !== "approve" && s.count > s.items.length;
              return (
                <div key={s.key} className={cx("min-w-0", shown !== s.key && "max-md:hidden")}>
                  <h3 className="mb-1 hidden items-center gap-2 text-sm font-semibold text-slate-900 md:flex"><look.icon size={17} aria-hidden className={s.count > 0 ? look.tone : "text-slate-500"} />{s.label}
                    <span className={cx("tabular-nums", s.count > 0 ? look.tone : "text-slate-500")}>{s.count}</span></h3>
                  {s.count === 0 ? <p className="py-2 text-sm text-slate-600">{look.empty}</p> : (
                    <ul className="divide-y divide-slate-100">
                      {s.items.map((i, n) => (
                        <li key={i.link + n}>
                          <Link href={i.link} className="flex min-h-13 items-center gap-3 py-2 text-sm hover:text-accent-700">
                            <span className="min-w-0 flex-1"><span className="block truncate font-medium">{i.title}</span>
                              <span className="block truncate text-xs text-slate-600">{[i.due && s.key !== "approve" && `${look.due} ${formatDate(i.due)}`, i.detail].filter(Boolean).join(", ")}</span></span>
                            {i.amount !== null && <span className="shrink-0 font-semibold tabular-nums">{formatMoney(i.amount, i.currency ?? "EUR")}</span>}
                            <ChevronRight size={16} aria-hidden className="shrink-0 text-slate-400" />
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )}
                  {more && (look.all ? <Link href={look.all} className="inline-flex min-h-11 items-center text-sm font-medium text-accent-700 hover:underline">Všetky ({s.count})</Link> : <p className="py-2 text-xs text-slate-600">a ďalších {s.count - s.items.length}</p>)}
                </div>
              );
            })}
          </div>
        </>
      )}
      {!brief.ai_ready && brief.can_set_ai && (
        <p className="border-t border-slate-100 px-5 py-3 text-sm text-slate-600">Zoznamy počíta aplikácia. Krátky text k nim napíše AI, keď ju <Link href="/settings/ai" className="font-medium text-accent-700 hover:underline">zapnete v nastaveniach</Link>.</p>
      )}
    </section>
  );
}
