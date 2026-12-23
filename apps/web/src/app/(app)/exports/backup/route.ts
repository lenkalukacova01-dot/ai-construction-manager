import type { NextRequest } from "next/server";
import { downloadOrg } from "@/lib/download";

/** Záloha údajov firmy; že ju žiada vlastník, overí API. */
export async function GET(req: NextRequest) {
  return downloadOrg(req, "backup", []);
}
