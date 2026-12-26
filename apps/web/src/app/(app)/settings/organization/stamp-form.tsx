"use client";
import { useActionState } from "react";
import { deleteStamp, uploadStamp } from "./actions";
import { InkImage } from "@/components/signature-pad";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";

export function StampForm({ stamp }: { stamp: string | null }) {
  const [state, action] = useActionState(uploadStamp, undefined);
  const [delState, delAction] = useActionState(deleteStamp, undefined);
  return (
    <div className="flex flex-col gap-4">
      <FormMessage state={state} />
      <FormMessage state={delState} />
      <div className="flex min-h-28 items-center justify-center rounded-lg border border-dashed border-slate-300 bg-surface p-4">
        {stamp ? <InkImage data={stamp} alt="Pečiatka firmy" className="max-h-32 max-w-full object-contain" />
          : <span className="text-sm text-slate-500">Pečiatka zatiaľ nie je nahratá.</span>}
      </div>
      <form action={action} className="flex flex-wrap items-center gap-3">
        <label className="text-sm">
          <span className="sr-only">Súbor s pečiatkou</span>
          <input type="file" name="stamp" accept="image/png,image/jpeg,image/webp" required
            className="text-sm file:mr-3 file:rounded-lg file:border file:border-slate-300 file:bg-surface file:px-3 file:py-2 file:text-sm file:font-semibold" />
        </label>
        <SubmitButton>{stamp ? "Nahradiť pečiatku" : "Nahrať pečiatku"}</SubmitButton>
      </form>
      {stamp && <form action={delAction}><SubmitButton variant="secondary">Odstrániť pečiatku</SubmitButton></form>}
      <p className="text-xs text-slate-500">Opečiatkujte biely papier a odfoťte ho zblízka, alebo nahrajte sken (PNG, JPG, WebP do 4 MB). Biele pozadie sa odstráni automaticky. Pečiatku vidia iba správcovia a tí, ktorí smú vystavovať faktúry. Zmena pečiatky neovplyvní faktúry, na ktorých už je.</p>
    </div>
  );
}
