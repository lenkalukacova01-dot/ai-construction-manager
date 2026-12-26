import Image from "next/image";
import Link from "next/link";
import { Bell, Building2, GitBranch, ListChecks, MessageCircle, CalendarDays, Clock, ClipboardList, HardHat, LayoutDashboard, LogOut, QrCode, ReceiptText, ScanLine, ScrollText, ShieldCheck, Sparkles, Bot, ShoppingCart, TrendingUp, Truck, Users, Van, Warehouse } from "lucide-react";
import { LOGO_CLASS, type Me, type Membership } from "@/lib/types";
import { can, canAny } from "@/lib/permissions";
import { RememberBrand } from "./remember-brand";
import { ThemeSwitch } from "./theme";
import { NavLinks, type NavItem } from "./nav-links";
import { cx } from "./ui";
import { QUALITY_NAV_PERMISSIONS } from "@/lib/types-quality";
import { switchOrganization, logoutEverywhere } from "@/app/(app)/actions";
import { signOut } from "@/app/(auth)/actions";

export function AppShell({ me, membership, unread = 0, inbox = 0, waiting = 0, children }: {
  me: Me; membership: Membership; unread?: number; inbox?: number; waiting?: number; children: React.ReactNode;
}) {
  const scan: NavItem = { href: "/scan", label: "Skenovať QR", icon: <ScanLine size={18} /> };
  const mine: NavItem = { href: "/approvals", label: "Čaká na mňa", icon: <ListChecks size={18} />, badge: waiting, badgeLabel: "čaká na vybavenie" };
  // Kto schvaľuje, má „Čaká na mňa“ na mobile priamo v spodnej lište; ostatní za dochádzkou.
  const approves = canAny(membership, "purchase.approve.all", "purchase.approve.assigned", "invoice.approve.all", "invoice.approve.assigned", "change.approve.all", "change.approve.assigned", "leave.approve.all", "leave.approve.assigned", "stock.approve");
  // Menu obsahuje iba moduly, ktoré sú implementované a na ktoré má používateľ oprávnenie.
  const items: NavItem[] = [
    { href: "/dashboard", label: "Dashboard", icon: <LayoutDashboard size={18} /> },
    // Skladník skenuje celý deň, preto má skenovanie na mobile priamo v spodnej lište.
    ...(can(membership, "stock.receive") && !can(membership, "org.settings.manage") ? [scan] : []),
    { href: "/projects", label: "Projekty", icon: <ClipboardList size={18} /> },
    { href: "/chat", label: "Chat", icon: <MessageCircle size={18} />, badge: unread },
    ...(approves ? [mine] : []),
    ...(can(membership, "ai.use") ? [{ href: "/ai", label: "AI asistent", icon: <Sparkles size={18} /> }] : []),
    ...(canAny(membership, "attendance.read.own", "attendance.read.assigned", "attendance.read.all") ? [{ href: "/attendance", label: "Dochádzka", icon: <Clock size={18} /> }] : []),
    ...(approves ? [] : [mine]),
    ...(canAny(membership, "leave.request.own", "leave.read.assigned", "leave.read.all", "leave.approve.assigned", "leave.approve.all") ? [{ href: "/leave", label: "Neprítomnosti", icon: <CalendarDays size={18} /> }] : []),
    ...(can(membership, "employees.read") ? [{ href: "/employees", label: "Zamestnanci", icon: <HardHat size={18} /> }] : []),
    ...(canAny(membership, "invoice.read.all", "invoice.read.assigned") ? [{ href: "/invoices", label: "Faktúry", icon: <ReceiptText size={18} /> }] : []),
    ...(canAny(membership, "invoice.read.all", "dashboard.finance.read") ? [{ href: "/cash-flow", label: "Cash flow", icon: <TrendingUp size={18} /> }] : []),
    ...(canAny(membership, "purchase.read.all", "purchase.read.assigned") ? [{ href: "/orders", label: "Objednávky", icon: <ShoppingCart size={18} /> }] : []),
    ...(can(membership, "supplier.read") ? [{ href: "/suppliers", label: "Dodávatelia", icon: <Truck size={18} /> }] : []),
    ...(canAny(membership, ...QUALITY_NAV_PERMISSIONS) ? [{ href: "/quality", label: "Kvalita a BOZP", icon: <ShieldCheck size={18} /> }] : []),
    ...(canAny(membership, "passport.read.all", "passport.read.assigned") ? [{ href: "/passports", label: "Pasy budov", icon: <QrCode size={18} /> }] : []),
    ...(canAny(membership, "fleet.read.all", "fleet.read.assigned", "fleet.own") ? [{ href: "/fleet", label: "Vozový park", icon: <Van size={18} /> }] : []),
    ...(can(membership, "stock.read") ? [{ href: "/stock", label: "Sklad", icon: <Warehouse size={18} /> }] : []),
    ...(can(membership, "stock.read") && !(can(membership, "stock.receive") && !can(membership, "org.settings.manage")) ? [scan] : []),
    ...(can(membership, "users.read") ? [{ href: "/settings/users", label: "Používatelia", icon: <Users size={18} /> }] : []),
    ...(can(membership, "org.settings.manage") ? [{ href: "/settings/organization", label: "Nastavenia firmy", icon: <Building2 size={18} /> }] : []),
    ...(can(membership, "workflow.manage") ? [{ href: "/settings/workflows", label: "Schvaľovacie postupy", icon: <GitBranch size={18} /> }] : []),
    ...(can(membership, "ai.settings.manage") ? [{ href: "/settings/ai", label: "Nastavenie AI", icon: <Bot size={18} /> }] : []),
    ...(can(membership, "audit.read") ? [{ href: "/audit", label: "Audit", icon: <ScrollText size={18} /> }] : []),
  ];

  const animation = membership.logo_animation ?? "zoom-out";
  const logo = `/org-logo?o=${membership.organization_id}&v=${encodeURIComponent(membership.logo_path ?? "")}`;
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[248px_1fr]">
      <aside className="hidden bg-navy-900 text-white/85 lg:flex lg:flex-col">
        <Link href="/dashboard" className="flex items-center gap-3 px-5 py-5 text-base font-semibold leading-tight text-white">
          <Image src="/icons/icon-96.png" alt="" width={44} height={44} className="rounded-[22%] ring-1 ring-white/10" />AI Construction Manager</Link>
        <NavLinks items={items} variant="side" />
      </aside>

      <div className="flex min-w-0 flex-col pb-20 lg:pb-0">
        <header className="glass sticky top-0 z-10 flex flex-wrap items-center gap-3 border-b border-slate-200 px-4 py-2 lg:px-8">
          {!membership.logo_path && <Image src="/icons/icon-96.png" alt="AI CM" width={36} height={36} className="rounded-[22%] lg:hidden" />}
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
            <span className={cx("min-w-0 truncate text-sm font-semibold text-slate-800", membership.logo_path && "hidden sm:inline")}>{membership.organization_name}</span>
          )}
          <div className="ml-auto flex items-center gap-2">
            <Link href="/notifications" aria-label={inbox ? `Upozornenia (${inbox} neprečítaných)` : "Upozornenia"}
              className="relative flex h-10 w-10 items-center justify-center rounded-lg text-slate-700 hover:bg-slate-100">
              <Bell size={20} />
              {inbox > 0 && (
                <span className="absolute right-0.5 top-0.5 min-w-5 rounded-full bg-crit-solid px-1 text-center text-[11px] font-bold leading-5 text-white" aria-hidden>
                  {inbox > 99 ? "99+" : inbox}
                </span>
              )}
            </Link>
            <details className="relative">
              <summary className="flex min-h-10 cursor-pointer list-none items-center gap-2 rounded-lg px-2 text-sm hover:bg-slate-100">
                <span className="flex h-8 w-8 items-center justify-center rounded-full bg-navy-800 text-xs font-bold text-white">
                  {(me.full_name || me.email).slice(0, 2).toUpperCase()}
                </span>
                <span className="hidden max-w-40 truncate sm:inline">{me.full_name || me.email}</span>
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
        <main className="flex-1 px-4 py-6 lg:px-8">{children}</main>
      </div>

      <nav className="fixed inset-x-0 bottom-0 z-10 border-t border-slate-200 bg-surface lg:hidden" aria-label="Hlavné menu">
        <NavLinks items={items} variant="bottom" />
      </nav>
    </div>
  );
}
