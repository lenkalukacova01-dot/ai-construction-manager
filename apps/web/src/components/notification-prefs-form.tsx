"use client";
import { useActionState } from "react";
import { saveNotificationPrefs } from "@/app/(app)/hr-actions";
import { SubmitButton } from "./submit-button";
import { FormMessage } from "./form-message";

export type Prefs = { email_leave: boolean; email_hr_expiry: boolean; email_purchase: boolean; email_quality: boolean; email_chat: boolean; email_tasks: boolean; email_finance: boolean; email_sites: boolean; daily_digest: boolean; push_enabled: boolean };
const ROWS: [keyof Prefs, string, string][] = [
  ["email_leave", "Neprítomnosti", "Nová žiadosť, ktorú môžete schváliť, a rozhodnutie o vašej žiadosti."],
  ["email_hr_expiry", "Končiace doklady", "Školenia, preukazy a prehliadky, ktorým končí platnosť (vaše alebo tie, ktoré spravujete)."],
  ["email_purchase", "Objednávky a schvaľovanie", "Objednávka na schválenie, rozhodnutie o vašej objednávke, meškajúca dodávka a schválenia, ktoré čakajú viac ako 2 dni."],
  ["email_tasks", "Úlohy", "Nová, zmenená alebo dokončená úloha a blížiaci sa či zmeškaný termín."],
  ["email_finance", "Faktúry a rozpočet", "Faktúra na schválenie, blížiaca sa splatnosť, neuhradené faktúry po splatnosti a rozpočet stavby vyčerpaný na 80 a 100 %."],
  ["email_sites", "Stavba a dochádzka", "Meškajúci harmonogram, nová verzia výkresu, chýbajúci alebo nepodpísaný denník, hodiny čakajúce na schválenie a vrátené hodiny."],
  ["email_chat", "Chat", "Nová správa v konverzácii (najviac jeden e-mail za hodinu na konverzáciu; stlmené konverzácie nie)."],
  ["email_quality", "Kvalita a BOZP", "Nedostatok, ktorý vám pridelili alebo vrátili, je po termíne alebo čaká na overenie, a nové hlásenie BOZP na stavbe, ktorú vediete."],
];

export function NotificationPrefsForm({ orgId, prefs }: { orgId: string; prefs: Prefs }) {
  const [state, action] = useActionState(saveNotificationPrefs, undefined);
  return (
    <form action={action} className="flex flex-col gap-4">
      <input type="hidden" name="org_id" value={orgId} />
      <FormMessage state={state} />
      {ROWS.map(([name, label, hint]) => (
        <label key={name} className="flex items-start gap-3 text-sm">
          <input type="checkbox" name={name} defaultChecked={prefs[name]} className="mt-1 h-4 w-4" />
          <span><span className="font-medium text-slate-900">{label}</span><br /><span className="text-slate-500">{hint}</span></span>
        </label>
      ))}
      <label className="flex items-start gap-3 border-t border-slate-100 pt-4 text-sm">
        <input type="checkbox" name="daily_digest" defaultChecked={prefs.daily_digest} className="mt-1 h-4 w-4" />
        <span><span className="font-medium text-slate-900">Ranný súhrn</span><br />
          <span className="text-slate-500">Denné pripomienky prídu ráno v jednom e-maile. Bez súhrnu príde každá zvlášť. Nové úlohy a žiadosti chodia hneď.</span></span>
      </label>
      <label className="flex items-start gap-3 border-t border-slate-100 pt-4 text-sm">
        <input type="checkbox" name="push_enabled" defaultChecked={prefs.push_enabled} className="mt-1 h-4 w-4" />
        <span><span className="font-medium text-slate-900">Push notifikácie</span><br />
          <span className="text-slate-500">Každé upozornenie z aplikácie (zvonček) pošle aj notifikáciu na zariadenia, kde ste push zapli nižšie.</span></span>
      </label>
      <SubmitButton className="self-start">Uložiť</SubmitButton>
    </form>
  );
}
