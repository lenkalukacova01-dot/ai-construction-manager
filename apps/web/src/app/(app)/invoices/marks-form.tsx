"use client";
import { useActionState, useState } from "react";
import { markInvoice, updateInvoiceAddress } from "./finance-actions";
import { Field, Input } from "@/components/ui";
import { FormMessage } from "@/components/form-message";
import { SignaturePad } from "@/components/signature-pad";
import { SubmitButton } from "@/components/submit-button";

export function MarksForm({ invoiceId, stampAvailable, orgId }: { invoiceId: string; stampAvailable: boolean; orgId: string }) {
  const [state, action] = useActionState(markInvoice, undefined);
  const [signed, setSigned] = useState(false);
  const [stamp, setStamp] = useState(stampAvailable);
  return (
    <form action={action} className="flex flex-col gap-3">
      <input type="hidden" name="invoice_id" value={invoiceId} />
      {stampAvailable ? (
        <label className="flex min-h-11 items-center gap-3 text-sm">
          <input type="checkbox" name="use_stamp" checked={stamp} onChange={(e) => setStamp(e.target.checked)} className="size-5" />
          <span className="flex-1">Pridať pečiatku firmy</span>
          {/* eslint-disable-next-line @next/next/no-img-element -- náhľad pečiatky cez overenú trasu */}
          <img src={`/org-stamp?o=${orgId}`} alt="Pečiatka firmy" className="max-h-14 max-w-28 object-contain" />
        </label>
      ) : <p className="text-xs text-slate-500">Pečiatka firmy zatiaľ nie je nahratá. Nahrá ju správca v Nastaveniach firmy.</p>}
      <SignaturePad name="signature" onChange={setSigned} />
      <FormMessage state={state} />
      <SubmitButton disabled={!signed && !stamp}>{signed && stamp ? "Pridať pečiatku a podpis" : stamp ? "Pridať iba pečiatku" : "Pridať podpis"}</SubmitButton>
    </form>
  );
}

export function PartnerAddressForm({ invoiceId, version, address }: { invoiceId: string; version: number; address: string | null }) {
  const [state, action] = useActionState(updateInvoiceAddress, undefined);
  return (
    <form action={action} className="flex flex-col gap-3">
      <input type="hidden" name="invoice_id" value={invoiceId} />
      <input type="hidden" name="version" value={version} />
      <Field label="Adresa odberateľa" name="partner_address" error={state?.errors?.partner_address} hint="Povinný údaj faktúry. Po vystavení sa už nedá zmeniť.">
        <Input name="partner_address" required minLength={3} maxLength={300} defaultValue={address ?? ""} placeholder="Ulica 1, 010 01 Mesto" />
      </Field>
      <FormMessage state={state} />
      <SubmitButton variant="secondary">Uložiť adresu</SubmitButton>
    </form>
  );
}
