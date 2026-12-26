import { formatDate, formatNumber } from "@/lib/i18n";
import { ACTIVITY_STATUS_LABEL, type Activity, type Schedule } from "@/lib/types-schedule";
import { cx } from "./ui";

// Bežná činnosť = slot 1 (modrá); kritická cesta = výrazná červená, navyše označená "K" v názve (nie iba farbou).
const NORMAL = "var(--color-chart-1)";
const CRITICAL = "#dc2626";
const DAY = 86_400_000;
const toDay = (iso: string) => Math.floor(Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10)) / DAY);
const isoOf = (d: number) => new Date(d * DAY).toISOString().slice(0, 10);
const MONTHS = ["jan", "feb", "mar", "apr", "máj", "jún", "júl", "aug", "sep", "okt", "nov", "dec"];

type Group = { key: string; name: string | null; items: Activity[] };

/** Ganttov diagram: riadok na činnosť, zoskupené podľa etáp, kritická cesta, plnenie, základný plán a dnešok. */
export function GanttChart({ schedule, today }: { schedule: Schedule; today: string }) {
  const acts = schedule.activities;
  const days = acts.flatMap((a) => [a.start_date, a.end_date, a.baseline_start, a.baseline_end].filter(Boolean) as string[]).map(toDay);
  const from = Math.min(...days) - 1;
  const to = Math.max(...days) + 2;
  const span = Math.max(7, to - from);
  const pos = (iso: string) => ((toDay(iso) - from) / span) * 100;
  const width = (a: string, b: string) => ((toDay(b) - toDay(a) + 1) / span) * 100;
  const todayPos = toDay(today) >= from && toDay(today) <= to ? pos(today) : null;

  // Mriežka: týždne (pondelky), pri dlhých stavbách iba prvé dni mesiacov.
  const ticks: { d: number; label: string }[] = [];
  for (let d = from; d <= to; d++) {
    const iso = isoOf(d);
    const dt = new Date(d * DAY);
    if (span > 120 ? iso.endsWith("-01") : dt.getUTCDay() === 1) {
      ticks.push({ d, label: span > 120 ? `${MONTHS[dt.getUTCMonth()]} ${iso.slice(2, 4)}` : `${dt.getUTCDate()}. ${dt.getUTCMonth() + 1}.` });
    }
  }

  const groups: Group[] = [
    ...schedule.phases.map((p) => ({ key: p.id, name: p.name, items: acts.filter((a) => a.phase_id === p.id) })),
    { key: "none", name: schedule.phases.length ? "Bez etapy" : null, items: acts.filter((a) => !a.phase_id) },
  ].filter((g) => g.items.length);

  return (
    <figure>
      <div className="mb-3 flex flex-wrap gap-4 text-xs text-slate-600">
        <span className="flex items-center gap-1.5"><span className="h-3 w-5 rounded-sm" style={{ background: NORMAL }} />Činnosť</span>
        <span className="flex items-center gap-1.5"><span className="h-3 w-5 rounded-sm" style={{ background: CRITICAL }} />Kritická cesta (K)</span>
        <span className="flex items-center gap-1.5"><span className="h-3 w-5 rounded-sm" style={{ background: `color-mix(in srgb, ${NORMAL} 35%, transparent)` }}><span className="block h-full w-1/2 rounded-l-sm" style={{ background: NORMAL }} /></span>Plnenie</span>
        <span className="flex items-center gap-1.5"><span className="h-[3px] w-5 bg-slate-400" />Základný plán</span>
        <span className="flex items-center gap-1.5"><span className="h-3 w-3 rotate-45 rounded-[2px]" style={{ background: NORMAL }} />Míľnik</span>
        {todayPos !== null && <span className="flex items-center gap-1.5"><span className="h-3 w-0 border-l-2 border-dashed border-warn-600" />Dnes</span>}
      </div>
      <div className="overflow-x-auto">
        <div className="min-w-[760px] pb-24" role="img" aria-label="Ganttov diagram harmonogramu; rovnaké údaje sú v tabuľke nižšie">
          <div className="flex border-b border-slate-200 text-[11px] text-slate-500">
            <div className="w-64 shrink-0 px-2 py-1.5 font-semibold text-slate-600">Činnosť</div>
            <div className="relative h-7 flex-1">
              {ticks.map((t) => <span key={t.d} className="absolute top-1.5 -translate-x-1/2 whitespace-nowrap" style={{ left: `${((t.d - from) / span) * 100}%` }}>{t.label}</span>)}
            </div>
          </div>
          {groups.map((g) => (
            <div key={g.key}>
              {g.name && <div className="border-b border-slate-100 bg-slate-50 px-2 py-1 text-xs font-semibold uppercase tracking-wide text-slate-600">{g.name}</div>}
              {g.items.map((a) => <Row key={a.id} a={a} pos={pos} width={width} ticks={ticks.map((t) => ((t.d - from) / span) * 100)} todayPos={todayPos} />)}
            </div>
          ))}
        </div>
      </div>
    </figure>
  );
}

