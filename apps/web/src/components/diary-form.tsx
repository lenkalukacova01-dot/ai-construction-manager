"use client";
import { useRouter } from "next/navigation";
import { useActionState, useEffect, useRef, useState } from "react";
import { addAddendum, correctDiaryEntry, createDiaryEntry, updateDiaryEntry } from "@/app/(app)/diary-actions";
import type { FormState } from "@/lib/api";
import { diaryBody } from "@/lib/diary-body";
import { dropItem, putItem, sendDiary, type DiaryItem } from "@/lib/diary-store";
import { newId } from "@/lib/stock-client";
import type { DiaryEntry } from "@/lib/types-diary";
import { DiaryFields } from "./diary-fields";
import { Field, Input, Textarea } from "./ui";
import { SignaturePad } from "./signature-pad";
import { SubmitButton } from "./submit-button";
import { FormMessage } from "./form-message";

/** Denný záznam: nový (bez `entry`), úprava nepodpísaného alebo oprava podpísaného (`correction`, s dôvodom a novým podpisom).
 *  Nový záznam sa pri výpadku signálu uloží v telefóne (`phone` = komu a ktorej stavbe patrí). */
export function DiaryForm({ projectId, entry, correction = false, phone }: { projectId: string; entry?: DiaryEntry; correction?: boolean; phone?: { key: string; project: string } }) {
  const [state, action] = useActionState(correction ? correctDiaryEntry : entry ? updateDiaryEntry : createDiaryEntry, undefined);
  const [signed, setSigned] = useState(false);
  const router = useRouter();
  const [local, setLocal] = useState<{ busy: boolean; n: number; state?: FormState }>({ busy: false, n: 0 });
  const e = state?.errors ?? {};

  async function save(ev: React.FormEvent<HTMLFormElement>) {
    if (!phone) return;
    ev.preventDefault();
    const form = ev.currentTarget;
    const item: DiaryItem = { id: newId(), key: phone.key, project_id: projectId, project: phone.project, created_at: new Date().toISOString(), mode: "create", status: "waiting", body: diaryBody(new FormData(form)) };
    setLocal((l) => ({ ...l, busy: true, state: undefined }));
    const stored = await putItem(item).then(() => true, () => false);
    const r = await sendDiary(item);
    if (r.state === "retry" && stored) {
      // Hárok sa zavrie, ďalej o zápise informuje pruh DiarySync hore na stránke.
      form.closest<HTMLElement>("[popover]:popover-open")?.hidePopover();
      window.scrollTo({ top: 0 });
      return setLocal((l) => ({ busy: false, n: l.n + 1 }));
    }
    if (stored) await dropItem(item.id);
    if (r.state === "done") return router.push(`/projects/${projectId}/diary/${r.entry_id}`);
    const message = r.state === "retry" ? "Bez signálu a prehliadač nepovolil uloženie v telefóne. Text ostal vo formulári, skúste to znova."
      : r.state === "taken" ? "Za tento deň už záznam v denníku je. Otvorte ho a doplňte, alebo zmeňte dátum." : r.message;
    setLocal((l) => ({ ...l, busy: false, state: { ok: false, message } }));
    form.scrollIntoView({ block: "start" });
  }

  // React po odoslaní formulár vynuluje; pri chybe by sa stratili upravené údaje.
  return (
    <form key={local.n} onReset={(ev) => ev.preventDefault()} action={action} onSubmit={save} className="flex flex-col gap-3">
      <input type="hidden" name="project_id" value={projectId} />
      {entry && <><input type="hidden" name="entry_id" value={entry.id} /><input type="hidden" name="version" value={entry.version} /></>}
      <FormMessage state={local.state ?? state} />
      <DiaryFields values={entry} errors={e} />
      {correction && (
        <div className="flex max-w-xl flex-col gap-3">
          <Field label="Dôvod opravy" name="reason" error={e.reason}><Input name="reason" required minLength={3} maxLength={500} placeholder="napr. nesprávny počet pracovníkov" /></Field>
          <SignaturePad name="signature" onChange={setSigned} />
        </div>
      )}
      <div>{correction ? <SubmitButton disabled={!signed} pendingText="Podpisujem…">Podpísať opravu</SubmitButton>
        : <SubmitButton disabled={local.busy}>{local.busy ? "Ukladám…" : entry ? "Uložiť zmeny" : "Vytvoriť záznam"}</SubmitButton>}</div>
    </form>
  );
}

export function AddendumForm({ projectId, entryId }: { projectId: string; entryId: string }) {
  const [state, action] = useActionState(addAddendum, undefined);
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => { if (state?.ok) ref.current?.reset(); }, [state]);
  return (
    <form ref={ref} action={action} className="flex flex-col gap-3">
      <input type="hidden" name="project_id" value={projectId} />
      <input type="hidden" name="entry_id" value={entryId} />
      <FormMessage state={state} />
      <Field label="Doplnok alebo oprava" name="text" error={state?.errors?.text} hint="Doplnok sa už nedá zmeniť ani zmazať.">
        <Textarea name="text" required minLength={3} maxLength={5000} />
      </Field>
      <div><SubmitButton variant="secondary">Zapísať doplnok</SubmitButton></div>
    </form>
  );
}
