import type { Metadata } from "next";
import { api } from "@/lib/api";
import { canAny } from "@/lib/permissions";
import { formatDate, formatDateTime } from "@/lib/i18n";
import type { Device, PanelSettings, PinRow } from "@/lib/types-panel";
import { Badge, Card, EmptyState, PageHeader } from "@/components/ui";
import { Table, Td } from "@/components/data-table";
import { ActionButton } from "@/components/action-button";
import { PanelNav } from "@/components/panel-nav";
import { AddTabletForm, PanelSettingsForm, PinButton, RevealPin, TabletRow } from "@/components/panel-forms";
import { updateTablet } from "../../panel-actions";
import { navCounts, panelPage } from "../data";

export const metadata: Metadata = { title: "Tablety a PIN" };

/** Zelená, kým sa tablet ozval za posledných 15 minút (hlási sa každú minútu). */
function Seen({ d, now }: { d: Device; now: number }) {
  if (!d.is_active) return <Badge>Odpojený</Badge>;
  if (!d.paired_at) return <Badge tone="info">Čaká na spárovanie</Badge>;
  const live = d.last_seen_at && now - Date.parse(d.last_seen_at) < 15 * 60_000;
  return <><Badge tone={live ? "ok" : "warn"}>{live ? "Pripojený" : "Bez spojenia"}</Badge><span className="mt-1 block text-xs text-slate-500">{d.last_seen_at ? `naposledy ${formatDateTime(d.last_seen_at)}` : "ešte sa neozval"}{d.pending_events > 0 && `, čaká ${d.pending_events}`}</span></>;
}

export default async function TabletsPage() {
  const { m, org, base, projects, overview } = await panelPage();
  const manages = canAny(m, "attendance.devices.assigned", "attendance.devices.all");
  const [devices, pins, settings, o, sites] = await Promise.all([
    api<Device[]>(`${base}/devices`), manages ? api<PinRow[]>(`${base}/pins`) : [], api<PanelSettings>(`${base}/settings`), overview(), projects(),
  ]);
  const now = Date.parse(o.generated_at);
  return (
    <>
      <PageHeader title="Tablety a PIN" subtitle="Zariadenia na stavbách, kódy pracovníkov a pravidlá smien" />
      <PanelNav m={m} active="tablets" counts={navCounts(o)} />
      <div className="grid gap-6">
        <div className="grid gap-6 xl:grid-cols-3">
          <Card title="Tablety" className={manages ? "xl:col-span-2" : "xl:col-span-3"}>
            {devices.length === 0 ? <EmptyState title="Zatiaľ žiadny tablet" text="Pridajte tablet, na ňom otvorte v Chrome adresu aplikácie s koncovkou /panel a prepíšte párovací kód." /> : (
              <Table head={["Tablet", "Stavba", "Stav", ""]} min={620}>
                {devices.map((d) => <tr key={d.id}>
                  <Td className="font-medium">{d.name}</Td><Td>{d.project_name}</Td><Td><Seen d={d} now={now} /></Td>
                  <Td>{d.can_manage && d.is_active && <div className="flex flex-wrap items-start gap-1"><TabletRow d={d} projects={sites} />
                    <ActionButton action={updateTablet} variant="ghost" fields={{ device_id: d.id, revoke: "true" }} confirm={`Odpojiť ${d.name}? Tablet prestane fungovať hneď${d.pending_events ? ` a ${d.pending_events} neodoslaných záznamov treba doplniť ručne` : ""}.`}>Odpojiť</ActionButton></div>}</Td>
                </tr>)}
              </Table>
            )}
          </Card>
          {manages && <Card title="Pridať tablet"><AddTabletForm orgId={org} projects={sites} />
            <p className="mt-4 text-sm text-slate-600">Na tablete otvorte v Chrome adresu tejto aplikácie s koncovkou <b>/panel</b> a zadajte kód. Na tablete sa neprihlasujte svojím účtom.</p></Card>}
        </div>
        {manages && (
          <Card title="PIN kódy pracovníkov">
            <p className="mb-3 text-sm text-slate-600">Nový PIN môžete vydať kedykoľvek, aj keď je doterajší zablokovaný. {pins.some((p) => p.can_reveal) ? "Zobraziť platný PIN môže iba vlastník firmy a každé zobrazenie sa zapíše do auditu." : "Platný PIN si môže zobraziť iba vlastník firmy."}</p>
            {pins.length === 0 ? <EmptyState title="Žiadni pracovníci" text="PIN môžete vydať ľuďom prideleným na vaše stavby. Pridelíte ich v časti Preloženia." /> : (
              <Table head={["Pracovník", "Stavby", "PIN", ""]} min={620}>
                {pins.map((p) => <tr key={p.employee_id}>
                  <Td><span className="font-medium">{p.employee_name}</span>{p.position && <span className="block text-xs text-slate-500">{p.position}</span>}</Td><Td>{p.projects ?? "—"}</Td>
                  <Td>{p.locked_until && Date.parse(p.locked_until) > now ? <Badge tone="crit">Zablokovaný do {formatDateTime(p.locked_until)}</Badge>
                    : p.set_at ? <span className="text-slate-600">{p.changed_by_employee ? "vlastný" : "vydaný"} {formatDate(p.set_at)}</span> : <Badge tone="warn">Nemá PIN</Badge>}</Td>
                  <Td><div className="flex flex-wrap items-start gap-2"><PinButton employeeId={p.employee_id} has={!!p.set_at} />{p.can_reveal && p.set_at && <RevealPin key={p.set_at} employeeId={p.employee_id} />}</div></Td>
                </tr>)}
              </Table>
            )}
          </Card>
        )}
        {settings.can_manage && <Card title="Pravidlá a fotografovanie"><PanelSettingsForm orgId={org} s={settings} /></Card>}
      </div>
    </>
  );
}
