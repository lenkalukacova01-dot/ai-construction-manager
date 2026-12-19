"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cx } from "@/components/ui";

export function ProjectTabs({ projectId, tabs }: { projectId: string; tabs: { slug: string; label: string }[] }) {
  const path = usePathname();
  const base = `/projects/${projectId}`;
  return (
    <nav aria-label="Časti projektu" className="-mt-2 mb-6 flex gap-1 overflow-x-auto border-b border-slate-200">
      {tabs.map((t) => {
        const href = t.slug ? `${base}/${t.slug}` : base;
        const active = t.slug ? path.startsWith(href) : path === base;
        return (
          <Link key={t.slug} href={href} aria-current={active ? "page" : undefined}
            className={cx("whitespace-nowrap border-b-2 px-4 py-2.5 text-sm font-medium",
              active ? "border-accent-600 text-accent-700" : "border-transparent text-slate-600 hover:text-slate-900")}>
            {t.label}
          </Link>
        );
      })}
    </nav>
  );
}
