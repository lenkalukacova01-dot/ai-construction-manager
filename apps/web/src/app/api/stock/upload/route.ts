import { api, ApiError } from "@/lib/api";
import { scanRoute } from "@/lib/scan-api";

const UUID = /^[0-9a-f-]{36}$/;

/** Fotografia k zápisu: začiatok a dokončenie priameho nahrania do úložiska. */
export async function POST(req: Request) {
  return scanRoute(req, async (b) => {
    if (b.step === "start" && UUID.test(String(b.material_id)) && UUID.test(String(b.request_id))) {
      return api(`/materials/${b.material_id}/files`, { method: "POST", body: { kind: "movement", request_id: b.request_id, file_name: b.file_name, mime_type: b.mime_type, size_bytes: b.size_bytes } });
    }
    if (b.step === "complete" && UUID.test(String(b.file_id))) return api(`/stock/files/${b.file_id}/complete`, { method: "POST" });
    throw new ApiError(422, "Neplatná požiadavka.");
  });
}
