import type { Metadata } from "next";
import { getMe } from "@/lib/session";
import { signOut } from "../(auth)/actions";
import { OrganizationForm } from "./org-form";

export const metadata: Metadata = { title: "Registrácia spoločnosti" };

export default async function OnboardingPage() {
  const me = await getMe();
  return (
    <main className="min-h-dvh bg-slate-50 px-4 py-10">
      <div className="mx-auto max-w-3xl">
        <div className="mb-6 flex items-start justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold text-slate-900">Registrácia stavebnej spoločnosti</h1>
            <p className="mt-1 text-sm text-slate-500">
              Ste prihlásený ako {me.email}. Po registrácii sa stanete vlastníkom a administrátorom firmy.
              Ak vás do firmy pozval kolega, použite odkaz z pozvánky.
            </p>
          </div>
          <form action={signOut}><button className="text-sm text-accent-700 hover:underline">Odhlásiť</button></form>
        </div>
        <div className="rounded-xl border border-slate-200 bg-surface p-6 shadow-sm">
          <OrganizationForm />
        </div>
      </div>
    </main>
  );
}
