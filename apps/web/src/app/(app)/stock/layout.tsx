import { ScanLine } from "lucide-react";
import { ButtonLink, PageHeader } from "@/components/ui";
import { FleetTabs } from "../fleet/tabs";
import { stockAccess } from "./data";

export default async function StockLayout({ children }: { children: React.ReactNode }) {
  const { manage, approve } = await stockAccess();
  const tabs = [
    { href: "/stock", label: "Prehľad" }, { href: "/stock/items", label: "Položky" }, { href: "/stock/movements", label: "Pohyby" }, { href: "/stock/locations", label: "Sklady a pozície" },
    { href: "/stock/inventories", label: "Inventúry" }, { href: "/stock/approvals", label: "Schvaľovanie" }, { href: "/stock/loans", label: "Výpožičky" }, { href: "/stock/alerts", label: "Upozornenia a nákup" },
    { href: "/stock/labels", label: "QR etikety" }, ...(manage || approve ? [{ href: "/stock/settings", label: "Pravidlá" }] : []),
  ];
  return <>
    <PageHeader title="Sklad" subtitle="Zásoby, QR kódy, pohyby a inventúry všetkých skladov" actions={<ButtonLink href="/scan" prefetch={false}><ScanLine size={18} />Skenovať QR</ButtonLink>} />
    <FleetTabs tabs={tabs} label="Časti skladu" />{children}
  </>;
}
