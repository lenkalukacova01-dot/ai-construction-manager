"use client";
import { ImageUp, Play } from "lucide-react";
import { startTransition, useActionState, useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import { deleteLogo, uploadLogo } from "./actions";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";
import { Button, cx } from "@/components/ui";
import type { FormState } from "@/lib/api";
import { LOGO_ANIMATIONS, LOGO_CLASS, type LogoAnimation } from "@/lib/types";

const LABEL: Record<LogoAnimation, [string, string]> = {
  "zoom-out": ["Oddialenie", "Logo sa zmenší na svoje miesto."],
  bounce: ["Poskočenie", "Logo dopadne a jemne odskočí."],
  none: ["Bez animácie", "Logo sa iba zobrazí."],
};

export function LogoForm({ orgId, orgName, logoPath, animation }: { orgId: string; orgName: string; logoPath: string | null; animation: LogoAnimation }) {
  const [picked, setPicked] = useState<{ url: string; name: string } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [anim, setAnim] = useState(animation);
  const [replay, setReplay] = useState(0);
  const [state, action, pending] = useActionState(async (s: FormState | undefined, fd: FormData) => {
    const r = await uploadLogo(s, fd);
    if (r.ok) setPicked(null);
    return r;
  }, undefined);
  const [delState, delAction] = useActionState(deleteLogo, undefined);
  useEffect(() => () => { if (picked) URL.revokeObjectURL(picked.url); }, [picked]);

  // Odoslanie bez `action`: React by po uložení vrátil prepínač animácie na pôvodnú voľbu.
  function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    startTransition(() => action(fd));
  }
  function onFile(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    const bad = !f ? null : !["image/png", "image/webp"].includes(f.type) ? "Vyberte obrázok vo formáte PNG alebo WebP." : f.size > 2 * 1024 * 1024 ? "Súbor má viac ako 2 MB. Vyberte menší." : null;
    setProblem(bad);
    if (bad) e.target.value = "";
    setPicked(f && !bad ? { url: URL.createObjectURL(f), name: f.name } : null);
  }
  const src = picked?.url ?? (logoPath ? `/org-logo?o=${orgId}&v=${encodeURIComponent(logoPath)}` : null);
  return (
    <div className="flex flex-col gap-5">
      <FormMessage state={problem ? { ok: false, message: problem } : state} />
      <FormMessage state={delState} />
      <form onSubmit={onSubmit} className="flex flex-col gap-5">
        <div className="relative flex min-h-36 items-center justify-center overflow-hidden rounded-lg border border-slate-200 bg-white p-6">
          {src ? (
            // eslint-disable-next-line @next/next/no-img-element -- náhľad vybraného súboru alebo loga cez overenú trasu
            <img key={`${src}-${anim}-${replay}`} src={src} alt={picked ? "Náhľad nového loga" : `Logo ${orgName}`} className={cx("max-h-24 max-w-full object-contain", LOGO_CLASS[anim])} />
          ) : (
            <span className="text-sm text-[#665f55]">Logo zatiaľ nie je nahraté.</span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-lg border border-slate-300 bg-surface px-4 text-sm font-semibold hover:bg-slate-50 has-focus-visible:outline-2 has-focus-visible:outline-accent-600">
            <ImageUp size={18} aria-hidden />{logoPath ? "Vybrať iné logo" : "Vybrať logo"}
            <input key={logoPath ?? "bez-loga"} type="file" name="logo" accept="image/png,image/webp" onChange={onFile} className="sr-only" />
          </label>
          {src && anim !== "none" && <Button type="button" variant="ghost" onClick={() => setReplay(replay + 1)}><Play size={16} aria-hidden />Prehrať animáciu</Button>}
          {picked && <span className="min-w-0 break-all text-sm text-slate-600">{picked.name}, zatiaľ neuložené</span>}
        </div>
        <fieldset>
          <legend className="mb-2 text-sm font-medium text-slate-700">Animácia loga pri načítaní</legend>
          <div className="grid gap-2 sm:grid-cols-3">
            {LOGO_ANIMATIONS.map((a) => (
              <label key={a} className="flex min-h-14 cursor-pointer items-start gap-3 rounded-lg border border-slate-200 p-3 text-sm has-checked:border-accent-600 has-checked:bg-accent-50">
                <input type="radio" name="animation" value={a} checked={anim === a} onChange={() => setAnim(a)} className="mt-0.5 h-4 w-4 accent-accent-600" />
                <span><span className="block font-semibold text-slate-900">{LABEL[a][0]}</span><span className="text-slate-600">{LABEL[a][1]}</span></span>
              </label>
            ))}
          </div>
        </fieldset>
        <div><Button type="submit" disabled={pending || !src || (!picked && anim === animation)} aria-busy={pending}>{pending ? "Ukladám…" : picked || !logoPath ? "Uložiť logo" : "Uložiť animáciu"}</Button></div>
      </form>
      {logoPath && (
        <form action={delAction}><SubmitButton variant="secondary" pendingText="Odstraňujem…">Odstrániť logo</SubmitButton></form>
      )}
      <p className="text-xs text-slate-500">PNG alebo WebP do 2 MB, najlepšie na šírku a s priehľadným pozadím. Logo uvidia iba členovia firmy. Pred prihlásením ho ukáže len zariadenie, na ktorom sa člen firmy už prihlásil.</p>
    </div>
  );
}
