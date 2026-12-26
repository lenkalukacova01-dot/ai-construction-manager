"use client";
import { useActionState, useEffect, useRef, useState } from "react";
import { askQuestion, invoiceFromAnalysis, saveAiSettings, startConversation, testAiProvider } from "@/app/(app)/ai-actions";
import type { AiPoMatch, AiSettings } from "@/lib/types-ai";
import { Field, Input, Select, Textarea } from "./ui";
import { SubmitButton } from "./submit-button";
import { FormMessage } from "./form-message";

export function AiSettingsForm({ orgId, settings }: { orgId: string; settings: AiSettings }) {
  const [state, action] = useActionState(saveAiSettings, undefined);
  const [provider, setProvider] = useState(settings.provider);
  const p = settings.providers.find((x) => x.code === provider)!;
  return (
    <form action={action} className="flex flex-col gap-4">
      <input type="hidden" name="org_id" value={orgId} />
      <input type="hidden" name="version" value={settings.version} />
      <FormMessage state={state} />
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-medium text-slate-700">Poskytovateľ</legend>
        {settings.providers.map((x) => (
          <label key={x.code} className={`flex items-start gap-3 rounded-lg p-3 text-sm ring-1 ${provider === x.code ? "bg-accent-50 ring-accent-600" : "ring-slate-200"} ${x.configured ? "cursor-pointer" : "opacity-60"}`}>
            <input type="radio" name="provider" value={x.code} checked={provider === x.code} disabled={!x.configured}
              onChange={() => setProvider(x.code)} className="mt-1 h-4 w-4" />
            <span className="flex-1">
              <span className="font-medium text-slate-900">{x.label}</span>
              {!x.configured && <span className="ml-2 text-xs text-warn-600">{x.code === "ollama" ? "chýba adresa servera" : "chýba kľúč na serveri"}</span>}
              {x.external ? <span className="ml-2 text-xs text-slate-500">externá služba</span> : <span className="ml-2 text-xs text-ok-600">údaje neopustia server</span>}
              <br /><span className="text-slate-500">{x.note}</span>
            </span>
          </label>
        ))}
      </fieldset>
      {provider !== "mock" && (
        <Field label="Model" name="model" hint={`Prázdne = predvolený (${p.default_model ?? "—"}). Názov modelu nájdete v dokumentácii poskytovateľa.`}>
          <Input name="model" maxLength={100} defaultValue={provider === settings.provider ? settings.model ?? "" : ""} placeholder={p.default_model ?? ""} />
        </Field>
      )}
      {p.external && (
        <label className="flex items-start gap-3 rounded-lg bg-amber-50 p-3 text-sm ring-1 ring-amber-200">
          <input type="checkbox" name="allow_external" defaultChecked={settings.allow_external && settings.provider === provider} className="mt-1 h-4 w-4" required />
          <span>Súhlasím, že otázky používateľov a údaje potrebné na odpoveď (ktoré daný používateľ smie vidieť) sa odošlú
            poskytovateľovi <strong>{p.label}</strong>. Mzdy, sadzby, dôvody neprítomnosti a údaje o zraneniach sa neodosielajú.</span>
        </label>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Mesačný limit otázok firmy" name="monthly_limit" hint="Iba pre skutočných poskytovateľov">
          <Input name="monthly_limit" type="number" min={0} max={1000000} required defaultValue={settings.monthly_limit} />
        </Field>
        <Field label="Limit otázok na používateľa za hodinu" name="user_hourly_limit">
          <Input name="user_hourly_limit" type="number" min={1} max={10000} required defaultValue={settings.user_hourly_limit} />
        </Field>
      </div>
      <label className="flex items-center gap-3 text-sm">
        <input type="checkbox" name="enabled" defaultChecked={settings.enabled} className="h-4 w-4" />AI asistent je vo firme zapnutý
      </label>
      <SubmitButton className="self-start">Uložiť nastavenie</SubmitButton>
    </form>
  );
}

export function TestProviderButton({ orgId }: { orgId: string }) {
  const [state, action] = useActionState(testAiProvider, undefined);
  return (
    <form action={action} className="flex flex-col gap-2">
      <input type="hidden" name="org_id" value={orgId} />
      <FormMessage state={state} />
      <SubmitButton variant="secondary" pendingText="Overujem…" className="self-start">Overiť spojenie</SubmitButton>
    </form>
  );
}

export function NewConversationForm({ orgId, agent, projects }: { orgId: string; agent: string; projects: { id: string; label: string }[] }) {
  const [state, action] = useActionState(startConversation, undefined);
  return (
    <form action={action} className="mt-3 flex flex-col gap-2">
      <input type="hidden" name="org_id" value={orgId} />
      <input type="hidden" name="agent" value={agent} />
      <FormMessage state={state} />
      {projects.length > 0 && (
        <Select name="project_id" defaultValue="" aria-label="Stavba">
          <option value="">Všetky moje stavby</option>
          {projects.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
        </Select>
      )}
      <SubmitButton variant="secondary" pendingText="Otváram…">Začať</SubmitButton>
    </form>
  );
}

export function AskForm({ conversationId, examples }: { conversationId: string; examples: string[] }) {
  const [state, action] = useActionState(askQuestion, undefined);
  const ref = useRef<HTMLFormElement>(null);
  const area = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { if (state?.ok) ref.current?.reset(); }, [state]);
  return (
    <form ref={ref} action={action} className="flex flex-col gap-2">
      <input type="hidden" name="conversation_id" value={conversationId} />
      <FormMessage state={state?.ok ? undefined : state} />
      <Textarea ref={area} name="question" rows={3} required minLength={2} maxLength={2000} placeholder="Napíšte otázku…" aria-label="Otázka"
        onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) e.currentTarget.form?.requestSubmit(); }} />
      <div className="flex flex-wrap items-center gap-2">
        <SubmitButton pendingText="Premýšľam…">Odoslať</SubmitButton>
        {examples.map((x) => (
          <button key={x} type="button" className="rounded-full bg-slate-100 px-3 py-1 text-xs text-slate-700 hover:bg-slate-200"
            onClick={() => { if (area.current) { area.current.value = x; area.current.focus(); } }}>{x}</button>
        ))}
      </div>
    </form>
  );
}

