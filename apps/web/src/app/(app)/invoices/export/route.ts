import type { NextRequest } from "next/server";
import { downloadOrg } from "@/lib/download";

/** Faktúry v Exceli s rovnakými filtrami ako zoznam. */
export async function GET(req: NextRequest) {
  return downloadOrg(req, "invoices.xlsx", ["direction", "status", "unpaid", "overdue", "q", "project_id"]);
}
