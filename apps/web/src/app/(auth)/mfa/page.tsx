import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { createClient } from "@/lib/supabase/server";
import { safeNext } from "@/lib/safe-redirect";
import { signOut } from "@/app/(auth)/actions";
import { EnrollTotp, VerifyCodeForm } from "@/components/mfa-forms";

export const metadata: Metadata = { title: "Overenie 2FA" };

/** Druhý krok prihlásenia: kód z autentifikačnej aplikácie. Kto 2FA ešte nemá a firma ho vyžaduje, nastaví si ho tu. */
export default async function MfaPage({ searchParams }: { searchParams: Promise<{ next?: string; f?: string }> }) {
  const sp = await searchParams;
  const next = safeNext(sp.next);
  const supabase = await createClient();
  const { data: claims } = await supabase.auth.getClaims();
  if (!claims?.claims) redirect("/login");
  const { data: aal } = await supabase.auth.mfa.getAuthenticatorAssuranceLevel();
  const { data: factors } = await supabase.auth.mfa.listFactors();
  const verified = (factors?.totp ?? []).filter((f) => f.status === "verified");
  if (aal?.currentLevel === "aal2") redirect(next);

  const factor = verified.find((f) => f.id === sp.f) ?? verified[0];
  return (
    <div className="flex flex-col gap-5">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Dvojfaktorové prihlásenie</h1>
        <p className="mt-1 text-sm text-slate-600">
          {factor
            ? "Zadajte kód z autentifikačnej aplikácie vo vašom telefóne."
            : "Vaša firma vyžaduje dvojfaktorové prihlásenie. Nastavte si ho – zaberie to minútu."}
        </p>
      </div>
      {factor ? (
        <>
          <VerifyCodeForm factorId={factor.id} next={next} />
          {verified.length > 1 && (
            <div className="text-sm text-slate-600">
              Iné zariadenie:{" "}
              {verified.filter((f) => f.id !== factor.id).map((f) => (
                <Link key={f.id} className="mr-2 text-slate-900 underline" href={`/mfa?f=${f.id}&next=${encodeURIComponent(next)}`}>{f.friendly_name || "Autentifikátor"}</Link>
              ))}
            </div>
          )}
          <p className="text-xs text-slate-500">Stratili ste telefón? Požiadajte správcu firmy alebo podporu o zrušenie 2FA pre váš účet.</p>
        </>
      ) : (
        <EnrollTotp next={next} />
      )}
      <form action={signOut}>
        <button className="text-sm text-slate-500 underline hover:text-slate-800">Odhlásiť sa</button>
      </form>
    </div>
  );
}
