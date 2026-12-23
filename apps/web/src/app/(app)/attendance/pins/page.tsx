import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import type { PinRow } from "@/lib/types-panel";
import { Card, EmptyState, PageHeader } from "@/components/ui";
import { PanelNav, seesPins } from "@/components/panel-nav";
import { PinList } from "@/components/pin-list";
import { navCounts, panelPage } from "../data";

export const metadata: Metadata = { title: "PIN kódy" };

export default async function PinsPage() {
  const { m, org, base, overview } = await panelPage();
  if (!seesPins(m)) notFound();
  const [pins, o] = await Promise.all([api<PinRow[]>(`${base}/pins`), overview()]);
  const owner = pins.some((p) => p.can_reveal);
  return (
    <>
      <PageHeader title="PIN kódy" subtitle="Kódy zamestnancov do dochádzkového panela na tablete" />
      <PanelNav m={m} active="pins" counts={navCounts(o)} />
      <Card title={`Zamestnanci (${pins.length})`}>
        <p className="mb-4 text-sm text-slate-600">Nový PIN môžete vydať kedykoľvek, aj keď je doterajší zablokovaný. {owner ? "Zobraziť, poslať a exportovať PIN kódy môže iba vlastník firmy a všetko sa zapíše do auditu." : "Zobraziť a poslať platný PIN môže iba vlastník firmy."}</p>
        {pins.length === 0 ? <EmptyState title="Žiadni pracovníci" text="Zamestnancov pridáte v časti Zamestnanci. Vedúci tu vidí iba ľudí pridelených na svoje stavby." />
          : <PinList orgId={org} pins={pins} owner={owner} now={Date.parse(o.generated_at)} />}
      </Card>
    </>
  );
}
