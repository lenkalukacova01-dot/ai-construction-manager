"use client";
import Image from "next/image";
import { useSyncExternalStore } from "react";
import { cx } from "@/components/ui";
import { readBrand, subscribeBrand, writeBrand } from "@/lib/device-brand";
import { LOGO_CLASS } from "@/lib/types";

/** Pred prihlásením: logo naposledy použitej firmy z tohto zariadenia, inak AI CM. */
export function Brand() {
  // undefined = ešte nevieme (server); miesto je vyhradené, aby obsah neposkočil a logo sa animovalo iba raz.
  const brand = useSyncExternalStore(subscribeBrand, readBrand, () => undefined);
  return (
    <div className="flex min-h-24 items-center">
      {brand && (
        <div className="flex items-center gap-4">
          <div className="rounded-xl bg-white px-4 py-3 shadow-sm">
            {/* eslint-disable-next-line @next/next/no-img-element -- logo uložené v zariadení ako data URL */}
            <img src={brand.logo} alt={`Logo ${brand.name}`} className={cx("h-14 max-w-60 object-contain", LOGO_CLASS[brand.animation])} />
          </div>
          <button type="button" onClick={() => writeBrand(null)} className="min-h-11 max-w-24 text-left text-xs text-slate-600 underline underline-offset-2 hover:text-slate-900">Toto nie je moja firma</button>
        </div>
      )}
      {brand === null && (
        <div className="flex items-center gap-4">
          <Image src="/icons/icon-192.png" alt="" width={72} height={72} priority className="logo-zoom-out rounded-[22%] shadow-lg" />
          <p className="text-xl font-semibold leading-tight tracking-tight text-slate-900">AI Construction<br />Manager</p>
        </div>
      )}
    </div>
  );
}
