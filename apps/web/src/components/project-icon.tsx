import {
  BadgeCheck, BookOpenText, Boxes, Building2, Calculator, CalendarRange, ChartNoAxesCombined, ClipboardCheck, Clock, Files, FilePenLine, FolderOpen, HardHat, House,
  ListChecks, ReceiptText, Share2, ShoppingCart, SplitIcon, TrendingUp, Truck, Wallet, Coins, type LucideIcon,
} from "lucide-react";
import type { ProjectGroup, ProjectPage } from "@/lib/project-nav";

const ICONS: Record<ProjectPage | `g:${ProjectGroup}`, LucideIcon> = {
  "g:overview": House, "g:finance": Wallet, "g:progress": CalendarRange, "g:docs": FolderOpen, "g:quality": BadgeCheck,
  budget: Calculator, costs: Coins, invoices: ReceiptText, orders: ShoppingCart, changes: FilePenLine, economics: ChartNoAxesCombined, forecast: TrendingUp,
  schedule: CalendarRange, diary: BookOpenText, tasks: ListChecks, attendance: Clock, logistics: Truck, "what-if": SplitIcon,
  documents: Files, bim: Boxes, passport: Building2, portal: Share2, quality: ClipboardCheck, safety: HardHat,
};
export function ProjectIcon({ name, size = 18, className }: { name: ProjectPage | `g:${ProjectGroup}`; size?: number; className?: string }) {
  const Icon = ICONS[name];
  return <Icon size={size} strokeWidth={1.9} aria-hidden className={className} />;
}
