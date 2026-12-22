import type { Metadata } from "next";
import { api } from "@/lib/api";
import type { StockSettings } from "@/lib/types-stock";
import { Card } from "@/components/ui";
import { stockAccess } from "../data";
import { SettingsForm } from "../forms";

export const metadata: Metadata = { title: "Pravidlá skladu" };

export default async function SettingsPage() {
  const { orgId } = await stockAccess("stock.manage", "stock.approve");
  const s = await api<StockSettings>(`/organizations/${orgId}/stock/settings`);
  return <div className="max-w-xl"><Card title="Schvaľovanie a upozornenia"><SettingsForm key={s.version} s={s} /></Card></div>;
}
