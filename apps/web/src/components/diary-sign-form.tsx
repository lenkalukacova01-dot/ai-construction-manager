"use client";
import { useActionState, useState } from "react";
import { signDiaryEntry } from "@/app/(app)/diary-actions";
import { FormMessage } from "./form-message";
import { SignaturePad } from "./signature-pad";
import { SubmitButton } from "./submit-button";

export function DiarySignForm({ projectId, entryId, version }: { projectId: string; entryId: string; version: number }) {
  const [state, action] = useActionState(signDiaryEntry, undefined);
  const [signed, setSigned] = useState(false);
  return (
    <form action={action} className="flex max-w-xl flex-col gap-3">
      <input type="hidden" name="project_id" value={projectId} />
      <input type="hidden" name="entry_id" value={entryId} />
      <input type="hidden" name="version" value={version} />
      <p className="text-sm text-slate-600">Podpisuje sa uložený obsah záznamu. Neuložené zmeny vo formulári najprv uložte. Po podpise sa záznam uzamkne. Chybu v ňom môžete opraviť ešte 7 dní, s dôvodom a novým podpisom.</p>
      <SignaturePad name="signature" onChange={setSigned} />
      <FormMessage state={state} />
      <div><SubmitButton disabled={!signed} pendingText="Podpisujem…">Podpísať a uzamknúť</SubmitButton></div>
    </form>
  );
}
