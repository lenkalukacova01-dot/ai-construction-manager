"use client";
import { useActionState, useEffect, useState, useTransition } from "react";
import { issueMissingPins, revealAllPins, revealPin, sharePin } from "@/app/(app)/panel-actions";
import { formatDate, formatDateTime } from "@/lib/i18n";
import type { PinRow } from "@/lib/types-panel";
import { ActionButton } from "./action-button";
import { FormMessage } from "./form-message";
import { PinButton } from "./panel-forms";
import { Alert, Badge, Button, Field, Input } from "./ui";

const HIDE_AFTER = 60_000;
const linkClass = "inline-flex min-h-11 items-center justify-center rounded-lg border border-slate-300 bg-surface px-4 text-sm font-semibold hover:bg-slate-50";

/** Predvyplnená správa s PIN kódom. Odosiela ju človek zo svojho telefónu alebo pošty, aplikácia ju iba pripraví. */
function Share({ p, channel, close }: { p: PinRow; channel: "sms" | "email"; close: () => void }) {
  const [state, action, pending] = useActionState(sharePin, undefined);
  const sms = channel === "sms", name = `to-${p.employee_id}`;
  return (
    <div className="flex basis-full flex-col gap-3 rounded-lg border border-slate-200 bg-slate-50 p-4">
      {!state?.share ? (
        <form action={action} className="flex flex-col gap-3 sm:max-w-sm">
          <input type="hidden" name="employee_id" value={p.employee_id} /><input type="hidden" name="channel" value={channel} />
          <Field label={sms ? "Telefón zamestnanca" : "E-mail zamestnanca"} name={name} hint="Nový kontakt sa uloží do karty zamestnanca.">
            <Input id={name} name="to" type={sms ? "tel" : "email"} required minLength={5} maxLength={sms ? 30 : 254} defaultValue={(sms ? p.phone : p.email) ?? ""} placeholder={sms ? "0905 123 456" : undefined} /></Field>
          <FormMessage state={state} />
          <div className="flex gap-2"><Button disabled={pending}>{pending ? "Pripravujem…" : sms ? "Pripraviť SMS" : "Pripraviť e-mail"}</Button><Button type="button" variant="ghost" onClick={close}>Zrušiť</Button></div>
        </form>
      ) : <>
        <p className="text-sm text-slate-600">Komu: <b className="text-slate-900">{state.share.to}</b></p>
        <p className="whitespace-pre-line rounded-lg border border-slate-200 bg-surface p-3 text-sm">{state.share.text}</p>
        <div className="flex flex-wrap items-center gap-4">
          <a className="inline-flex min-h-11 items-center rounded-lg bg-accent-600 px-4 text-sm font-semibold text-on-accent hover:bg-accent-500" href={state.share.link}>{sms ? "Otvoriť SMS" : "Otvoriť e-mail"}</a>
          <Button type="button" variant="ghost" onClick={close}>Hotovo</Button>
        </div>
        {state.share.qr && <div className="hidden items-center gap-4 sm:flex">
          {/* eslint-disable-next-line @next/next/no-img-element -- obrázok je priamo v odpovedi */}
          <img src={state.share.qr} alt="QR kód s pripravenou SMS" className="h-44 w-44 rounded-lg bg-white" />
          <p className="max-w-xs text-sm text-slate-600">Ste pri počítači? Naskenujte kód fotoaparátom firemného mobilu. Otvorí sa pripravená SMS, stačí ju odoslať.</p></div>}
      </>}
    </div>
  );
}

