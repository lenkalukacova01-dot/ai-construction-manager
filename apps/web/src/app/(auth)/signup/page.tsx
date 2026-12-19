import type { Metadata } from "next";
import { safeNext } from "@/lib/safe-redirect";
import { googleAuthEnabled } from "@/lib/features";
import { SignupForm } from "./signup-form";

export const metadata: Metadata = { title: "Nový účet" };

export default async function SignupPage({ searchParams }: { searchParams: Promise<{ next?: string }> }) {
  return <SignupForm next={safeNext((await searchParams).next, "/onboarding")} google={googleAuthEnabled()} />;
}
