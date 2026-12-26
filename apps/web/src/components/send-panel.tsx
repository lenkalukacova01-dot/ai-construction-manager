"use client";
import { startTransition, useActionState, useEffect, useState, type FormEvent } from "react";
import { Send } from "lucide-react";
import { loadSend, sendOut } from "@/app/(app)/send-actions";
import { formatDate, formatDateTime } from "@/lib/i18n";
import { CHANNEL_LABEL, type DocResponse, type SendChannel, type SendKind, type SendOptions, type Sent } from "@/lib/types-outbound";
import { FormMessage } from "./form-message";
import { Alert, Badge, Button, Field, Input, Select, Textarea, cx } from "./ui";

const CHANNELS: [SendChannel, string][] = [["email", "E-mail"], ["sms", "SMS"], ["whatsapp", "WhatsApp"], ["link", "Iba odkaz"]];
const OPEN_LABEL: Record<SendChannel, string> = { email: "Otvoriť e-mail", sms: "Otvoriť SMS", whatsapp: "Otvoriť WhatsApp", link: "" };

/** Tlačidlo Poslať: jeden formulár pre faktúru, objednávku, pozvánku aj denník. Token treba iba pri odkazoch vytvorených práve teraz. */
export function SendPanel({ kind, subjectId, token, period, options, openLabel = "Poslať" }: {
  kind: SendKind; subjectId: string; token?: string; period?: string; options?: SendOptions | null; openLabel?: string;
}) {
  const [open, setOpen] = useState(false);
  const [loaded, setLoaded] = useState<SendOptions | null | undefined>(options);
  useEffect(() => {
    if (!open || options || loaded !== undefined) return;
    let live = true;
    loadSend(kind, subjectId, period).then((o) => { if (live) setLoaded(o); });
    return () => { live = false; };
  }, [open, options, loaded, kind, subjectId, period]);
  const o = options ?? loaded;
  if (!open) return <Button type="button" onClick={() => setOpen(true)}><Send size={16} aria-hidden />{openLabel}</Button>;
  if (o === undefined) return <p className="text-sm text-slate-500">Pripravujem…</p>;
  if (o === null) return <Alert>Odoslanie sa nepodarilo pripraviť. Obnovte stránku a skúste to znova.</Alert>;
  return <SendForm kind={kind} subjectId={subjectId} token={token} period={period} o={o} close={() => setOpen(false)} />;
}

