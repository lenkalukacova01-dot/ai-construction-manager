import type { Metadata } from "next";
import { apiPublicRaw } from "@/lib/api";
import type { PublicPortal } from "@/lib/types-portal";

export const portalMetadata: Metadata = { title: "Vaša stavba", robots: { index: false, follow: false }, referrer: "no-referrer" };

/** Údaje portálu, alebo hotová stránka s vysvetlením, keď odkaz neplatí. */
export async function loadPortal(token: string): Promise<{ portal: PublicPortal } | { error: React.ReactNode }> {
  const res = /^[0-9a-f]{64}$/.test(token) ? await apiPublicRaw(`/public/portals/${token}`) : null;
  if (res?.ok) return { portal: (await res.json()) as PublicPortal };
  const down = !!res && res.status >= 500;
  return {
    error: (
      <main className="mx-auto max-w-xl p-8">
        <h1 className="text-xl font-semibold">{down ? "Portál sa nepodarilo otvoriť" : "Odkaz nie je platný"}</h1>
        <p className="mt-2 text-slate-600">{down ? "Skúste to, prosím, o chvíľu znova." : "Odkaz neexistuje alebo jeho platnosť skončila. Požiadajte stavebnú firmu o nový."}</p>
      </main>
    ),
  };
}
