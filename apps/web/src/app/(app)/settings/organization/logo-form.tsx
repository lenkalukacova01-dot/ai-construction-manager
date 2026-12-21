"use client";
import { useActionState } from "react";
import { deleteLogo, uploadLogo } from "./actions";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";

export function LogoForm({ orgId, orgName, logoPath }: { orgId: string; orgName: string; logoPath: string | null }) {
  const [state, action] = useActionState(uploadLogo, undefined);
  const [delState, delAction] = useActionState(deleteLogo, undefined);
  return (
    <div className="flex flex-col gap-4">
      <FormMessage state={state} />
      <FormMessage state={delState} />
      <div className="flex min-h-24 items-center justify-center rounded-lg border border-dashed border-slate-300 bg-slate-50 p-4">
        {logoPath ? (
          // eslint-disable-next-line @next/next/no-img-element -- náhľad loga cez overenú trasu
          <img src={`/org-logo?o=${orgId}&v=${encodeURIComponent(logoPath)}`} alt={`Logo ${orgName}`} className="max-h-24 max-w-full object-contain" />
        ) : (
          <span className="text-sm text-slate-500">Logo zatiaľ nie je nahraté.</span>
        )}
      </div>
      <form action={action} className="flex flex-wrap items-center gap-3">
        <label className="text-sm">
          <span className="sr-only">Súbor s logom</span>
          <input type="file" name="logo" accept="image/png,image/jpeg,image/webp" required
            className="text-sm file:mr-3 file:rounded-lg file:border file:border-slate-300 file:bg-white file:px-3 file:py-2 file:text-sm file:font-semibold" />
        </label>
        <SubmitButton>{logoPath ? "Nahradiť logo" : "Nahrať logo"}</SubmitButton>
      </form>
      {logoPath && (
        <form action={delAction}>
          <SubmitButton variant="secondary">Odstrániť logo</SubmitButton>
        </form>
      )}
      <p className="text-xs text-slate-500">PNG, JPG alebo WebP do 4 MB. Najlepšie vyzerá logo na priehľadnom pozadí, na šírku. Server ho zmenší na najviac 800 × 300 px.</p>
    </div>
  );
}
