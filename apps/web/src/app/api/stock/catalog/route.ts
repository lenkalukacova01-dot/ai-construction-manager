import { cookies } from "next/headers";
import { api, ApiError } from "@/lib/api";
import { scanRoute } from "@/lib/scan-api";
import { ORG_COOKIE } from "@/lib/session";
import type { Catalog } from "@/lib/types-stock";

/** Katalóg aktívnej firmy pre skenovanie; telefón si ho uloží na prácu bez signálu. */
export async function GET() {
  return scanRoute(null, async (_, me) => {
    const wanted = (await cookies()).get(ORG_COOKIE)?.value;
    const m = me.memberships.find((x) => x.organization_id === wanted) ?? me.memberships[0];
    if (!m || m.mfa_blocked || !m.permissions.includes("stock.read")) throw new ApiError(403, "Na sklad nemáte oprávnenie.");
    return { key: `${me.id}:${m.organization_id}`, organization: m.organization_name, manage: m.permissions.includes("stock.manage"), catalog: await api<Catalog>(`/organizations/${m.organization_id}/stock/catalog`) };
  });
}
