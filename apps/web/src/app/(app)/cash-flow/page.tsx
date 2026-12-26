import { cardLabels } from "@/components/data-table";
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { canAny } from "@/lib/permissions";
import { formatMoney } from "@/lib/i18n";
import { subMoney, sumMoney } from "@/lib/money";
import type { Project } from "@/lib/types";
import type { CashFlow } from "@/lib/types-finance";
import { Alert, Card, PageHeader } from "@/components/ui";
import { CashFlowChart } from "@/components/cash-flow-chart";

export const metadata: Metadata = { title: "Cash flow" };

const YM = /^\d{4}-(0[1-9]|1[0-2])$/;
function shift(ym: string, months: number): string {
  const [y, m] = ym.split("-").map(Number);
  const d = new Date(Date.UTC(y, m - 1 + months, 1));
  return d.toISOString().slice(0, 7);
}

export default async function CashFlowPage({ searchParams }: { searchParams: Promise<{ from?: string; to?: string; project?: string }> }) {
  const { membership } = await getActiveMembership();
  if (!canAny(membership, "invoice.read.all", "invoice.read.assigned", "dashboard.finance.read")) notFound();
  const sp = await searchParams;
  const now = new Date().toISOString().slice(0, 7);
  const from = sp.from && YM.test(sp.from) ? sp.from : shift(now, -5);
  const to = sp.to && YM.test(sp.to) ? sp.to : shift(now, 6);
  const projectId = sp.project && /^[0-9a-f-]{36}$/.test(sp.project) ? sp.project : undefined;

  let cf: CashFlow | null = null;
  let error: string | null = null;
  try {
    cf = await api<CashFlow>(`/organizations/${membership.organization_id}/cash-flow`, {
      query: { date_from: `${from}-01`, date_to: `${to}-01`, project_id: projectId },
    });
  } catch (e) {
    if (!(e instanceof ApiError) || ![403, 422].includes(e.status)) throw e;
    error = e.message;
  }
  const project = projectId ? await api<Project>(`/projects/${projectId}`).catch(() => null) : null;
  const currencies = [...new Set(cf?.rows.map((r) => r.currency) ?? [])];
  return (
    <>
      <PageHeader title={project ? `Cash flow – ${project.name}` : "Cash flow firmy"}
        subtitle="Skutočné príjmy a výdavky z úhrad faktúr; očakávané z neuhradených zostatkov podľa splatnosti" />
      <form className="mb-5 flex flex-wrap items-end gap-3 text-sm">
        {projectId && <input type="hidden" name="project" value={projectId} />}
        <label className="flex flex-col gap-1">Od<input type="month" name="from" defaultValue={from} className="min-h-9 rounded-lg border border-slate-300 px-2" /></label>
        <label className="flex flex-col gap-1">Do<input type="month" name="to" defaultValue={to} className="min-h-9 rounded-lg border border-slate-300 px-2" /></label>
        <button className="min-h-9 rounded-lg border border-slate-300 bg-surface px-3 font-medium hover:bg-slate-50">Zobraziť</button>
        {cf && currencies.length > 0 && <a className="flex min-h-9 items-center font-semibold text-accent-700 hover:underline" href={`/cash-flow/export?date_from=${from}-01&date_to=${to}-01${projectId ? `&project_id=${projectId}` : ""}`}>Stiahnuť Excel</a>}
        {projectId && <a className="text-accent-700 hover:underline" href={`/projects/${projectId}/invoices`}>← Faktúry stavby</a>}
      </form>
      {error && <Alert tone="warn">{error}</Alert>}
      {cf && currencies.length === 0 && <Card><p className="text-sm text-slate-500">V tomto období nie sú žiadne schválené faktúry.</p></Card>}
      {cf && currencies.map((c) => {
        const rows = cf.rows.filter((r) => r.currency === c);
        const inA = sumMoney(rows.map((r) => r.income_actual));
        const exA = sumMoney(rows.map((r) => r.expense_actual));
        const inE = sumMoney(rows.map((r) => r.income_expected));
        const exE = sumMoney(rows.map((r) => r.expense_expected));
        const tiles = [
          { label: "Prijaté úhrady", value: inA }, { label: "Zaplatené úhrady", value: exA },
          { label: "Čistý tok (skutočnosť)", value: subMoney(inA, exA) },
          { label: "Čistý tok vrátane očakávaných", value: subMoney(sumMoney([inA, inE]), sumMoney([exA, exE])) },
          { label: "Pohľadávky po splatnosti", value: cf.receivables_overdue[c] ?? "0", warn: true },
          { label: "Záväzky po splatnosti", value: cf.payables_overdue[c] ?? "0", warn: true },
        ];
        return (
          <Card key={c} title={`Mena ${c}`} className="mb-6">
            <dl className="mb-6 grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-6">
              {tiles.map((t) => (
                <div key={t.label} className="rounded-lg bg-slate-50 p-3">
                  <dt className="text-xs text-slate-500">{t.label}</dt>
                  <dd className={`mt-1 text-lg font-semibold tabular-nums ${t.warn && Number(t.value) > 0 ? "text-crit-600" : ""}`}>{formatMoney(t.value, c)}</dd>
                </div>
              ))}
            </dl>
            <CashFlowChart rows={rows} currency={c} />
            <details className="mt-4 text-sm">
              <summary className="cursor-pointer text-accent-700">Tabuľka hodnôt</summary>
              <div className="overflow-x-auto">
                <table className="cards mt-2 w-full min-w-[640px]" style={cardLabels("Mesiac", "Príjmy", "Výdavky", "Očak. príjmy", "Očak. výdavky", "Čistý tok")}>
                  <thead><tr className="text-right text-xs uppercase text-slate-500">
                    <th className="py-1 text-left">Mesiac</th><th className="py-1">Príjmy</th><th className="py-1">Výdavky</th>
                    <th className="py-1">Očak. príjmy</th><th className="py-1">Očak. výdavky</th><th className="py-1">Čistý tok</th>
                  </tr></thead>
                  <tbody className="divide-y divide-slate-100">
                    {rows.map((r) => (
                      <tr key={r.month} className="text-right tabular-nums">
                        <td className="py-1 text-left">{r.month.slice(0, 7)}</td><td>{formatMoney(r.income_actual, c)}</td><td>{formatMoney(r.expense_actual, c)}</td>
                        <td>{formatMoney(r.income_expected, c)}</td><td>{formatMoney(r.expense_expected, c)}</td>
                        <td className="font-medium">{formatMoney(subMoney(sumMoney([r.income_actual, r.income_expected]), sumMoney([r.expense_actual, r.expense_expected])), c)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          </Card>
        );
      })}
    </>
  );
}
