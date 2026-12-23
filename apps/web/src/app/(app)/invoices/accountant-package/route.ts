import type { NextRequest } from "next/server";
import { downloadOrg } from "@/lib/download";

/** Mesačný balík pre účtovníčku (ZIP). */
export async function GET(req: NextRequest) {
  return downloadOrg(req, "accountant-package", ["month", "pdf"]);
}
