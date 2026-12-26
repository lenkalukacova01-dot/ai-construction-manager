"use client";
import { useActionState, useState } from "react";
import { useRouter } from "next/navigation";
import { addSupplierActivity, addSupplierDocument, createSupplierLink } from "@/app/(app)/portal-actions";
import { formatDate } from "@/lib/i18n";
import { DOC_CATEGORY_LABEL } from "@/lib/types-economy";
import type { SupplierPortal } from "@/lib/types-portal";
import { FormMessage } from "./form-message";
import { SendPanel } from "./send-panel";
import { SubmitButton } from "./submit-button";
import { Button, Field, Input, Select } from "./ui";

type Ids = { projectId: string; supplierId: string };
const Hidden = ({ projectId, supplierId }: Ids) => <><input type="hidden" name="project_id" value={projectId} /><input type="hidden" name="supplier_id" value={supplierId} /></>;

export function SupplierPicker({ projectId, suppliers, value }: { projectId: string; suppliers: SupplierPortal["suppliers"]; value: string }) {
  const router = useRouter();
  const busy = (s: SupplierPortal["suppliers"][number]) => s.links + s.open_issues + s.orders > 0;
  const option = (s: SupplierPortal["suppliers"][number]) => <option key={s.id} value={s.id}>{s.name}{s.trades ? ` (${s.trades})` : ""}</option>;
  const here = suppliers.filter(busy), rest = suppliers.filter((s) => !busy(s));
  return (
    <Field label="Firma" name="supplier">
      <Select name="supplier" value={value} onChange={(e) => router.push(`/projects/${projectId}/portal/suppliers${e.target.value ? `?firma=${e.target.value}` : ""}`)}>
        <option value="">Vyberte firmu</option>
        {here.length > 0 && <optgroup label="Na tejto stavbe">{here.map(option)}</optgroup>}
        {rest.length > 0 && <optgroup label="Ostatné">{rest.map(option)}</optgroup>}
      </Select></Field>
  );
}

export function SupplierDocumentForm({ documents, ...ids }: Ids & { documents: SupplierPortal["more_documents"] }) {
  const [state, action] = useActionState(addSupplierDocument, undefined);
  if (documents.length === 0) return <p className="text-sm text-slate-500">Ďalšie dokumenty na výber nie sú.</p>;
  return (
    <form action={action} className="flex flex-col gap-3">
      <Hidden {...ids} />
      <Field label="Pridať dokument" name="document_id">
        <Select name="document_id">{documents.map((d) => <option key={d.id} value={d.id}>{DOC_CATEGORY_LABEL[d.category]}: {d.title}</option>)}</Select></Field>
      <div><SubmitButton variant="secondary" pendingText="Pridávam…">Pridať</SubmitButton></div>
      {state && !state.ok && <FormMessage state={state} />}
    </form>
  );
}

export function SupplierActivityForm({ activities, ...ids }: Ids & { activities: SupplierPortal["more_activities"] }) {
  const [state, action] = useActionState(addSupplierActivity, undefined);
  if (activities.length === 0) return <p className="text-sm text-slate-500">V harmonograme nie sú ďalšie nedokončené činnosti.</p>;
  return (
    <form action={action} className="flex flex-col gap-3">
      <Hidden {...ids} />
      <Field label="Pridať činnosť" name="activity_id">
        <Select name="activity_id">{activities.map((a) => <option key={a.id} value={a.id}>{a.name}, {formatDate(a.start_date)} – {formatDate(a.end_date)}</option>)}</Select></Field>
      <div><SubmitButton variant="secondary" pendingText="Pridávam…">Pridať</SubmitButton></div>
      {state && !state.ok && <FormMessage state={state} />}
    </form>
  );
}

export function SupplierLinkForm({ canShowOrders, ...ids }: Ids & { canShowOrders: boolean }) {
  const [state, action] = useActionState(createSupplierLink, undefined);
  const [copied, setCopied] = useState<string>();
  const url = state?.token && typeof window !== "undefined" ? `${window.location.origin}/share/supplier/${state.token}` : null;
  return (
    <div className="flex flex-col gap-4">
      {url && state?.linkId && (
        <div className="flex flex-col gap-3 rounded-lg border border-accent-600 bg-accent-50 p-3">
          <FormMessage state={state} />
          <div className="flex gap-2">
            <Input readOnly aria-label="Odkaz pre firmu" value={url} onFocus={(e) => e.currentTarget.select()} />
            <Button type="button" variant="secondary" onClick={() => navigator.clipboard.writeText(url).then(() => setCopied(url), () => undefined)}>{copied === url ? "Skopírované" : "Kopírovať"}</Button>
          </div>
          <a href={url} target="_blank" rel="noreferrer" className="text-sm text-accent-700 underline">Pozrieť, čo firma uvidí</a>
          <SendPanel key={state.linkId} kind="portal_link" subjectId={state.linkId} token={state.token} openLabel="Poslať odkaz" />
        </div>
      )}
      <form action={action} className="flex flex-col gap-3">
        <Hidden {...ids} />
        <Field label="Pre koho" name="label" error={state?.errors?.label} hint="napr. Konateľ, majster. Každému vytvorte vlastný odkaz."><Input name="label" required minLength={2} maxLength={120} /></Field>
        <Field label="Platnosť" name="valid_days">
          <Select name="valid_days" defaultValue="180"><option value="30">1 mesiac</option><option value="90">3 mesiace</option><option value="180">6 mesiacov</option><option value="365">1 rok</option></Select></Field>
        {canShowOrders && <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" name="show_orders" className="size-4" /> Vidí svoje objednávky s cenami a môže potvrdiť termín</label>}
        <p className="text-xs text-slate-500">Kto má odkaz, portál otvorí bez prihlásenia, kým odkaz nezrušíte.</p>
        <div><SubmitButton pendingText="Vytváram…">Vytvoriť odkaz</SubmitButton></div>
        {state && !state.ok && <FormMessage state={state} />}
      </form>
    </div>
  );
}