export function InvoiceFromPdfForm({ fields, orders }: { fields: Record<string, string>; orders: AiPoMatch[] }) {
  const [state, action] = useActionState(invoiceFromAnalysis, undefined);
  return (
    <form action={action} className="flex flex-col gap-3">
      {Object.entries(fields).map(([k, v]) => <input key={k} type="hidden" name={k} value={v} />)}
      <FormMessage state={state} />
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Objednávka" name="purchase_order_id">
          <Select name="purchase_order_id" defaultValue={orders[0]?.reference_match || orders[0]?.diff_net === "0.00" ? orders[0].id : ""}>
            <option value="">— bez objednávky —</option>
            {orders.map((o) => <option key={o.id} value={o.id}>{o.number ?? o.title} · {o.total_net} bez DPH{o.reference_match ? " · uvedená na faktúre" : ""}</option>)}
          </Select>
        </Field>
        <Field label="Režim DPH" name="vat_mode" hint="Prázdne = podľa súm na faktúre">
          <Select name="vat_mode" defaultValue="">
            <option value="">automaticky</option>
            <option value="standard">štandardný</option>
            <option value="reverse_charge">prenesenie daňovej povinnosti</option>
            <option value="exempt">oslobodené</option>
          </Select>
        </Field>
        <Field label="Sadzba DPH" name="vat_rate" hint="Iba ak ju nemožno určiť zo súm">
          <Select name="vat_rate" defaultValue="">
            <option value="">automaticky</option>
            {["23", "19", "5", "0"].map((r) => <option key={r} value={r}>{r} %</option>)}
          </Select>
        </Field>
      </div>
      <SubmitButton className="self-start" pendingText="Vytváram…">Vytvoriť návrh faktúry</SubmitButton>
    </form>
  );
}