function SendForm({ kind, subjectId, token, period, o, close }: { kind: SendKind; subjectId: string; token?: string; period?: string; o: SendOptions; close: () => void }) {
  const [state, action, pending] = useActionState(sendOut, undefined);
  const [channel, setChannel] = useState<SendChannel>("email");
  const email = channel === "email", phone = channel === "sms" || channel === "whatsapp";
  const list = o.recipients.filter((r) => (email ? r.email : r.phone));
  const [pick, setPick] = useState<Record<string, string>>({});
  const chosen = list.length === 0 ? "new" : pick[email ? "email" : "phone"] ?? "0";
  const r = chosen === "new" ? undefined : list[Number(chosen)];
  const [done, setDone] = useState<typeof state>();
  const [copied, setCopied] = useState(false);
  const result = state?.ok && state !== done ? state.result : undefined;

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    startTransition(() => action(fd));
  }
  const copy = async (url: string) => { await navigator.clipboard.writeText(url).then(() => setCopied(true), () => setCopied(false)); };

  if (result) {
    const via = (state?.channel ?? "link") as SendChannel;
    return (
      <div className="flex flex-col gap-3">
        {result.status === "queued" ? <Alert tone="ok">E-mail pre {result.to} odchádza z firemnej pošty.</Alert> : result.link ? <>
          <p className="text-sm text-slate-600">Správa pre <b className="text-slate-900">{result.to}</b> je pripravená. Otvorte ju a odošlite.</p>
          <a className="inline-flex min-h-11 items-center justify-center rounded-lg bg-accent-600 px-4 text-sm font-semibold text-on-accent hover:bg-accent-500" href={result.link}
            {...(via === "whatsapp" ? { target: "_blank", rel: "noreferrer" } : {})}>{OPEN_LABEL[via]}</a>
          {result.qr && <div className="hidden items-center gap-4 sm:flex">
            {/* eslint-disable-next-line @next/next/no-img-element -- obrázok je priamo v odpovedi */}
            <img src={result.qr} alt="QR kód s pripravenou SMS" className="h-40 w-40 rounded-lg bg-white" />
            <p className="text-sm text-slate-600">Pri počítači naskenujte kód fotoaparátom firemného mobilu a SMS odošlite z neho.</p></div>}
        </> : <p className="text-sm text-slate-600">Odkaz je pripravený. Skopírujte ho a vložte do správy.</p>}
        {result.url && <div className="flex gap-2">
          <Input readOnly aria-label="Odkaz" value={result.url} onFocus={(e) => e.currentTarget.select()} />
          <Button type="button" variant="secondary" onClick={() => copy(result.url)}>{copied ? "Skopírované" : "Kopírovať"}</Button>
        </div>}
        <div className="flex gap-2"><Button type="button" variant="secondary" onClick={() => { setDone(state); setCopied(false); }}>Poslať ďalšiemu</Button><Button type="button" variant="ghost" onClick={close}>Hotovo</Button></div>
      </div>
    );
  }
  const f = `send-${subjectId}`;
  return (
    <form onSubmit={submit} className="flex flex-col gap-3">
      <input type="hidden" name="kind" value={kind} /><input type="hidden" name="subject_id" value={subjectId} />
      <input type="hidden" name="channel" value={channel} />{token && <input type="hidden" name="token" value={token} />}{period && <input type="hidden" name="period" value={period} />}
      <div role="group" aria-label="Ako poslať" className="flex flex-wrap gap-1">
        {CHANNELS.filter(([c]) => o.has_link || c !== "link").map(([c, label]) => (
          <button key={c} type="button" aria-pressed={channel === c} onClick={() => setChannel(c)}
            className={cx("min-h-10 rounded-full px-3 text-sm", channel === c ? "bg-accent-600 font-semibold text-on-accent" : "bg-slate-100 text-slate-700 hover:bg-slate-200")}>{label}</button>
        ))}
      </div>
      <FormMessage state={state?.ok === false ? state : undefined} />
      {channel !== "link" && <>
        {list.length > 0 && (
          <Field label="Komu" name={`${f}-pick`}>
            <Select id={`${f}-pick`} value={chosen} onChange={(e) => setPick({ ...pick, [email ? "email" : "phone"]: e.target.value })}>
              {list.map((x, i) => <option key={i} value={i}>{x.name}{(email ? x.email : x.phone) !== x.name && ` (${email ? x.email : x.phone})`}</option>)}
              <option value="new">Iný príjemca…</option>
            </Select>
          </Field>
        )}
        {r ? <><input type="hidden" name="to" value={(email ? r.email : r.phone) ?? ""} /><input type="hidden" name="name" value={r.name} /></> : <>
          <Field label={email ? "E-mail príjemcu" : "Telefón príjemcu"} name={`${f}-to`} error={state?.errors?.to}>
            <Input key={email ? "e" : "p"} id={`${f}-to`} name="to" type={email ? "email" : "tel"} required minLength={5} maxLength={email ? 254 : 30} placeholder={email ? "meno@firma.sk" : "0905 123 456"} /></Field>
          <Field label="Meno (nepovinné)" name={`${f}-name`}><Input id={`${f}-name`} name="name" maxLength={200} /></Field>
          {o.can_save_contact && <label className="flex items-center gap-2 text-sm"><input type="checkbox" name="save_contact" defaultChecked className="h-4 w-4" />
            {kind === "purchase_order" || kind === "quality_issue" ? "Uložiť do karty dodávateľa" : "Uložiť do kontaktov stavby"}</label>}
        </>}
      </>}
      {email && <Field label="Predmet" name={`${f}-subject`}><Input id={`${f}-subject`} name="subject" defaultValue={o.subject} required maxLength={200} /></Field>}
      {channel === "link" ? <input type="hidden" name="message" value={o.short_message} /> : (
        <Field label="Správa" name={`${f}-msg`} hint={o.has_link ? "Odkaz sa pridá na koniec správy automaticky." : undefined}>
          <Textarea key={phone ? "s" : "l"} id={`${f}-msg`} name="message" required minLength={2} maxLength={phone ? 600 : 5000} rows={phone ? 4 : 9} defaultValue={phone ? o.short_message : o.message} /></Field>
      )}
      {email && !o.company_mail && <p className="text-xs text-slate-500">Firemná pošta ešte nie je zapojená. Správa sa otvorí vo vašom poštovom programe.</p>}
      {email && o.company_mail && o.has_pdf && <p className="text-xs text-slate-500">PDF sa priloží k e-mailu.</p>}
      <div className="flex gap-2">
        <Button disabled={pending} aria-busy={pending}>{pending ? "Pripravujem…" : email && o.company_mail ? "Odoslať e-mail" : channel === "link" ? "Vytvoriť odkaz" : "Pripraviť správu"}</Button>
        <Button type="button" variant="ghost" onClick={close}>Zrušiť</Button>
      </div>
    </form>
  );
}

const RESPONSE_LABEL: Record<DocResponse, string> = { confirmed: "Termín potvrdený", other_date: "Navrhuje termín", approved: "Schválené objednávateľom", rejected: "Zamietnuté objednávateľom", done: "Hlási odstránenie" };
const MAIL: Record<string, [string, "ok" | "crit" | "neutral"]> = { sent: ["odoslané", "ok"], failed: ["neodoslané", "crit"], pending: ["čaká", "neutral"], skipped: ["neodoslané", "crit"] };

export function SendHistory({ items }: { items: Sent[] }) {
  if (items.length === 0) return null;
  return (
    <ul className="mt-4 divide-y divide-slate-100 border-t border-slate-100 text-sm">
      {items.map((s) => {
        const mail = s.email_status ? MAIL[s.email_status] : undefined;
        return (
          <li key={s.id} className="flex flex-col gap-1 py-2">
            <span className="flex flex-wrap items-center gap-2"><span className="font-medium [overflow-wrap:anywhere]">{s.recipient_name || s.recipient || "Odkaz"}</span>
              {mail && <Badge tone={mail[1]}>{mail[0]}</Badge>}{s.opened > 0 && <Badge tone="info">otvorené {s.opened}×</Badge>}</span>
            <span className="text-xs text-slate-500">{CHANNEL_LABEL[s.channel]} · {formatDateTime(s.created_at)}{s.sent_by && ` · ${s.sent_by}`}</span>
            {s.response && <Alert tone={s.response === "rejected" ? "crit" : s.response === "other_date" ? "warn" : "ok"}>
              {RESPONSE_LABEL[s.response]}{s.response_date && <>: <b>{formatDate(s.response_date)}</b></>}{s.signed && ", podpísané"}{s.response_name && ` (${s.response_name})`}{s.response_note && <><br />{s.response_note}</>}</Alert>}
          </li>
        );
      })}
    </ul>
  );
}
