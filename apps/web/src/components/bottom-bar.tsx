"use client";
import { ClipboardList, LayoutDashboard, ListChecks, Menu, MessageCircle, X } from "lucide-react";
import { AnimatePresence, motion, useMotionValue, useReducedMotion, useSpring, useTransform } from "motion/react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import { GROUP_LABEL, isActive, type ModuleItem, type NavGroup, type NavItem } from "@/lib/nav";
import { ModuleIcon } from "./module-icon";
import { cx } from "./ui";

const ICON = { "/dashboard": LayoutDashboard, "/projects": ClipboardList, "/chat": MessageCircle, "/approvals": ListChecks } as Record<string, typeof Menu>;
const H = 68;       // výška lišty
const R = 27;       // polomer bubliny
const TAP = "acm-vibrate";

// ---------- vibrovanie pri ťuknutí (dá sa vypnúť v paneli Viac)
const listeners = new Set<() => void>();
const vibrates = () => { try { return localStorage.getItem(TAP) !== "0"; } catch { return true; } };
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };
function tap() { if (vibrates()) navigator.vibrate?.(10); }

/** Obrys lišty s výrezom, ktorého stred je v bode x. */
function outline(x: number, w: number) {
  const r = 24, d = R + 7, s = 13;                    // zaoblenie rohov, polovica výrezu, nábeh výrezu
  const a = Math.max(r, x - d - s), b = Math.min(w - r, x + d + s);
  return `M${r} 0H${a}C${a + s} 0 ${x - d + 1} 4 ${x - d + 3} 12C${x - d + 9} 29 ${x - 13} 35 ${x} 35S${x + d - 9} 29 ${x + d - 3} 12C${x + d - 1} 4 ${b - s} 0 ${b} 0`
    + `H${w - r}Q${w} 0 ${w} ${r}V${H - r}Q${w} ${H} ${w - r} ${H}H${r}Q0 ${H} 0 ${H - r}V${r}Q0 0 ${r} 0Z`;
}

export function BottomBar({ main, modules }: { main: NavItem[]; modules: ModuleItem[] }) {
  const path = usePathname();
  const still = useReducedMotion() ?? false;
  const [open, setOpen] = useState(false);
  const [target, setTarget] = useState<{ index: number; from: string } | null>(null);   // ťuknutá položka, kým sa stránka načíta
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const count = main.length + 1;
  const current = main.findIndex((i) => isActive(path, i.href));
  const settled = current === -1 ? count - 1 : current;
  const active = open ? count - 1 : target && target.from === path ? target.index : settled;

  const goal = useMotionValue(0);
  const spring = useSpring(goal, still ? { duration: 0 } : { visualDuration: 0.3, bounce: 0.28 });
  const d = useTransform(spring, (x) => (width ? outline(x, width) : ""));
  const left = useTransform(spring, (x) => x - R);
  const placed = useRef(false);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => { placed.current = false; setWidth(el.clientWidth); });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  useLayoutEffect(() => {
    if (!width) return;
    const x = 8 + ((width - 16) / count) * (active + 0.5);
    if (placed.current && !still) goal.set(x);
    else { goal.jump(x); spring.jump(x); placed.current = true; }   // prvé vykreslenie bez presunu
  }, [active, width, count, goal, spring, still]);

  const item = (index: number, label: string, Icon: typeof Menu, badge?: number, badgeLabel?: string) => {
    const on = active === index;
    return (
      <>
        <motion.span className={cx("relative grid h-7 place-items-center", on ? "text-navy-900" : "text-white/85")} initial={false}
          animate={{ y: on ? -21 : 0, scale: on ? 1.08 : 1 }} transition={still ? { duration: 0 } : { type: "spring", visualDuration: 0.3, bounce: 0.42 }}>
          <Icon size={22} strokeWidth={on ? 2.3 : 1.9} aria-hidden />
          {!!badge && <span aria-hidden className="absolute -right-2.5 -top-1.5 min-w-4.5 rounded-full bg-crit-solid px-1 text-center text-[10px] font-bold leading-4.5 text-white ring-2 ring-navy-900">{badge > 99 ? "99+" : badge}</span>}
        </motion.span>
        <span className={cx("whitespace-nowrap text-[11px] leading-none tracking-tight", on ? "font-semibold text-white" : "text-white/75")}>{label}</span>
        {!!badge && <span className="sr-only"> ({badge} {badgeLabel})</span>}
      </>
    );
  };
  const cell = "flex h-full min-h-12 w-full min-w-12 flex-col items-center justify-end gap-1 rounded-2xl pb-2.5 focus-visible:outline-white";
  return (
    <>
      <div aria-hidden className="pointer-events-none fixed inset-x-0 bottom-0 z-10 h-24 bg-gradient-to-t from-slate-50 to-transparent lg:hidden print:hidden" />
      <nav aria-label="Hlavné menu" className="fixed inset-x-3 bottom-[max(0.75rem,env(safe-area-inset-bottom))] z-20 mx-auto max-w-lg lg:hidden print:hidden">
        <div ref={box} className="relative" style={{ height: H }}>
          <svg aria-hidden className="absolute inset-0 h-full w-full overflow-visible fill-navy-900 drop-shadow-[0_8px_18px_rgb(0_0_0/0.28)] dark-bar"><motion.path d={d} stroke="#fff" strokeOpacity={0.13} /></svg>
          {width > 0 && <motion.span aria-hidden className="absolute rounded-full bg-accent-600 shadow-[0_6px_14px_rgb(249_87_4/0.4)]" style={{ left, top: -R + 3, width: R * 2, height: R * 2 }} />}
          <ul className="absolute inset-0 grid px-2" style={{ gridTemplateColumns: `repeat(${count}, minmax(0, 1fr))` }}>
            {main.map((i, k) => (
              <li key={i.href}>
                <Link href={i.href} aria-current={current === k ? "page" : undefined} className={cell} onClick={() => { tap(); setTarget({ index: k, from: path }); }}>
                  {item(k, i.label, ICON[i.href] ?? Menu, i.badge, i.badgeLabel)}
                </Link>
              </li>
            ))}
            <li><button type="button" aria-haspopup="dialog" aria-expanded={open} className={cell} onClick={() => { tap(); setOpen(true); }}>{item(count - 1, "Viac", Menu)}</button></li>
          </ul>
        </div>
      </nav>
      <MoreSheet open={open} close={() => setOpen(false)} modules={modules} path={path} still={still} />
    </>
  );
}

