import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import { formatDate } from "@/lib/i18n";
import type { Holiday, HrSettings } from "@/lib/types-hr";
import { Card, PageHeader } from "@/components/ui";
import { ActionButton } from "@/components/action-button";
import { HolidayForm, HrSettingsForm } from "@/components/hr-forms";
import { deleteHoliday, suggestHolidays } from "../../hr-actions";

export const metadata: Metadata = { title: "Sviatky a nastavenia HR" };

export default async function LeaveSettingsPage({ searchParams }: { searchParams: Promise<{ year?: string }> }) {
  const { membership: m } = await getActiveMembership();
  if (!can(m, "hr.settings.manage")) notFound();
  const org = m.organization_id;
  const q = Number((await searchParams).year);
  const year = q >= 2000 && q <= 2100 ? q : new Date().getFullYear();
  const [holidays, settings] = await Promise.all([
    api<Holiday[]>(`/organizations/${org}/holidays`, { query: { year: String(year) } }),
    api<HrSettings>(`/organizations/${org}/hr/settings`),
  ]);
  const weekday = (d: string) => new Intl.DateTimeFormat("sk-SK", { weekday: "long" }).format(new Date(d));
  return (
    <>
      <PageHeader title="Sviatky a nastavenia HR" subtitle="Kalendár dní pracovného pokoja pre výpočet dovoleniek a hranica upozornení" />
      <div className="grid gap-6 xl:grid-cols-3">
        <Card title={`Dni pracovného pokoja ${year} (${holidays.length})`} className="xl:col-span-2" actions={
          <div className="flex gap-3 text-sm">
            <a className="text-accent-700 hover:underline" href={`?year=${year - 1}`}>← {year - 1}</a>
            <a className="text-accent-700 hover:underline" href={`?year=${year + 1}`}>{year + 1} →</a>
          </div>}>
          {holidays.length === 0 ? <p className="mb-4 text-sm text-slate-500">Pre tento rok nie sú zadané žiadne sviatky, dovolenky sa počítajú iba bez víkendov.</p> : (
            <ul className="mb-4 divide-y divide-slate-100 text-sm">
              {holidays.map((h) => (
                <li key={h.id} className="flex items-center justify-between gap-2 py-1.5">
                  <span><span className="tabular-nums">{formatDate(h.day)}</span> <span className="text-slate-400">({weekday(h.day)})</span> · {h.name}</span>
                  <ActionButton action={deleteHoliday} variant="ghost" pendingText="…" fields={{ holiday_id: h.id }}>Odstrániť</ActionButton>
                </li>
              ))}
            </ul>
          )}
          <div className="flex flex-col gap-4 border-t border-slate-100 pt-4">
            {year >= 2026 && (
              <div>
                <ActionButton action={suggestHolidays} fields={{ org_id: org, year }} pendingText="Dopĺňam…">Doplniť štátne sviatky SR {year}</ActionButton>
                <p className="mt-1 text-xs text-slate-500">Návrh podľa zákona platného v decembri 2026 (napr. 1. 9. a 17. 11. už nie sú voľnom, v roku 2026 ani 8. 5. a 15. 9.). Existujúce dni ostanú. Pri zmene zákona zoznam upravte.</p>
              </div>
            )}
            <HolidayForm orgId={org} />
          </div>
        </Card>
        <Card title="Upozornenia na doklady">
          <p className="mb-3 text-sm text-slate-600">Doklady (školenia, prehliadky, preukazy) sa začnú hlásiť ako „končiaca platnosť“ tento počet dní vopred.</p>
          <HrSettingsForm orgId={org} days={settings.expiry_warning_days} />
        </Card>
      </div>
    </>
  );
}
