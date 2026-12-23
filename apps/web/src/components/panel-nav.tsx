import Link from "next/link";
import { canAny } from "@/lib/permissions";
import type { Membership } from "@/lib/types";
import { cx } from "./ui";

export const seesPanel = (m: Membership) => canAny(m, "attendance.read.assigned", "attendance.read.all", "attendance.devices.assigned", "attendance.devices.all");

export const seesPins = (m: Membership) => canAny(m, "attendance.devices.assigned", "attendance.devices.all");
export const seesPhotos = (m: Membership) => canAny(m, "attendance.photos.assigned", "attendance.photos.all");

const LINKS = [
  ["hours", "/attendance", "Hodiny"], ["today", "/attendance/today", "Dnes na stavbách"], ["shifts", "/attendance/shifts", "Smeny z tabletov"],
  ["review", "/attendance/review", "Na kontrolu"], ["transfers", "/attendance/transfers", "Preloženia"], ["photos", "/attendance/photos", "Fotky"], ["pins", "/attendance/pins", "PIN kódy"], ["tablets", "/attendance/tablets", "Tablety"],
] as const;
/** Podstránky dochádzky; vidí ich vedúci stavby, HR a vedenie. */
export function PanelNav({ m, active, counts = {} }: { m: Membership; active: (typeof LINKS)[number][0]; counts?: Partial<Record<(typeof LINKS)[number][0], number>> }) {
  return (
    <nav aria-label="Dochádzka" className="mb-6 flex gap-1 overflow-x-auto border-b border-slate-200">
      {LINKS.filter(([k]) => (k !== "photos" || seesPhotos(m)) && (k !== "pins" || seesPins(m))).map(([k, href, label]) => (
        <Link key={k} href={href} aria-current={k === active ? "page" : undefined}
          className={cx("-mb-px flex min-h-11 items-center gap-2 whitespace-nowrap border-b-2 px-3 text-sm font-semibold", k === active ? "border-accent-600 text-accent-700" : "border-transparent text-slate-600 hover:text-slate-900")}>
          {label}{!!counts[k] && <span className="rounded-full bg-orange-100 px-2 text-xs text-warn-600">{counts[k]}</span>}</Link>
      ))}
    </nav>
  );
}
/** Čas v pásme firmy, napr. 07:02 */
export const clock = (v: string | null) => (v ? new Date(v).toLocaleTimeString("sk-SK", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Bratislava" }) : "—");
