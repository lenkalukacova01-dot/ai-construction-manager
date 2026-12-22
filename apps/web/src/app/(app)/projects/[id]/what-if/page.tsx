import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { SCENARIO_KEYS, type Scenario, type WhatIf } from "@/lib/types-what-if";
import { WhatIfSimulator } from "@/components/what-if";
import { loadProject } from "../context";

export const metadata: Metadata = { title: "Čo ak?" };

export default async function WhatIfPage({ params, searchParams }: {
  params: Promise<{ id: string }>; searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { id } = await params;
  const { may } = await loadProject(id);
  if (!may("schedule.read")) notFound();
  const sp = await searchParams;
  let scenario: Scenario = {};
  for (const k of SCENARIO_KEYS) if (typeof sp[k] === "string" && sp[k]) scenario[k] = sp[k];
  let initial: WhatIf;
  try {
    initial = await api<WhatIf>(`/projects/${id}/what-if`, { query: scenario });
  } catch (e) {
    // Neplatný alebo zastaraný odkaz (napr. činnosť je už dokončená): začne sa bez zmien.
    if (!(e instanceof ApiError && e.status === 422)) throw e;
    scenario = {};
    initial = await api<WhatIf>(`/projects/${id}/what-if`);
  }
  return <WhatIfSimulator projectId={id} initial={initial} initialScenario={scenario} />;
}
