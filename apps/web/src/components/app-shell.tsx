import Image from "next/image";
import Link from "next/link";
import { Bell, ListChecks, LogOut, MessageCircle, ShieldCheck } from "lucide-react";
import { LOGO_CLASS, type Me, type Membership } from "@/lib/types";
import { canAny } from "@/lib/permissions";
import { mainItems, moduleItems } from "@/lib/nav";
import { RememberBrand } from "./remember-brand";
import { ThemeSwitch } from "./theme";
import { BottomBar } from "./bottom-bar";
import { DiarySync } from "./diary-sync";
import { GlobalSearch } from "./global-search";
import { TopNav } from "./top-nav";
import { cx } from "./ui";
import { switchOrganization, logoutEverywhere } from "@/app/(app)/actions";
import { signOut } from "@/app/(auth)/actions";

function HeaderLink({ href, label, count, what, className, children }: { href: string; label: string; count: number; what: string; className: string; children: React.ReactNode }) {
  return (
    <Link href={href} title={label} aria-label={count ? `${label} (${count} ${what})` : label} className={cx("relative h-11 w-11 items-center justify-center rounded-full text-slate-700 hover:bg-slate-100", className)}>
      {children}
      {count > 0 && <span className="absolute right-0 top-0.5 min-w-5 rounded-full bg-crit-solid px-1 text-center text-[11px] font-bold leading-5 text-white" aria-hidden>{count > 99 ? "99+" : count}</span>}
    </Link>
  );
}

export function AppShell({ me, membership, unread = 0, inbox = 0, waiting = 0, children }: {
  me: Me; membership: Membership; unread?: number; inbox?: number; waiting?: number; children: React.ReactNode;
}) {
  const main = mainItems(unread, waiting);
  const modules = moduleItems(membership);
  const animation = membership.logo_animation ?? "zoom-out";
  const logo = `/org-logo?o=${membership.organization_id}&v=${encodeURIComponent(membership.logo_path ?? "")}`;
  return (
    <div className="flex min-h-dvh flex-col pb-28 lg:pb-0 print:pb-0">
        <header className="glass sticky top-0 z-10 flex flex-wrap items-center gap-3 border-b border-slate-200 px-4 py-2 lg:px-8">
          {!membership.logo_path && <Image src="/icons/icon-96.png" alt="AI CM" width={36} height={36} className="rounded-[22%]" />}
          <RememberBrand name={membership.organization_name} path={membership.logo_path ?? null} src={logo} animation={animation} />
          {membership.logo_path && (
            // eslint-disable-next-line @next/next/no-img-element -- malé logo cez overenú trasu, optimalizácia netreba
            <img src={logo}
              alt={`Logo ${membership.organization_name}`} className={cx("h-9 max-w-32 rounded-md object-contain dark-logo", LOGO_CLASS[animation])} />
          )}
          {me.memberships.length > 1 ? (
            <form action={switchOrganization} className="flex items-center gap-2">
              <label htmlFor="organization_id" className="sr-only">Firma</label>
              <select id="organization_id" name="organization_id" defaultValue={membership.organization_id}
                className="min-h-10 max-w-56 rounded-lg border border-slate-300 bg-surface px-2 text-sm font-semibold">
                {me.memberships.map((m) => <option key={m.organization_id} value={m.organization_id}>{m.organization_name}</option>)}
              </select>
              <button className="min-h-10 rounded-lg px-2 text-sm text-accent-700 hover:bg-slate-100">Prepnúť</button>
            </form>
          ) : (
            <span className={cx("min-w-0 max-w-44 flex-1 truncate text-sm font-semibold text-slate-800", membership.logo_path ? "hidden sm:inline lg:hidden" : "lg:hidden xl:inline")}>{membership.organization_name}</span>
          )}
          <TopNav main={main.slice(0, 2)} modules={modules} />
          <div className="ml-auto flex items-center gap-1">
            <GlobalSearch modules={[...main, ...modules]} />
            <HeaderLink href="/chat" label="Chat" count={unread} what="neprečítaných" className="hidden lg:flex"><MessageCircle size={20} aria-hidden /></HeaderLink>
            <HeaderLink href="/approvals" label="Čaká na mňa" count={waiting} what="čaká na vybavenie" className="hidden lg:flex"><ListChecks size={20} aria-hidden /></HeaderLink>
            <HeaderLink href="/notifications" label="Upozornenia" count={inbox} what="neprečítaných" className="flex"><Bell size={20} aria-hidden /></HeaderLink>
            <details className="relative">
              <summary className="flex min-h-10 cursor-pointer list-none items-center gap-2 rounded-lg px-2 text-sm hover:bg-slate-100">
                <span className="flex h-8 w-8 items-center justify-center rounded-full bg-navy-800 text-xs font-bold text-white">
                  {(me.full_name || me.email).slice(0, 2).toUpperCase()}
                </span>
                <span className="hidden max-w-40 truncate sm:inline lg:hidden 2xl:inline">{me.full_name || me.email}</span>
              </summary>
              <div className="absolute right-0 mt-2 w-64 rounded-xl border border-slate-200 bg-surface p-2 shadow-lg">
                <p className="truncate px-3 py-2 text-xs text-slate-500">{me.email}</p>
                <Link href="/settings/notifications" className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm hover:bg-slate-100"><Bell size={16} />Nastavenie upozornení</Link>
                <Link href="/settings/security" className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm hover:bg-slate-100"><ShieldCheck size={16} />Zabezpečenie účtu</Link>
                <ThemeSwitch />
                <form action={signOut}>
                  <button className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm hover:bg-slate-100"><LogOut size={16} />Odhlásiť</button>
                </form>
                <form action={logoutEverywhere}>
                  <button className="w-full rounded-lg px-3 py-2 text-left text-sm text-crit-600 hover:bg-red-50">Odhlásiť zo všetkých zariadení</button>
                </form>
              </div>
            </details>
          </div>
        </header>
        <main className="mx-auto w-full max-w-[90rem] flex-1 px-4 py-6 lg:px-8">
          {canAny(membership, "diary.write.all", "diary.write.assigned") && <DiarySync owner={`${me.id}:${membership.organization_id}`} />}
          {children}
        </main>
      <BottomBar main={main} modules={modules} />
    </div>
  );
}
