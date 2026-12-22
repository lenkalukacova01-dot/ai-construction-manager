import { api } from "@/lib/api";
import { orgOf, scanRoute } from "@/lib/scan-api";

/** Mimoriadna inventúra jednej položky priamo pri regáli (iba s oprávnením spravovať sklad, overí databáza). */
export async function POST(req: Request) {
  return scanRoute(req, async (b) => {
    const today = new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Bratislava" }).format(new Date());
    const { id } = await api<{ id: string }>(`/organizations/${orgOf(b)}/stock/inventories`, {
      method: "POST", body: { warehouse_id: b.warehouse_id, name: `Mimoriadna: ${String(b.name).slice(0, 150)}`, kind: "extraordinary", scope: "items", scope_materials: [b.material_id], starts_on: today, deadline: today },
    });
    await api(`/stock/inventories/${id}/start`, { method: "POST" });
    return { id };
  });
}
