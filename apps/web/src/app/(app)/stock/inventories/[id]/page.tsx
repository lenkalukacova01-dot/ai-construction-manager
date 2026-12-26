import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { can } from "@/lib/permissions";
import { UUID } from "@/lib/form-data";
import { formatDate, formatDateTime, formatMoney, formatNumber } from "@/lib/i18n";
import { INVENTORY_SCOPE, INVENTORY_STATUS, LINE_STATE, type InventoryDetail, type Material, type Movement, type Zone } from "@/lib/types-stock";
import { ActionButton } from "@/components/action-button";
import { Dl, Stat, Table, Td } from "@/components/data-table";
import { Alert, Badge, ButtonLink, Card, cx } from "@/components/ui";
import { period } from "../../../fleet/data";
import { startInventory, submitInventory } from "../../actions";
import { locations, peopleOptions, stockAccess, stockOptions, warehouses, whOptions } from "../../data";
import { ApproveInventoryForm, CancelInventoryForm, CountForm, ExtraCountForm, InventoryForm, ReopenForm } from "../../forms";
import { MovesTable } from "../../moves-table";
import { ExportLink } from "@/components/export-link";

export const metadata: Metadata = { title: "Inventúra" };
const FILTERS: Record<string, string> = { "": "Všetky", unchecked: "Neskontrolované", diff: "S rozdielom", match: "Sedí" };

