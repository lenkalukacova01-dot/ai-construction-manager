import type { Metadata } from "next";
import Link from "next/link";
import { api } from "@/lib/api";
import { KIND_LABEL, type Movement } from "@/lib/types-stock";
import { Card } from "@/components/ui";
import { period } from "../../fleet/data";
import { Filters, FPeriod, FSelect } from "../../fleet/filters";
import { peopleOptions, projOptions, stockAccess, stockOptions, warehouses, whOptions } from "../data";
import { MovesTable } from "../moves-table";

export const metadata: Metadata = { title: "Pohyby skladu" };
const PAGE = 100;

export default async function MovementsPage({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const { orgId } = await stockAccess();
  const sp = await searchParams;
  const { from, to } = period(sp, 90);
  const page = Math.max(1, Math.min(1000, Number(sp.page) || 1));
  const [moves, whs, opts] = await Promise.all([
    api<Movement[]>(`/organizations/${orgId}/stock-movements`, { query: { date_from: from, date_to: to, warehouse_id: sp.wh, project_id: sp.project, kind: sp.kind, person_id: sp.person, limit: String(PAGE + 1), offset: String((page - 1) * PAGE) } }),
    warehouses(orgId), stockOptions(orgId),
  ]);
  const link = (n: number) => `?${new URLSearchParams([...Object.entries({ ...sp, from, to }).filter((e): e is [string, string] => !!e[1] && e[0] !== "page"), ["page", String(n)]])}`;
  return (
    <>
      <Filters><FPeriod from={from} to={to} /><FSelect name="kind" label="Pohyb" value={sp.kind} options={KIND_LABEL} all="všetky" /><FSelect name="wh" label="Sklad" value={sp.wh} options={whOptions(whs, true)} all="všetky" />
        <FSelect name="project" label="Stavba" value={sp.project} options={projOptions(opts)} all="všetky" /><FSelect name="person" label="Osoba" value={sp.person} options={peopleOptions(opts)} all="všetky" /></Filters>
      <Card title="Pohyby"><MovesTable moves={moves.slice(0, PAGE)} />
        <nav aria-label="Stránkovanie" className="mt-4 flex justify-between text-sm font-semibold text-accent-700">{page > 1 ? <Link href={link(page - 1)}>← Novšie</Link> : <span />}{moves.length > PAGE && <Link href={link(page + 1)}>Staršie →</Link>}</nav>
      </Card>
    </>
  );
}
