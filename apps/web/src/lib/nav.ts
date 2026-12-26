import type { Membership } from "./types";
import { can, canAny } from "./permissions";
import { QUALITY_NAV_PERMISSIONS } from "./types-quality";

export type NavGroup = "people" | "finance" | "stock" | "quality" | "more";
export const GROUP_LABEL: Record<NavGroup, string> = { people: "Ľudia", finance: "Financie", stock: "Sklad a nákup", quality: "Kvalita", more: "Viac" };
/** icon = súbor v /media/icons (3D ikona modulu). */
export type NavItem = { href: string; label: string; icon: string; badge?: number; badgeLabel?: string };
export type ModuleItem = NavItem & { group: NavGroup };

/** Kto schvaľuje, má na dashboarde prednostne „Čaká na mňa“, nie vlastnú dochádzku. */
export function approves(m: Membership) {
  return canAny(m, "purchase.approve.all", "purchase.approve.assigned", "invoice.approve.all", "invoice.approve.assigned", "change.approve.all", "change.approve.assigned", "leave.approve.all", "leave.approve.assigned", "stock.approve");
}
/** Skladník skenuje celý deň. */
export function isStorekeeper(m: Membership) {
  return can(m, "stock.receive") && !can(m, "org.settings.manage");
}

/** Štyri stále miesta spodnej lišty a hornej navigácie. */
export function mainItems(unread: number, waiting: number): NavItem[] {
  return [
    { href: "/dashboard", label: "Dashboard", icon: "dashboard" },
    { href: "/projects", label: "Projekty", icon: "projekty" },
    { href: "/chat", label: "Chat", icon: "chat", badge: unread, badgeLabel: "neprečítaných" },
    { href: "/approvals", label: "Čaká na mňa", icon: "caka-na-mna", badge: waiting, badgeLabel: "čaká na vybavenie" },
  ];
}

/** Ostatné moduly: iba tie, na ktoré má používateľ oprávnenie. */
export function moduleItems(m: Membership): ModuleItem[] {
  const all: (ModuleItem | false)[] = [
    canAny(m, "attendance.read.own", "attendance.read.assigned", "attendance.read.all") && { group: "people", href: "/attendance", label: "Dochádzka", icon: "dochadzka" },
    canAny(m, "leave.request.own", "leave.read.assigned", "leave.read.all", "leave.approve.assigned", "leave.approve.all") && { group: "people", href: "/leave", label: "Neprítomnosti", icon: "nepritomnosti" },
    can(m, "employees.read") && { group: "people", href: "/employees", label: "Zamestnanci", icon: "zamestnanci" },
    canAny(m, "invoice.read.all", "invoice.read.assigned") && { group: "finance", href: "/invoices", label: "Faktúry", icon: "faktury" },
    canAny(m, "invoice.read.all", "dashboard.finance.read") && { group: "finance", href: "/cash-flow", label: "Cash flow", icon: "cash-flow" },
    can(m, "stock.read") && { group: "stock", href: "/stock", label: "Sklad", icon: "sklad" },
    can(m, "stock.read") && { group: "stock", href: "/scan", label: "Skenovať QR", icon: "skenovat" },
    canAny(m, "purchase.read.all", "purchase.read.assigned") && { group: "stock", href: "/orders", label: "Objednávky", icon: "objednavky" },
    can(m, "supplier.read") && { group: "stock", href: "/suppliers", label: "Dodávatelia", icon: "dodavatelia" },
    canAny(m, ...QUALITY_NAV_PERMISSIONS) && { group: "quality", href: "/quality", label: "Kvalita a BOZP", icon: "kvalita" },
    canAny(m, "passport.read.all", "passport.read.assigned") && { group: "quality", href: "/passports", label: "Pasy budov", icon: "pasy-budov" },
    canAny(m, "diary.write.all", "diary.write.assigned") && { group: "more", href: "/diary", label: "Zápis do denníka", icon: "dennik" },
    can(m, "ai.use") && { group: "more", href: "/ai", label: "AI asistent", icon: "ai" },
    canAny(m, "fleet.read.all", "fleet.read.assigned", "fleet.own") && { group: "more", href: "/fleet", label: "Vozový park", icon: "vozovy-park" },
    can(m, "users.read") && { group: "more", href: "/settings/users", label: "Používatelia", icon: "pouzivatelia" },
    can(m, "org.settings.manage") && { group: "more", href: "/settings/organization", label: "Nastavenia firmy", icon: "firma" },
    can(m, "workflow.manage") && { group: "more", href: "/settings/workflows", label: "Schvaľovacie postupy", icon: "postupy" },
    can(m, "ai.settings.manage") && { group: "more", href: "/settings/ai", label: "Nastavenie AI", icon: "nastavenie-ai" },
    can(m, "audit.read") && { group: "more", href: "/audit", label: "Audit", icon: "audit" },
  ];
  return all.filter((x): x is ModuleItem => x !== false);
}
export const isActive = (path: string, href: string) => path === href || path.startsWith(href + "/");
