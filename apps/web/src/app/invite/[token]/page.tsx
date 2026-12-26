import type { Metadata } from "next";
import Link from "next/link";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { ORG_COOKIE } from "@/lib/session";
import { createClient } from "@/lib/supabase/server";
import { Alert, ButtonLink } from "@/components/ui";
import { SubmitButton } from "@/components/submit-button";

export const metadata: Metadata = { title: "Pozvánka" };

const TOKEN_RE = /^[0-9a-f]{64}$/;

async function accept(fd: FormData) {
  "use server";
  const token = String(fd.get("token") ?? "");
  let orgId: string;
  try {
    orgId = (await api<{ organization_id: string }>("/invitations/accept", { method: "POST", body: { token } })).organization_id;
  } catch (e) {
    const msg = e instanceof ApiError ? e.message : "Pozvánku sa nepodarilo prijať.";
    redirect(`/invite/${token}?error=${encodeURIComponent(msg)}`);
  }
  (await cookies()).set(ORG_COOKIE, orgId, { httpOnly: true, sameSite: "lax", secure: process.env.NODE_ENV === "production", path: "/" });
  redirect("/dashboard");
}

export default async function InvitePage({ params, searchParams }: { params: Promise<{ token: string }>; searchParams: Promise<{ error?: string }> }) {
  const { token } = await params;
  const { error } = await searchParams;
  const valid = TOKEN_RE.test(token);
  const supabase = await createClient();
  const { data } = await supabase.auth.getClaims();
  const email = data?.claims?.email as string | undefined;
  const back = `/invite/${token}`;

  return (
    <main className="flex min-h-dvh items-center justify-center bg-navy-900 px-4">
      <div className="w-full max-w-md rounded-2xl bg-surface p-8 shadow-xl">
        <h1 className="mb-2 text-xl font-bold text-slate-900">Pozvánka do AI Construction Manager</h1>
        {!valid ? (
          <Alert>Odkaz pozvánky je neplatný. Skontrolujte, či ste ho skopírovali celý.</Alert>
        ) : !email ? (
          <div className="flex flex-col gap-3">
            <p className="text-sm text-slate-600">Na prijatie pozvánky sa prihláste účtom s e-mailom, na ktorý prišla pozvánka. Môžete použiť aj Google účet.</p>
            <ButtonLink href={`/login?next=${encodeURIComponent(back)}`}>Prihlásiť sa</ButtonLink>
            <ButtonLink variant="secondary" href={`/signup?next=${encodeURIComponent(back)}`}>Vytvoriť účet</ButtonLink>
          </div>
        ) : (
          <form action={accept} className="flex flex-col gap-4">
            {error && <Alert>{error}</Alert>}
            <p className="text-sm text-slate-600">Ste prihlásený ako <strong>{email}</strong>. Prijatím sa stanete členom firmy s rolou určenou v pozvánke.</p>
            <input type="hidden" name="token" value={token} />
            <SubmitButton pendingText="Prijímam…">Prijať pozvánku</SubmitButton>
            <Link href="/login" className="text-center text-sm text-accent-700 hover:underline">Prihlásiť sa iným účtom</Link>
          </form>
        )}
      </div>
    </main>
  );
}
