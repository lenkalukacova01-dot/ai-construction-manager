"use client";
import Link from "next/link";
import { useActionState, useState, useTransition } from "react";
import { formatDate, formatMoney } from "@/lib/i18n";
import { MATCH_LABEL, MATCH_TONE, type ImportResult, type Statement, type StatementRow } from "@/lib/types-links";
import { FormMessage } from "@/components/form-message";
import { SubmitButton } from "@/components/submit-button";
import { Alert, Badge, Button, Card, Field, Input, Select, cx } from "@/components/ui";
import { readStatement, savePayments } from "../../links-actions";

const label = (c: StatementRow["candidates"][number], cur: string) =>
  `${c.number ?? "bez čísla"} · ${c.partner_name} · zostáva ${formatMoney(c.remaining, cur)}`;

export function StatementImport() {
  const [state, action] = useActionState(readStatement, undefined);
  return (
    <div className="flex flex-col gap-6">
      <Card title="Nahrať výpis">
        <form action={action} className="flex flex-col gap-3">
          <Field label="Výpis z banky (XML)" name="file" hint="V internet bankingu ho nájdete ako výpis SEPA XML alebo CAMT.053. Najviac 4 MB.">
            <Input name="file" type="file" accept=".xml,text/xml,application/xml" required className="py-2" />
          </Field>
          <SubmitButton className="self-start" pendingText="Čítam výpis…">Načítať výpis</SubmitButton>
          {state && !state.ok && <FormMessage state={state} />}
        </form>
        <p className="mt-3 text-xs text-slate-500">Načítanie nič nezapíše a súbor sa neukladá. Ten istý pohyb sa nedá zapísať dvakrát, preto môžete pokojne nahrať aj prekrývajúce sa výpisy.</p>
      </Card>
      {state?.statement && <Review key={state.statement.rows.map((r) => r.ref + r.state).join()} statement={state.statement} />}
    </div>
  );
}

function Review({ statement: s }: { statement: Statement }) {
  // Vopred sa označí iba istá zhoda podľa variabilného symbolu.
  const [picked, setPicked] = useState<Record<string, string>>(() => Object.fromEntries(
    s.rows.filter((r) => r.state === "ready" || r.state === "partial").map((r) => [r.ref, r.candidates[0].invoice_id])));
  const [result, setResult] = useState<ImportResult>();
  const [failure, setFailure] = useState<string>();
  const [busy, start] = useTransition();
  const [all, setAll] = useState(false);
  const open = s.rows.filter((r) => r.candidates.length > 0);
  const shown = all ? s.rows : open;
  const chosen = s.rows.filter((r) => picked[r.ref]);
  const errors = new Map(result?.errors.map((e) => [e.ref, e.message]));
  const count = chosen.length;

  const save = () => start(async () => {
    setFailure(undefined);
    const res = await savePayments(chosen.map((r) => ({
      ref: r.ref, invoice_id: picked[r.ref], paid_on: r.booked_on, amount: r.amount, note: ["Z výpisu", r.partner, r.text].filter(Boolean).join(" · ").slice(0, 500),
    })));
    if (res.result) setResult(res.result);
    else setFailure(res.message ?? "Úhrady sa nepodarilo zapísať.");
  });

  return (
    <Card title={`Pohyby (${s.rows.length})`} actions={s.rows.length > open.length && (
      <button type="button" className="text-sm font-semibold text-accent-700" onClick={() => setAll(!all)}>{all ? "Iba s faktúrou" : "Zobraziť všetky"}</button>)}>
      {s.own_account === false && <div className="mb-4"><Alert tone="warn">Výpis je z účtu {s.ibans.join(", ") || "bez čísla"}, ktorý sa nezhoduje s účtom vo firemných údajoch. Skontrolujte, či je to výpis vašej firmy.</Alert></div>}
      {result && (
        <div className="mb-4"><Alert tone={result.errors.length ? "warn" : "ok"}>
          Zapísané úhrady: {result.saved}.{result.errors.length > 0 && ` Nezapísané: ${result.errors.length}, dôvod je pri riadku.`}
        </Alert></div>
      )}
      {failure && <div className="mb-4"><Alert tone="crit">{failure}</Alert></div>}
      {shown.length === 0 ? <p className="text-sm text-slate-500">K žiadnemu pohybu sa nenašla otvorená faktúra.</p> : (
        <ul className="divide-y divide-slate-100 text-sm">
          {shown.map((r) => {
            const done = result && picked[r.ref] && !errors.has(r.ref);
            return (
              <li key={r.ref} className="flex flex-col gap-2 py-3 lg:flex-row lg:items-center lg:gap-4">
                <div className="flex min-w-0 flex-1 items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="font-medium break-words">{r.partner ?? (r.text || "Pohyb bez názvu")}</p>
                    <p className="text-xs break-words text-slate-500">{[formatDate(r.booked_on), r.vs && `VS ${r.vs}`, r.partner && r.text].filter(Boolean).join(" · ")}</p>
                  </div>
                  <span className={cx("font-semibold whitespace-nowrap tabular-nums", r.incoming ? "text-ok-600" : "text-slate-800")}>{r.incoming ? "+" : "−"}{formatMoney(r.amount, r.currency)}</span>
                </div>
                <div className="flex flex-col gap-1 lg:w-[26rem]">
                  <div><Badge tone={done ? "ok" : MATCH_TONE[r.state]}>{done ? "Zapísané" : MATCH_LABEL[r.state]}</Badge></div>
                  {r.state === "over" ? (
                    <p className="text-xs text-slate-600">{label(r.candidates[0], r.currency)}. <Link className="text-accent-700 underline" href={`/invoices/${r.candidates[0].invoice_id}`}>Otvoriť faktúru</Link></p>
                  ) : r.candidates.length > 0 && !done && (
                    <Select aria-label={`Faktúra k pohybu ${r.partner ?? r.text}`} value={picked[r.ref] ?? ""} disabled={busy || !!result}
                      onChange={(e) => setPicked({ ...picked, [r.ref]: e.target.value })}>
                      <option value="">Nezapisovať</option>
                      {r.candidates.map((c) => <option key={c.invoice_id} value={c.invoice_id}>{label(c, r.currency)}</option>)}
                    </Select>
                  )}
                  {errors.has(r.ref) && <p className="text-xs font-semibold text-crit-600">{errors.get(r.ref)}</p>}
                </div>
              </li>
            );
          })}
        </ul>
      )}
      {!result && open.length > 0 && (
        <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-slate-100 pt-4">
          <Button type="button" onClick={save} disabled={busy || count === 0}>{busy ? "Zapisujem…" : `Zapísať vybrané úhrady (${count})`}</Button>
          <span className="text-xs text-slate-500">Jednotlivú úhradu môžete neskôr zrušiť v detaile faktúry.</span>
        </div>
      )}
    </Card>
  );
}
