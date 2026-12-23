import type { NextRequest } from "next/server";
import { downloadOrg } from "@/lib/download";

export async function GET(req: NextRequest) {
  return downloadOrg(req, "cash-flow.xlsx", ["date_from", "date_to", "project_id"]);
}
