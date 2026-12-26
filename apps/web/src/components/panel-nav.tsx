import { canAny } from "@/lib/permissions";
import type { Membership } from "@/lib/types";
import { SectionTabs } from "./section-tabs";

export const seesPanel = (m: Membership) => canAny(m, "attendance.read.assigned", "attendance.read.all", "attendance.devices.assigned", "attendance.devices.all");

export const seesPins = (m: Membership) => canAny(m, "attendance.devices.assigned", "attendance.devices.all");
export const seesPhotos = (m: Membership) => canAny(m, "attendance.photos.assigned", "attendance.photos.all");

const LINKS = [
  ["hours", "/attendance", "Hodiny"], ["today", "/attendance/today", "Dnes na stavbách"], ["shifts", "/attendance/shifts", "Smeny z tabletov"],
  ["review", "/attendance/review", "Na kontrolu"], ["transfers", "/attendance/transfers", "Preloženia"], ["photos", "/attendance/photos", "Fotky"], ["pins", "/attendance/pins", "PIN kódy"], ["tablets", "/attendance/tablets", "Tablety"],
] as const;
/** Podstránky dochádzky; vidí ich vedúci stavby, HR a vedenie. */
export function PanelNav({ m, active, counts = {} }: { m: Membership; active: (typeof LINKS)[number][0]; counts?: Partial<Record<(typeof LINKS)[number][0], number>> }) {
  const tabs = LINKS.filter(([k]) => (k !== "photos" || seesPhotos(m)) && (k !== "pins" || seesPins(m)));
  return <SectionTabs label="Dochádzka" active={LINKS.find(([k]) => k === active)?.[1]} tabs={tabs.map(([k, href, label]) => ({ href, label, count: counts[k] }))} />;
}
/** Čas v pásme firmy, napr. 07:02 */
export const clock = (v: string | null) => (v ? new Date(v).toLocaleTimeString("sk-SK", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Bratislava" }) : "—");