function Row({ a, pos, width, ticks, todayPos }: {
  a: Activity; pos: (iso: string) => number; width: (a: string, b: string) => number; ticks: number[]; todayPos: number | null;
}) {
  const color = a.critical ? CRITICAL : NORMAL;
  const pct = Math.min(100, Math.max(0, Number(a.progress_pct)));
  return (
    <div className="group flex border-b border-slate-100 hover:bg-slate-50">
      <div className="flex w-64 shrink-0 items-center gap-1.5 px-2 py-1.5 text-sm">
        {a.critical && <span className="rounded bg-red-50 px-1 text-[10px] font-bold text-crit-600 ring-1 ring-red-200" title="Kritická cesta">K</span>}
        <span className={cx("truncate", a.status === "done" || a.status === "approved" ? "text-slate-500" : "text-slate-900")} title={a.name}>
          {a.code && <span className="text-slate-400">{a.code} </span>}{a.name}
        </span>
        {a.conflict && <span className="text-[10px] font-semibold text-warn-600" title="Nadväznosť nie je dodržaná">⚠</span>}
      </div>
      <div className="relative h-9 flex-1">
        {ticks.map((t, i) => <div key={i} aria-hidden className="absolute inset-y-0 border-l border-slate-100" style={{ left: `${t}%` }} />)}
        {todayPos !== null && <div aria-hidden className="absolute inset-y-0 border-l-2 border-dashed border-warn-600/70" style={{ left: `${todayPos}%` }} />}
        {a.baseline_start && a.baseline_end && (
          <div aria-hidden className="absolute bottom-1 h-[3px] rounded-full bg-slate-400"
            style={{ left: `${pos(a.baseline_start)}%`, width: `${width(a.baseline_start, a.baseline_end)}%` }} />
        )}
        {a.is_milestone ? (
          <div className="absolute top-1/2 h-3.5 w-3.5 -translate-x-1/2 -translate-y-1/2 rotate-45 rounded-[2px] ring-2 ring-white"
            style={{ left: `${pos(a.start_date) + width(a.start_date, a.end_date) / 2}%`, background: color }} />
        ) : (
          <div className="absolute top-2 h-4 overflow-hidden rounded-[4px] ring-2 ring-white"
            style={{ left: `${pos(a.start_date)}%`, width: `max(4px, ${width(a.start_date, a.end_date)}%)`, background: `color-mix(in srgb, ${color} 35%, transparent)` }}>
            <div className="h-full" style={{ width: `${pct}%`, background: color }} />
          </div>
        )}
        <div role="tooltip" className="pointer-events-none absolute left-1/2 top-full z-20 hidden w-64 -translate-x-1/2 rounded-md bg-navy-900 px-2.5 py-1.5 text-xs text-white shadow group-hover:block">
          <div className="font-semibold">{a.name}</div>
          <div>{formatDate(a.start_date)} – {formatDate(a.end_date)} · {a.duration_days} d</div>
          <div>{ACTIVITY_STATUS_LABEL[a.status]} · plnenie {formatNumber(a.progress_pct, 2)} %</div>
          <div>Rezerva: {a.total_float ?? "—"} d{a.critical ? " · kritická" : ""}{a.delay_days ? ` · oneskorenie ${a.delay_days} d` : ""}</div>
          {a.responsible_name && <div>Zodpovedá: {a.responsible_name}</div>}
          {a.conflict && a.early_start && <div className="text-orange-300">Najskorší možný začiatok: {formatDate(a.early_start)}</div>}
        </div>
      </div>
    </div>
  );
}
