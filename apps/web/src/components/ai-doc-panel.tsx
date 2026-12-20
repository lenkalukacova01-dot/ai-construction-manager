import Link from "next/link";
import { decideFinding, runDocAnalysis } from "@/app/(app)/ai-actions";
import { formatDate, formatDateTime, formatMoney, formatNumber } from "@/lib/i18n";
import { ANALYSIS_METHOD_LABEL, type AiCheck, type AiFinding, type DocAnalysis } from "@/lib/types-ai";
import { ActionButton } from "./action-button";
import { InvoiceFromPdfForm } from "./ai-forms";
import { Alert, Badge, Card } from "./ui";

const CHECK_TONE: Record<AiCheck["status"], "ok" | "warn" | "crit" | "neutral"> = { ok: "ok", warn: "warn", fail: "crit", unknown: "neutral" };
const CHECK_TEXT: Record<AiCheck["status"], string> = { ok: "v poriadku", warn: "pozor", fail: "chyba", unknown: "neoverené" };
const STATUS_TEXT: Record<AiFinding["status"], [string, "info" | "ok" | "neutral"]> = {
  proposed: ["návrh AI", "info"], confirmed: ["potvrdené", "ok"], rejected: ["zamietnuté", "neutral"],
};

function lineText(value: string): string {
  try {
    const l = JSON.parse(value) as { description: string; quantity: string; unit: string; unit_price: string; vat_rate: number | null; net: string };
    return `${l.description} · ${formatNumber(l.quantity)} ${l.unit} × ${formatMoney(l.unit_price)} = ${formatMoney(l.net)}${l.vat_rate !== null ? ` (DPH ${l.vat_rate} %)` : ""}`;
  } catch {
    return value;
  }
}

function displayValue(f: AiFinding): string {
  if (f.category === "invoice.line") return lineText(f.value);
  if (f.category.endsWith("_date")) return formatDate(f.value);
  if (f.category.startsWith("invoice.total_")) return formatMoney(f.value);
  return f.value;
}

function FindingRow({ f, fields, canDecide }: { f: AiFinding; fields: Record<string, string>; canDecide: boolean }) {
  const conf = f.confidence === null ? null : Math.round(Number(f.confidence) * 100);
  return (
    <li className={`flex flex-col gap-2 py-3 text-sm sm:flex-row sm:items-start sm:justify-between ${f.status === "rejected" ? "opacity-60" : ""}`}>
      <div className="min-w-0 flex-1">
        <p className="flex flex-wrap items-center gap-2">
          <span className="text-slate-500">{f.label}:</span>
          <span className={`font-semibold text-slate-900 ${f.status === "rejected" ? "line-through" : ""}`}>{displayValue(f)}</span>
          <Badge tone={STATUS_TEXT[f.status][1]}>{STATUS_TEXT[f.status][0]}</Badge>
        </p>
        <p className="mt-1 flex flex-wrap gap-x-3 text-xs text-slate-500">
          {f.page !== null && <span>strana {f.page}</span>}
          {conf !== null && <span className={conf < 50 ? "text-warn-600" : ""}>spoľahlivosť {conf} %</span>}
          <span className={f.source_verified ? "text-ok-600" : "text-warn-600"}>{f.source_verified ? "zdroj overený v texte" : "zdroj neoverený – skontrolujte v PDF"}</span>
          {f.decided_by_name && f.decided_at && <span>{f.status === "confirmed" ? "potvrdil" : "zamietol"} {f.decided_by_name}, {formatDateTime(f.decided_at)}</span>}
        </p>
        {f.excerpt && <p className="mt-1 rounded bg-slate-50 px-2 py-1 text-xs italic text-slate-600">„{f.excerpt}“</p>}
      </div>
      {canDecide && (
        <div className="flex shrink-0 gap-2">
          {f.status !== "confirmed" && <ActionButton action={decideFinding} fields={{ ...fields, finding_id: f.id, status: "confirmed" }} pendingText="…">Potvrdiť</ActionButton>}
          {f.status !== "rejected" && <ActionButton action={decideFinding} variant="ghost" fields={{ ...fields, finding_id: f.id, status: "rejected" }} pendingText="…">Zamietnuť</ActionButton>}
          {f.status !== "proposed" && <ActionButton action={decideFinding} variant="ghost" fields={{ ...fields, finding_id: f.id, status: "proposed" }} pendingText="…">Vrátiť</ActionButton>}
        </div>
      )}
    </li>
  );
}

