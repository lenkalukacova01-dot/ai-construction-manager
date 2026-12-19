import type { Metadata } from "next";
import { safeNext } from "@/lib/safe-redirect";
import { googleAuthEnabled } from "@/lib/features";
import { LoginForm } from "./login-form";

export const metadata: Metadata = { title: "Prihlásenie" };

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ next?: string; error?: string }> }) {
  const sp = await searchParams;
  return <LoginForm next={safeNext(sp.next)} error={sp.error} google={googleAuthEnabled()} />;
}