export function PinList({ orgId, pins, owner, now }: { orgId: string; pins: PinRow[]; owner: boolean; now: number }) {
  const [shown, setShown] = useState<Record<string, string>>({});
  const [error, setError] = useState<string>();
  const [share, setShare] = useState<{ id: string; channel: "sms" | "email" }>();
  const [pending, start] = useTransition();
  const visible = Object.keys(shown).length > 0;
  useEffect(() => { if (!visible) return; const t = window.setTimeout(() => setShown({}), HIDE_AFTER); return () => clearTimeout(t); }, [shown, visible]);
  const reveal = (call: () => ReturnType<typeof revealPin>) => start(async () => {
    const r = await call();
    setError(r.message);
    setShown(Object.fromEntries((r.data ?? []).map((x) => [x.employee_id, x.pin])));
  });
  const missing = pins.filter((p) => !p.set_at).length;
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start gap-2">
        {owner && <Button type="button" variant="secondary" disabled={pending} onClick={() => (visible ? setShown({}) : reveal(() => revealAllPins(orgId)))}>{pending ? "Pracujem…" : visible ? "Skryť PIN kódy" : "Zobraziť všetky PIN kódy"}</Button>}
        {missing > 0 && <ActionButton action={issueMissingPins} fields={{ org_id: orgId }} confirm={`Vydať PIN zamestnancom, ktorí ho nemajú (${missing})?`}>{`Vydať PIN všetkým bez kódu (${missing})`}</ActionButton>}
        {owner && missing < pins.length && (["pdf", "xlsx"] as const).map((f) => (
          <a key={f} className={linkClass} href={`/attendance/pins/export?format=${f}`} onClick={(e) => { if (!window.confirm("Súbor bude obsahovať čitateľné PIN kódy všetkých zamestnancov. Stiahnuť?")) e.preventDefault(); }}>
            {f === "pdf" ? "Export PDF" : "Export Excel"}</a>))}
      </div>
      {error && <Alert tone="crit">{error}</Alert>}
      <ul className="divide-y divide-slate-100 border-t border-slate-100">
        {pins.map((p) => (
          <li key={p.employee_id} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3 text-sm">
            <div className="min-w-0 flex-1 basis-52"><span className="block font-semibold text-slate-900">{p.employee_name}</span>
              <span className="block text-xs text-slate-500">{[p.position, p.projects].filter(Boolean).join(" · ") || "Bez pridelenej stavby"}</span></div>
            <div className="basis-44">
              {!p.set_at ? <Badge tone="warn">Nemá PIN</Badge> : <>
                {owner && <span className="block text-lg font-bold tracking-widest tabular-nums text-slate-900" aria-label={`PIN ${p.employee_name}`}>{shown[p.employee_id] ?? "••••"}</span>}
                {p.locked_until && Date.parse(p.locked_until) > now ? <Badge tone="crit">Zablokovaný do {formatDateTime(p.locked_until)}</Badge>
                  : <span className="block text-xs text-slate-500">{p.changed_by_employee ? "vlastný" : "vydaný"} {formatDate(p.set_at)}</span>}
                {p.shared_at && <span className="block text-xs text-ok-600">{p.shared_via === "sms" ? "SMS pripravená" : "E-mail pripravený"} {formatDate(p.shared_at)}</span>}</>}
            </div>
            <div className="flex flex-wrap items-start gap-2">
              {owner && p.set_at && <>
                <Button type="button" variant="ghost" disabled={pending} aria-label={`${shown[p.employee_id] ? "Skryť" : "Zobraziť"} PIN ${p.employee_name}`}
                  onClick={() => (shown[p.employee_id] ? setShown({}) : reveal(() => revealPin(p.employee_id)))}>{shown[p.employee_id] ? "Skryť" : "Zobraziť"}</Button>
                <Button type="button" variant="secondary" aria-label={`Poslať SMS ${p.employee_name}`} onClick={() => setShare({ id: p.employee_id, channel: "sms" })}>SMS</Button>
                <Button type="button" variant="secondary" aria-label={`Poslať e-mail ${p.employee_name}`} onClick={() => setShare({ id: p.employee_id, channel: "email" })}>E-mail</Button></>}
              <PinButton employeeId={p.employee_id} has={!!p.set_at} />
            </div>
            {share?.id === p.employee_id && <Share key={`${share.channel}-${p.set_at}`} p={p} channel={share.channel} close={() => setShare(undefined)} />}
          </li>
        ))}
      </ul>
    </div>
  );
}
