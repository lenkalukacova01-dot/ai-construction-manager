"use client";
import { usePathname } from "next/navigation";
import { SectionTabs } from "@/components/section-tabs";

export function ProjectTabs({ projectId, tabs }: { projectId: string; tabs: { slug: string; label: string }[] }) {
  const path = usePathname();
  const base = `/projects/${projectId}`;
  const items = tabs.map((t) => ({ href: t.slug ? `${base}/${t.slug}` : base, label: t.label }));
  return <SectionTabs label="Časti projektu" tabs={items} active={items.find((t) => (t.href === base ? path === base : path === t.href || path.startsWith(t.href + "/")))?.href} />;
}
