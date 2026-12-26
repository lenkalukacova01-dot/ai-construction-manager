"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Menu } from "lucide-react";
import { useState, type ReactNode } from "react";
import { cx } from "./ui";

export type NavItem = { href: string; label: string; icon: ReactNode; badge?: number; badgeLabel?: string };

export function NavLinks({ items, variant }: { items: NavItem[]; variant: "side" | "bottom" }) {
  const path = usePathname();
  const active = (href: string) => path === href || path.startsWith(href + "/");
  if (variant === "bottom") return <BottomNav items={items} active={active} />;
  return (
    <ul className="flex flex-col gap-1 px-3">
      {items.map((i) => (
        <li key={i.href}>
          <Link href={i.href} aria-current={active(i.href) ? "page" : undefined}
            className={cx("flex min-h-10 items-center gap-3 rounded-lg px-3 text-sm", active(i.href) ? "bg-white/10 font-semibold text-white" : "hover:bg-white/5")}>
            {i.icon}{i.label}
            {!!i.badge && <span className="ml-auto rounded-full bg-accent-600 px-2 text-xs font-semibold text-on-accent">{i.badge}<span className="sr-only"> {i.badgeLabel ?? "neprečítaných"}</span></span>}
          </Link>
        </li>
      ))}
    </ul>
  );
}

/** Mobil: štyri hlavné položky a „Viac“ so všetkými modulmi, aby sa na telefóne dalo dostať ku každému z nich. */
function BottomNav({ items, active }: { items: NavItem[]; active: (href: string) => boolean }) {
  const [open, setOpen] = useState(false);
  const main = items.length <= 5 ? items : items.slice(0, 4);
  const rest = items.slice(main.length);
  const cls = (on: boolean) => cx("flex min-h-14 min-w-16 flex-col items-center justify-center gap-0.5 text-[11px]", on ? "text-accent-700 font-semibold" : "text-slate-600");
  return (
    <>
      {open && (
        <ul id="more-menu" className="grid max-h-[60dvh] grid-cols-2 gap-1 overflow-y-auto border-b border-slate-200 p-3">
          {rest.map((i) => (
            <li key={i.href}>
              <Link href={i.href} onClick={() => setOpen(false)} aria-current={active(i.href) ? "page" : undefined}
                className={cx("flex min-h-12 items-center gap-3 rounded-lg px-3 text-sm", active(i.href) ? "bg-accent-50 font-semibold text-accent-700" : "text-slate-700 hover:bg-slate-50")}>{i.icon}{i.label}
                {!!i.badge && <span className="ml-auto rounded-full bg-accent-600 px-2 text-xs font-semibold text-on-accent">{i.badge}<span className="sr-only"> {i.badgeLabel ?? "neprečítaných"}</span></span>}</Link>
            </li>
          ))}
        </ul>
      )}
      <ul className="flex justify-around">
        {main.map((i) => (
          <li key={i.href}>
            <Link href={i.href} onClick={() => setOpen(false)} aria-current={active(i.href) ? "page" : undefined} className={cls(active(i.href))}>
              <span className="relative">{i.icon}{!!i.badge && <span className="absolute -right-2 -top-1 h-2.5 w-2.5 rounded-full bg-crit-solid" aria-hidden />}</span>
              {i.label}{!!i.badge && <span className="sr-only"> ({i.badge} {i.badgeLabel ?? "neprečítaných"})</span>}
            </Link>
          </li>
        ))}
        {rest.length > 0 && <li><button type="button" aria-expanded={open} aria-controls="more-menu" onClick={() => setOpen(!open)} className={cls(open || rest.some((i) => active(i.href)))}><Menu size={18} />Viac</button></li>}
      </ul>
    </>
  );
}
