import { cookies } from "next/headers";
import { api, ApiError } from "@/lib/api";
import type { DiaryProject, DiarySnapshot } from "@/lib/diary-store";
import { canAny } from "@/lib/permissions";
import { scanRoute } from "@/lib/scan-api";
import { ORG_COOKIE } from "@/lib/session";

/** Stavby, do ktorých denníka smie používateľ zapisovať; telefón si ich uloží na prácu bez signálu. */
export async function GET() {
  return scanRoute(null, async (_, me): Promise<DiarySnapshot> => {
    const wanted = (await cookies()).get(ORG_COOKIE)?.value;
    const m = me.memberships.find((x) => x.organization_id === wanted) ?? me.memberships[0];
    if (!m || m.mfa_blocked || !canAny(m, "diary.write.all", "diary.write.assigned")) throw new ApiError(403, "Na zápis do denníka nemáte oprávnenie.");
    return { key: `${me.id}:${m.organization_id}`, organization: m.organization_name, projects: await api<DiaryProject[]>(`/organizations/${m.organization_id}/diary/projects`) };
  });
}
