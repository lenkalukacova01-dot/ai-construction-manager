import { api, ApiError } from "@/lib/api";
import { orgOf, scanRoute } from "@/lib/scan-api";

const UUID = /^[0-9a-f-]{36}$/;

/** Jeden zápis z telefónu. Číslo zápisu vytvoril telefón, preto sa pri opakovaní nič nezdvojí. */
export async function POST(req: Request) {
  return scanRoute(req, async (b) => {
    if (b.type === "operation") return api(`/organizations/${orgOf(b)}/stock/operations`, { method: "POST", body: b.body });
    if (b.type === "count" && UUID.test(String(b.inventory_id))) return api(`/stock/inventories/${b.inventory_id}/counts`, { method: "POST", body: b.body });
    throw new ApiError(422, "Neznámy druh záznamu.");
  });
}
