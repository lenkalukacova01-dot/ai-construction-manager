"use client";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { PageActions } from "@/components/action-card";
import { ProjectIcon } from "@/components/project-icon";
import { cx } from "@/components/ui";
import { PROJECT_GROUPS, PROJECT_PAGES, type ProjectGroup, type ProjectPage } from "@/lib/project-nav";

/** Päť skupín s ikonami a pod nimi časti vybranej skupiny. Ťuknutie na skupinu ukáže jej časti bez opustenia stránky. */
export function ProjectTabs({ projectId, pages }: { projectId: string; pages: ProjectPage[] }) {
  const path = usePathname();
  const still = useReducedMotion() ?? false;
  const base = `/projects/${projectId}`;
  const page = pages.find((p) => path === `${base}/${p}` || path.startsWith(`${base}/${p}/`)) ?? null;
  const current: ProjectGroup | null = page ? PROJECT_PAGES[page][0] : path === base ? "overview" : null;
  const [picked, setPicked] = useState<{ group: ProjectGroup; path: string } | null>(null);
  const peek = picked?.path === path ? picked.group : null;   // po prechode na inú stránku platí jej skupina
  const shown = peek ?? current;
  const items = pages.filter((p) => PROJECT_PAGES[p][0] === shown);
  const row = useRef<HTMLUListElement>(null);
  useEffect(() => {
    const box = row.current, on = box?.querySelector<HTMLElement>("[aria-current]");
    if (box && on) box.scrollLeft = on.offsetLeft - (box.clientWidth - on.offsetWidth) / 2;
  }, [path]);
  const groups = PROJECT_GROUPS.filter((g) => g.key === "overview" || pages.some((p) => PROJECT_PAGES[p][0] === g.key));
  const cell = (on: boolean) => cx("flex min-h-15 w-full flex-col items-center justify-center gap-1 rounded-lg px-0.5 text-[11.5px] font-medium leading-none transition-colors sm:min-h-12 sm:flex-row sm:gap-2 sm:px-4 sm:text-sm",
    on ? "bg-slate-900 text-slate-50" : "text-slate-600 hover:bg-slate-100 hover:text-slate-900");
  return (
    <>
      <nav aria-label="Časti projektu" className="mb-5 print:hidden">
        <ul className="grid auto-cols-fr grid-flow-col gap-1 rounded-xl border border-slate-200/70 bg-surface p-1 shadow-sm lg:inline-grid lg:auto-cols-max">
          {groups.map((g) => {
            const own = pages.filter((p) => PROJECT_PAGES[p][0] === g.key);
            const inner = <><ProjectIcon name={`g:${g.key}`} size={20} /><span>{g.label}</span></>;
            return (
              <li key={g.key}>
                {own.length < 2
                  ? <Link href={own[0] ? `${base}/${own[0]}` : base} aria-current={current === g.key ? "page" : undefined} className={cell(shown === g.key)}>{inner}</Link>
                  : <button type="button" aria-expanded={shown === g.key} aria-controls="project-pages" onClick={() => setPicked({ group: g.key, path })} className={cell(shown === g.key)}>{inner}</button>}
              </li>
            );
          })}
        </ul>
        <AnimatePresence initial={false} mode="wait">
          {items.length > 1 && (
            <motion.ul key={shown} ref={row} id="project-pages" className={cx("mt-2 flex gap-1.5 py-1", peek && peek !== current ? "flex-wrap" : "relative -mx-4 overflow-x-auto px-4 [scrollbar-width:none] sm:mx-0 sm:flex-wrap sm:px-0")}
              initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: still ? 0 : 0.16 }}>
              {items.map((p) => (
                <li key={p} className="shrink-0">
                  <Link href={`${base}/${p}`} aria-current={p === page ? "page" : undefined}
                    className={cx("inline-flex min-h-11 items-center gap-2 whitespace-nowrap rounded-full px-3.5 text-sm font-medium transition-colors lg:min-h-10",
                      p === page ? "bg-accent-600 text-on-accent" : "border border-slate-200 bg-surface text-slate-700 hover:border-slate-300 hover:text-slate-900")}>
                    <ProjectIcon name={p} size={17} />{PROJECT_PAGES[p][1]}
                  </Link>
                </li>
              ))}
            </motion.ul>
          )}
        </AnimatePresence>
      </nav>
      <PageActions />
    </>
  );
}
