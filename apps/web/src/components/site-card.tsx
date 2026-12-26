import { ArrowUpRight } from "lucide-react";
import Link from "next/link";
import { formatDate, t } from "@/lib/i18n";
import type { Project } from "@/lib/types";
import type { DiaryEntry, Photo } from "@/lib/types-diary";
import { SiteScene } from "./site-scene";
import { cx } from "./ui";

export type SiteData = { progress: string | null; overdue: number; finish: string | null; diary: DiaryEntry | null; photo: Photo | null };

/** Karta aktuálnej stavby: údaje sú skutočné, model vedľa nich je ilustrácia (alebo posledná fotka z denníka). */
export function SiteCard({ project, sites, data, links, hrefFor }: {
  project: Project; sites: Project[]; data: SiteData; links: { href: string; label: string }[]; hrefFor: (id: string) => string;
}) {
  const pct = data.progress === null ? null : Math.round(Number(data.progress));
  return (
    <section aria-labelledby="site-h" className="relative isolate flex min-w-0 flex-col overflow-hidden rounded-xl bg-navy-900 text-white shadow-sm ring-1 ring-white/5 sm:flex-row lg:min-h-80">
      <div className="relative order-first aspect-[16/11] sm:order-last sm:aspect-auto sm:w-[46%]">
        <div aria-hidden className="absolute inset-0 -z-10 bg-[radial-gradient(90%_80%_at_50%_55%,#3a424e,#14181f_78%)]" />
        {data.photo?.url ? (
          // eslint-disable-next-line @next/next/no-img-element -- podpísaný odkaz na fotku z denníka
          <img src={data.photo.url} alt={data.photo.caption ?? `Posledná fotka zo stavby ${project.name}`} className="absolute inset-0 h-full w-full object-cover" />
        ) : <SiteScene className="absolute inset-x-3 bottom-6 top-3" />}
        <p className="absolute bottom-2 right-3 rounded-full bg-navy-950/75 px-2 py-0.5 text-[11px] text-white/85">{data.photo?.url ? `Fotka z denníka, ${formatDate(data.photo.created_at)}` : "Ilustračný model"}</p>
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-4 p-5">
        {sites.length > 1 && (
          <nav aria-label="Výber stavby" className="-mx-1 flex gap-1.5 overflow-x-auto px-1 pb-1 [scrollbar-width:none]">
            {sites.map((s) => (
              <Link key={s.id} href={hrefFor(s.id)} scroll={false} aria-current={s.id === project.id ? "true" : undefined}
                className={cx("inline-flex min-h-9 max-w-48 shrink-0 items-center rounded-full px-3 text-xs font-medium", s.id === project.id ? "bg-white text-navy-900" : "bg-white/10 text-white/85 hover:bg-white/20")}>
                <span className="truncate">{s.name}</span></Link>
            ))}
          </nav>
        )}
        <div>
          <p className="text-sm text-white/75">{project.project_number}, {t(`projectStatus.${project.status}`).toLowerCase()}</p>
          <h2 id="site-h" className="mt-0.5 text-xl font-semibold tracking-tight"><Link href={`/projects/${project.id}`} className="group inline-flex items-start gap-1 hover:underline">{project.name}<ArrowUpRight size={18} aria-hidden className="mt-1 shrink-0 text-accent-500" /></Link></h2>
          {project.site_address && <p className="text-sm text-white/75">{project.site_address}</p>}
        </div>
        {pct !== null && (
          <div>
            <div className="flex items-baseline justify-between text-sm"><span className="text-white/75">Plnenie harmonogramu</span><span className="text-lg font-semibold tabular-nums">{pct} %</span></div>
            <div role="progressbar" aria-label="Plnenie harmonogramu" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} className="mt-1.5 h-2 rounded-full bg-white/15"><div className="h-2 rounded-full bg-accent-600" style={{ width: `${Math.min(100, pct)}%` }} /></div>
            <p className="mt-1.5 text-xs text-white/75">
              {data.finish && <>Koniec podľa harmonogramu {formatDate(data.finish)}. </>}
              {data.overdue > 0 && <span className="font-semibold text-[#ff9a5c]">Po termíne: {data.overdue}</span>}
            </p>
          </div>
        )}
        {data.diary && (
          <p className="line-clamp-2 text-sm text-white/85"><span className="text-white/75">Denník {formatDate(data.diary.entry_date)}: </span>{data.diary.work_description}</p>
        )}
        <div className="mt-auto flex flex-wrap gap-2">
          {links.map((l) => <Link key={l.href} href={l.href} className="inline-flex min-h-11 items-center rounded-full bg-white/10 px-4 text-sm font-medium hover:bg-white/20">{l.label}</Link>)}
        </div>
      </div>
    </section>
  );
}