export default async function InventoryPage({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ show?: string }> }) {
  const { id } = await params;
  if (!UUID.test(id)) notFound();
  const { orgId, manage, approve, membership } = await stockAccess();
  const inv = await api<InventoryDetail>(`/stock/inventories/${id}`).catch((e) => { if (e instanceof ApiError && e.status === 404) notFound(); throw e; });
  const show = (await searchParams).show ?? "";
  const counting = inv.status === "counting" && inv.can_count;
  const s = inv.summary;
  const [mats, locs, moves] = await Promise.all([
    counting || (manage && inv.status === "planned") ? api<Material[]>(`/organizations/${orgId}/materials`) : [], counting || (manage && inv.status === "planned") ? locations(orgId) : [],
    inv.status === "approved" ? api<Movement[]>(`/organizations/${orgId}/stock-movements`, { query: { inventory_id: id, limit: "1000" } }) : [],
  ]);
  const matOptions = mats.map((m) => ({ id: m.id, label: `${m.code} · ${m.name}` }));
  const lines = inv.lines.filter((l) => !show || (show === "diff" ? ["shortage", "surplus", "not_found"].includes(l.state) : show === "unchecked" ? l.counted === null : l.state === show));
  const hidden = inv.lines.some((l) => l.expected === null) && !["approved", "cancelled"].includes(inv.status);
  const edit = manage && inv.status === "planned" ? await Promise.all([warehouses(orgId), api<Zone[]>(`/organizations/${orgId}/stock/zones`), stockOptions(orgId)]) : null;
  return (
    <div className="flex flex-col gap-6">
      <Card title={<>{inv.name} <Badge tone={inv.status === "approved" ? "ok" : inv.status === "review" ? "warn" : "info"}>{INVENTORY_STATUS[inv.status]}</Badge></>} actions={counting && <ButtonLink href={`/scan?inv=${id}`} prefetch={false}>Počítať skenovaním</ButtonLink>}>
        <Dl items={[["Sklad", `${inv.warehouse_code} · ${inv.warehouse_name}`], ["Rozsah", INVENTORY_SCOPE[inv.scope] + (inv.scope_category ? `: ${inv.scope_category}` : "")], ["Termín", `${formatDate(inv.starts_on)} – ${formatDate(inv.deadline)}`], ["Pracovníci", inv.workers.map((w) => w.name).join(", ") || "každý s oprávnením"],
          ["Odoslal na schválenie", inv.submitted_at && `${inv.submitted_by_name}, ${formatDateTime(inv.submitted_at)}`], ["Rozhodol", inv.decided_at && `${inv.decided_by_name}, ${formatDateTime(inv.decided_at)}`]]} />
        {(inv.note || inv.decision_note) && <p className="mt-3 text-sm text-slate-600">{[inv.note, inv.decision_note].filter(Boolean).join(" · ")}</p>}
        {["counting", "review"].includes(inv.status) && <p className="mt-3 text-sm text-slate-500">Počítanie nemení stav skladu. Rozdiely sa zapíšu až po schválení.</p>}
        <div className="mt-4 flex flex-wrap gap-3">
          {inv.status === "planned" && inv.can_count && <ActionButton action={startInventory} fields={{ inventory_id: id }} variant="primary" confirm="Spustiť počítanie? Uloží sa evidovaný stav na porovnanie.">Začať počítanie</ActionButton>}
          {inv.status === "planned" && !inv.can_count && can(membership, "stock.manage") && <ActionButton action={startInventory} fields={{ inventory_id: id }} variant="primary">Začať počítanie</ActionButton>}
          {counting && <ActionButton action={submitInventory} fields={{ inventory_id: id }} confirm={s.unchecked ? `Neskontrolovaných ostáva ${s.unchecked} položiek. Odoslať na schválenie?` : "Odoslať na schválenie?"}>Odoslať na schválenie</ActionButton>}
          {inv.lines.length > 0 && <span className="self-center"><ExportLink href={`/exports/file/inventory/${id}`}>Inventúrny súpis v Exceli</ExportLink></span>}
        </div>
      </Card>
      {inv.status !== "planned" && <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
        <Stat label="Položky" value={s.total} /><Stat label="Neskontrolované" value={s.unchecked} tone={s.unchecked ? "warn" : "ok"} />
        {!hidden && <><Stat label="Sedí" value={s.match} tone="ok" /><Stat label="Manko" value={s.shortage} note={formatMoney(s.shortage_value, inv.currency)} tone={s.shortage ? "crit" : undefined} />
          <Stat label="Nenájdené" value={s.not_found} tone={s.not_found ? "crit" : undefined} /><Stat label="Prebytok" value={s.surplus} note={formatMoney(s.surplus_value, inv.currency)} tone={s.surplus ? "warn" : undefined} /></>}
      </div>}
      {hidden && inv.status === "counting" && <Alert tone="info">Evidovaný stav je počas počítania skrytý, aby neovplyvnil výsledok.</Alert>}
      {inv.status === "review" && approve && <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Schválenie"><p className="mb-3 text-sm text-slate-600">Schválením vzniknú opravné pohyby s plnou históriou. Pohyby zapísané počas inventúry ostanú zachované.</p><ApproveInventoryForm inventoryId={id} version={inv.version} unchecked={s.unchecked} /></Card>
        <Card title="Prepočítanie"><ReopenForm inventoryId={id} lines={inv.lines.filter((l) => l.state !== "match").map((l) => ({ id: l.id, label: `${l.code} · ${l.name}${l.location_code ? ` (${l.location_code})` : ""}` }))} /></Card>
      </div>}
      {inv.lines.length > 0 && <Card title="Položky inventúry" actions={<nav aria-label="Zobraziť" className="flex flex-wrap gap-1 text-sm">{Object.entries(FILTERS).map(([k, l]) => (hidden && k && k !== "unchecked") ? null : <Link key={k} href={k ? `?show=${k}` : "?"} className={cx("rounded-full px-3 py-1", show === k ? "bg-accent-600 text-on-accent" : "bg-slate-100")}>{l}</Link>)}</nav>}>
        <Table min={760} head={["Položka", "Pozícia", "+>Evidované", "+>Napočítané", ">Rozdiel", ">Hodnota", "!Stav", ...(counting ? ["!>Zapísať počet"] : [])]}>
          {lines.map((l) => (
            <tr key={l.id}><Td><strong className="font-mono text-xs">{l.code}</strong> {l.name}{l.counted_by_name && <span className="block text-xs text-slate-500">{l.counted_by_name}, {formatDateTime(l.counted_at)}{l.count_entries > 1 && `, ${l.count_entries} zápisov`}</span>}</Td><Td>{l.location_code ?? "—"}</Td>
              <Td r>{l.expected === null ? "—" : `${formatNumber(l.expected)} ${l.unit}`}</Td><Td r>{l.counted === null ? "—" : `${formatNumber(l.counted)} ${l.unit}`}</Td><Td r className={Number(l.diff) < 0 ? "text-crit-600" : Number(l.diff) > 0 ? "text-warn-600" : undefined}>{l.diff === null ? "—" : `${Number(l.diff) > 0 ? "+" : ""}${formatNumber(l.diff)}`}</Td><Td r>{l.diff_value === null ? "—" : formatMoney(l.diff_value, inv.currency)}</Td>
              <Td><Badge tone={l.state === "match" ? "ok" : ["shortage", "not_found"].includes(l.state) ? "crit" : l.state === "surplus" ? "warn" : "neutral"}>{LINE_STATE[l.state] ?? l.state}</Badge>{l.recount && <span className="block text-xs text-warn-600">prepočítať</span>}</Td>
              {counting && <Td><CountForm inventoryId={id} materialId={l.material_id} locationId={l.location_id} counted={l.counted} /></Td>}</tr>
          ))}
        </Table>
      </Card>}
      {counting && <div className="max-w-xl"><Card title="Našla sa položka mimo zoznamu"><ExtraCountForm inventoryId={id} materials={matOptions} locations={locs.filter((l) => l.warehouse_id === inv.warehouse_id).map((l) => ({ id: l.id, label: l.code }))} /></Card></div>}
      {edit && <div className="max-w-2xl"><Card title="Upraviť plán"><InventoryForm key={inv.version} inventory={inv} today={period({}).to} warehouses={whOptions(edit[0])} zones={edit[1]} locations={locs} materials={matOptions} people={peopleOptions(edit[2])} categories={edit[2].categories} /></Card></div>}
      {moves.length > 0 && <Card title="Opravné pohyby"><MovesTable moves={moves} /></Card>}
      {manage && ["planned", "counting", "review"].includes(inv.status) && <details className="max-w-xl text-sm"><summary className="cursor-pointer text-crit-600">Zrušiť inventúru</summary><div className="mt-3"><CancelInventoryForm inventoryId={id} /></div></details>}
    </div>
  );
}
