import { api, ApiError } from "@/lib/api";
import type { DiaryBody } from "@/lib/diary-body";
import { scanRoute } from "@/lib/scan-api";
import type { DiaryEntry, DiaryEntryDetail } from "@/lib/types-diary";
import type { VoiceTarget } from "@/lib/types-diary-voice";

const UUID = /^[0-9a-f-]{36}$/;

/** Zápis do denníka z telefónu. Pravidlá denníka a oprávnenia overí API a databáza. */
export async function POST(req: Request) {
  return scanRoute(req, async (b) => {
    if (![b.id, b.project_id].every((v) => UUID.test(String(v))) || !b.body || typeof b.body !== "object") throw new ApiError(422, "Neplatný zápis.");
    const diary = `/projects/${b.project_id}/diary`;
    const body = b.body as DiaryBody;
    const create = async () => ({ entry_id: (await api<DiaryEntry>(diary, { method: "POST", body: { ...body, id: b.id } })).id });
    if (b.mode !== "append") return create();

    // Pripojenie k záznamu, ktorý za ten deň už existuje: k podpísanému sa zapíše doplnok.
    const target = await api<VoiceTarget>(`${diary}/voice/target`, { query: { day: body.entry_date ?? "" } });
    if (target.mode === "create" || !target.entry_id) return create();
    const entry = await api<DiaryEntryDetail>(`/diary/${target.entry_id}`);
    const text = body.work_description.trim();
    if (entry.work_description.includes(text) || entry.addenda.some((a) => a.text.includes(text))) return { entry_id: entry.id };  // už zapísané pri predošlom pokuse
    // Počasie, teplotu a počet ľudí v nepodpísanom zázname len doplní, nikdy neprepíše.
    const signed = target.mode === "addendum";
    const temps = signed || (entry.temperature_min === null && entry.temperature_max === null);
    const saved = await api<{ entry_id: string }>(`${diary}/voice/save`, {
      method: "POST",
      body: {
        ...body, mode: target.mode, version: target.version, tasks: [], material_requests: [],
        weather: signed || !entry.weather ? body.weather : null, workers_count: signed || entry.workers_count === null ? body.workers_count : null,
        temperature_min: temps ? body.temperature_min : null, temperature_max: temps ? body.temperature_max : null,
      },
    });
    return { entry_id: saved.entry_id };
  });
}