function MoreSheet({ open, close, modules, path, still }: { open: boolean; close: () => void; modules: ModuleItem[]; path: string; still: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  const vibrate = useSyncExternalStore(subscribe, vibrates, () => true);
  useEffect(() => {
    if (open) { ref.current?.showModal(); document.documentElement.style.overflow = "hidden"; }
    return () => { document.documentElement.style.overflow = ""; };
  }, [open]);
  const spring = still ? { duration: 0 } : { type: "spring" as const, visualDuration: 0.32, bounce: 0.12 };
  return (
    <dialog ref={ref} aria-label="Všetky moduly" onCancel={(e) => { e.preventDefault(); close(); }} className="m-0 h-dvh max-h-none w-full max-w-none overflow-hidden bg-transparent backdrop:bg-transparent lg:hidden">
      <AnimatePresence onExitComplete={() => ref.current?.close()}>
        {open && (
          <div className="flex h-full flex-col justify-end">
            <motion.div aria-hidden onClick={close} className="absolute inset-0 bg-navy-950/45" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: still ? 0 : 0.2 }} />
            <motion.div className="glass relative flex max-h-[86dvh] flex-col overflow-hidden rounded-t-[1.75rem] border-t border-white/40 pt-3 text-slate-900 shadow-2xl"
              initial={{ y: "100%" }} animate={{ y: 0 }} exit={{ y: "100%" }} transition={spring}>
              <motion.div className="shrink-0 cursor-grab touch-none px-4 pb-2" onPanEnd={(_, i) => { if (i.offset.y > 60 || i.velocity.y > 400) close(); }}>
                <div aria-hidden className="mx-auto h-1.5 w-10 rounded-full bg-slate-300" />
                <div className="mt-2 flex items-center justify-between">
                  <h2 className="text-xl font-semibold tracking-tight">Všetky moduly</h2>
                  <button type="button" aria-label="Zavrieť" onClick={close} className="grid h-12 w-12 place-items-center rounded-full text-slate-600 hover:bg-slate-100"><X size={22} aria-hidden /></button>
                </div>
              </motion.div>
              <div className="min-h-0 overflow-y-auto overscroll-contain px-4 pb-[max(1.25rem,env(safe-area-inset-bottom))]">
              {(Object.keys(GROUP_LABEL) as NavGroup[]).map((g) => {
                const items = modules.filter((m) => m.group === g);
                return items.length > 0 && (
                  <section key={g} aria-labelledby={`sheet-${g}`} className="mb-4">
                    <h3 id={`sheet-${g}`} className="mb-1.5 px-1 text-sm font-medium text-slate-600">{g === "more" ? "Ostatné" : GROUP_LABEL[g]}</h3>
                    <ul className="grid grid-cols-3 gap-2 min-[480px]:grid-cols-4">
                      {items.map((i) => (
                        <li key={i.href}>
                          <Link href={i.href} onClick={() => { tap(); close(); }} aria-current={isActive(path, i.href) ? "page" : undefined}
                            className={cx("flex h-full min-h-28 flex-col items-center gap-1 rounded-xl bg-surface p-2 text-center text-[13px] font-medium leading-tight shadow-sm active:scale-[0.97]", isActive(path, i.href) && "ring-2 ring-accent-600")}>
                            <ModuleIcon name={i.icon} size={64} />{i.label}
                          </Link>
                        </li>
                      ))}
                    </ul>
                  </section>
                );
              })}
              <label className="flex min-h-12 cursor-pointer items-center justify-between gap-3 rounded-xl bg-surface px-4 text-sm font-medium shadow-sm">
                Jemné zavibrovanie pri ťuknutí
                <input type="checkbox" checked={vibrate} className="h-5 w-5 accent-accent-600" onChange={(e) => {
                  try { localStorage.setItem(TAP, e.target.checked ? "1" : "0"); } catch { /* úložisko je vypnuté */ }
                  listeners.forEach((l) => l());
                  tap();
                }} />
              </label>
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>
    </dialog>
  );
}
