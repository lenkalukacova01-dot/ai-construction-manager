"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { cx } from "./ui";

export type NavItem = { href: string; label: string; icon: ReactNode };

export function NavLinks({ items, variant }: { items: NavItem[]; variant: "side" | "bottom" }) {
  const path = usePathname();
  const active = (href: string) => path === href || path.startsWith(href + "/");
  if (variant === "bottom") {
    return (
      <ul className="flex justify-around">
        {items.map((i) => (
          <li key={i.href}>
            <Link href={i.href} aria-current={active(i.href) ? "page" : undefined}
              className={cx("flex min-h-14 min-w-16 flex-col items-center justify-center gap-0.5 text-[11px]", active(i.href) ? "text-accent-700 font-semibold" : "text-slate-600")}>
              {i.icon}{i.label}
            </Link>
          </li>
        ))}
      </ul>
    );
  }
  return (
    <ul className="flex flex-col gap-1 px-3">
      {items.map((i) => (
        <li key={i.href}>
          <Link href={i.href} aria-current={active(i.href) ? "page" : undefined}
            className={cx("flex min-h-10 items-center gap-3 rounded-lg px-3 text-sm", active(i.href) ? "bg-white/10 font-semibold text-white" : "hover:bg-white/5")}>
            {i.icon}{i.label}
          </Link>
        </li>
      ))}
    </ul>
  );
}
