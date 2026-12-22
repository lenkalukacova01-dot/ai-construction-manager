import type { Metadata } from "next";
import { api } from "@/lib/api";
import { UUID } from "@/lib/form-data";
import type { Zone } from "@/lib/types-stock";
import { locations, stockAccess, stockOptions, warehouses, whOptions } from "../data";
import { LabelsTool } from "./labels-tool";

export const metadata: Metadata = { title: "Tlač QR kódov" };

export default async function LabelsPage({ searchParams }: { searchParams: Promise<{ target?: string; wh?: string; ids?: string }> }) {
  const { orgId } = await stockAccess();
  const sp = await searchParams;
  const [whs, zones, locs, opts] = await Promise.all([warehouses(orgId), api<Zone[]>(`/organizations/${orgId}/stock/zones`), locations(orgId), stockOptions(orgId)]);
  return <LabelsTool warehouses={whOptions(whs)} zones={zones} locations={locs} categories={opts.categories} manufacturers={opts.manufacturers} addresses={[...new Set(whs.map((w) => w.address).filter((a): a is string => !!a))]}
    initial={{ target: sp.target === "locations" ? "locations" : "materials", warehouse_id: UUID.test(sp.wh ?? "") ? sp.wh! : "" }} ids={(sp.ids ?? "").split(",").filter((x) => UUID.test(x))} />;
}