export function AiDocPanel({ projectId, documentId, analyses, canRun, canInvoice, isInvoiceDoc }: {
  projectId: string; documentId: string; analyses: DocAnalysis[]; canRun: boolean; canInvoice: boolean; isInvoiceDoc: boolean;
}) {
  const fields = { project_id: projectId, document_id: documentId };
  const a = analyses[0];
  const kinds: ["technical" | "invoice", string][] = isInvoiceDoc
    ? [["invoice", "Prečítať faktúru"], ["technical", "Prečítať ako technickú dokumentáciu"]]
    : [["technical", "Prečítať technické údaje"], ["invoice", "Prečítať ako faktúru"]];
  return (
    <Card title="AI čítanie dokumentu" className="xl:col-span-3">
      <div className="flex flex-col gap-4">
        {canRun && (
          <div className="flex flex-wrap gap-2">
            {kinds.map(([k, label], i) => (
              <ActionButton key={k} action={runDocAnalysis} variant={i === 0 ? "primary" : "secondary"} pendingText="Čítam PDF…"
                fields={{ ...fields, kind: k }}>{label}</ActionButton>
            ))}
          </div>
        )}
        {!a && <p className="text-sm text-slate-500">Dokument zatiaľ nebol prečítaný. AI navrhne profesiu a technické parametre, pri faktúre údaje hlavičky – vždy so stranou a úryvkom zdroja.</p>}
        {a && (
          <>
            <div className="flex flex-wrap items-center gap-2 text-sm text-slate-600">
              <Badge tone="info">{a.kind === "invoice" ? "faktúra" : "technická dokumentácia"}</Badge>
              <span>verzia {a.version_no} · {ANALYSIS_METHOD_LABEL[a.method]}{a.model ? ` (${a.model})` : ""} · {a.page_count ?? "?"} strán · {a.created_by_name ?? "používateľ"}, {formatDateTime(a.created_at)}</span>
            </div>
            {a.status === "error" && <Alert>{a.message ?? "PDF sa nepodarilo prečítať."}</Alert>}
            {a.status === "no_text" && <Alert tone="warn">{a.message}</Alert>}
            {a.status === "ok" && a.message && <Alert tone="info">{a.message}</Alert>}
            {a.summary && <p className="text-sm text-slate-800">{a.summary}</p>}

            {a.checks && (
              <div>
                <h3 className="mb-2 text-sm font-semibold text-slate-900">Kontroly faktúry</h3>
                <ul className="grid gap-2 sm:grid-cols-2">
                  {a.checks.map((c) => (
                    <li key={c.code} className="flex items-start gap-2 rounded-lg bg-slate-50 p-2 text-sm">
                      <span className="shrink-0 whitespace-nowrap"><Badge tone={CHECK_TONE[c.status]}>{CHECK_TEXT[c.status]}</Badge></span>
                      <span><span className="font-medium">{c.label}:</span> {c.detail}
                        {c.link_id && c.code === "duplicate" && <> <Link className="text-accent-700 underline" href={`/invoices/${c.link_id}`}>otvoriť faktúru</Link></>}
                        {c.link_id && c.code === "po" && <> <Link className="text-accent-700 underline" href={`/orders/${c.link_id}`}>otvoriť objednávku</Link></>}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {a.findings.length > 0 && (
              <div>
                <h3 className="text-sm font-semibold text-slate-900">Vyťažené údaje ({a.findings.filter((f) => f.status === "confirmed").length} z {a.findings.length} potvrdených)</h3>
                <ul className="divide-y divide-slate-100">
                  {a.findings.map((f) => <FindingRow key={f.id} f={f} fields={fields} canDecide={a.can_decide} />)}
                </ul>
              </div>
            )}

            {a.kind === "invoice" && a.status === "ok" && canInvoice && (
              <div className="rounded-lg border border-slate-200 p-4">
                <h3 className="mb-1 text-sm font-semibold text-slate-900">Vytvoriť návrh faktúry z PDF</h3>
                <p className="mb-3 text-xs text-slate-500">Použijú sa iba potvrdené údaje (dodávateľ, číslo, dátumy, základ dane) a potvrdené riadky – ich súčet musí sedieť so základom. Bez potvrdených riadkov vznikne jeden riadok za základ dane. Faktúra vznikne ako návrh, schválenie zostáva na vás.</p>
                <InvoiceFromPdfForm fields={{ ...fields, analysis_id: a.id }} orders={a.purchase_orders ?? []} />
              </div>
            )}
          </>
        )}
        {analyses.length > 1 && (
          <p className="text-xs text-slate-500">Predchádzajúce čítania: {analyses.slice(1).map((x) => `${formatDateTime(x.created_at)} (${x.kind === "invoice" ? "faktúra" : "technické"}, v{x.version_no})`).join(" · ")}</p>
        )}
        <p className="text-xs text-slate-500">Návrhy AI nie sú potvrdené technické údaje, kým ich nepotvrdí oprávnený človek. AI nikdy nepotvrdzuje statickú bezpečnosť ani zákonnú zhodu konštrukcie.</p>
      </div>
    </Card>
  );
}
