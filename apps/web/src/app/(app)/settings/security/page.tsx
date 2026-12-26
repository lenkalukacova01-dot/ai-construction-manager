import type { Metadata } from "next";
import { api } from "@/lib/api";
import { getMe } from "@/lib/session";
import { createClient } from "@/lib/supabase/server";
import { removeFactor } from "@/app/mfa-actions";
import { ActionButton } from "@/components/action-button";
import { EnrollTotp } from "@/components/mfa-forms";
import { Badge, Card, PageHeader } from "@/components/ui";
import { revokeSession } from "./actions";

export const metadata: Metadata = { title: "Zabezpečenie účtu" };

type Session = { id: string; created_at: string | null; last_seen_at: string | null; user_agent: string | null; ip: string | null; aal: string | null; is_current: boolean };

function device(ua: string | null): string {
  if (!ua) return "Neznáme zariadenie";
  const os = /iPhone|iPad/.test(ua) ? "iPhone/iPad" : /Android/.test(ua) ? "Android" : /Windows/.test(ua) ? "Windows" : /Mac OS X|Macintosh/.test(ua) ? "Mac" : /Linux/.test(ua) ? "Linux" : "";
  const br = /Edg\//.test(ua) ? "Edge" : /Firefox\//.test(ua) ? "Firefox" : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : "";
  return [br, os].filter(Boolean).join(" · ") || ua.slice(0, 60);
}

const dt = (s: string | null) => (s ? new Date(s).toLocaleString("sk-SK", { timeZone: "Europe/Bratislava", dateStyle: "short", timeStyle: "short" }) : "–");

export default async function SecurityPage() {
  const me = await getMe();
  const supabase = await createClient();
  const { data: factors } = await supabase.auth.mfa.listFactors();
  const verified = (factors?.totp ?? []).filter((f) => f.status === "verified");
  const sessions = await api<Session[]>("/me/sessions").catch(() => null);

  return (
    <>
      <PageHeader title="Zabezpečenie účtu" subtitle={me.email} />
      <div className="grid max-w-3xl gap-6">
        <Card title="Dvojfaktorové prihlásenie (2FA)" actions={verified.length ? <Badge tone="ok">Zapnuté</Badge> : <Badge tone="warn">Vypnuté</Badge>}>
          <p className="mb-4 text-sm text-slate-600">
            Pri prihlásení okrem hesla zadáte aj kód z aplikácie v telefóne. Ak niekto zistí vaše heslo, bez telefónu sa neprihlási.
            Po zapnutí platí 2FA pre všetky vaše firmy.
          </p>
          {verified.length > 0 && (
            <ul className="mb-4 divide-y divide-slate-100 rounded-lg border border-slate-200">
              {verified.map((f) => (
                <li key={f.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
                  <span><span className="font-medium">{f.friendly_name || "Autentifikátor"}</span> <span className="text-slate-500">· pridané {dt(f.created_at)}</span></span>
                  <ActionButton action={removeFactor} fields={{ factor_id: f.id }} variant="secondary"
                    confirm={verified.length === 1 ? "Odstránením posledného zariadenia vypnete 2FA. Pokračovať?" : "Odstrániť toto zariadenie?"}>
                    Odstrániť
                  </ActionButton>
                </li>
              ))}
            </ul>
          )}
          {verified.length > 0 ? (
            <details>
              <summary className="cursor-pointer text-sm text-slate-900 underline">Pridať záložné zariadenie</summary>
              <div className="mt-4"><EnrollTotp /></div>
            </details>
          ) : (
            <EnrollTotp />
          )}
        </Card>

        <Card title="Prihlásené zariadenia">
          {sessions === null ? (
            <p className="text-sm text-slate-500">Zoznam zariadení sa nepodarilo načítať.</p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {sessions.map((s) => (
                <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm">
                  <div>
                    <p className="font-medium">{device(s.user_agent)} {s.is_current && <Badge tone="ok">Toto zariadenie</Badge>} {s.aal === "aal2" && <Badge>2FA</Badge>}</p>
                    <p className="text-xs text-slate-500">Naposledy aktívne {dt(s.last_seen_at)}{s.ip ? ` · IP ${s.ip}` : ""} · prihlásené {dt(s.created_at)}</p>
                  </div>
                  {!s.is_current && (
                    <ActionButton action={revokeSession} fields={{ id: s.id }} confirm="Odhlásiť toto zariadenie?">Odhlásiť</ActionButton>
                  )}
                </li>
              ))}
            </ul>
          )}
          <p className="mt-3 text-xs text-slate-500">Odhlásené zariadenie už nezíska nový prístup; práve otvorená stránka môže fungovať ešte najviac hodinu, kým vyprší prístupový token.</p>
        </Card>

        <Card title="Moje osobné údaje (GDPR)">
          <p className="mb-4 text-sm text-slate-600">
            Stiahnite si kópiu svojich osobných údajov v aplikácii (účet, členstvá, dochádzka, dovolenky, správy, konverzácie s AI, bezpečnostné udalosti).
            Údaje firmy, ktoré ste zadali v rámci práce (rozpočty, faktúry, denníky), patria firme a nie sú súčasťou exportu.
          </p>
          <a href="/settings/security/export" className="inline-flex min-h-10 items-center rounded-lg border border-slate-300 bg-surface px-4 text-sm font-medium hover:bg-slate-50">
            Stiahnuť moje údaje (JSON)
          </a>
          <p className="mt-3 text-xs text-slate-500">Žiadosť o vymazanie účtu posúdi správca firmy; záznamy, ktoré musí firma uchovávať zo zákona, sa nemažú pred uplynutím lehoty.</p>
        </Card>
      </div>
    </>
  );
}
