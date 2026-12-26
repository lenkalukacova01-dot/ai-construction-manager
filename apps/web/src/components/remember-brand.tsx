"use client";
import { useEffect } from "react";
import { readBrand, writeBrand } from "@/lib/device-brand";
import type { LogoAnimation } from "@/lib/types";

/** Po prihlásení si zariadenie zapamätá logo aktívnej firmy, aby ho ukázalo pri ďalšom prihlásení. */
export function RememberBrand({ name, path, src, animation }: { name: string; path: string | null; src: string; animation: LogoAnimation }) {
  useEffect(() => {
    if (!path) { if (readBrand()) writeBrand(null); return; }
    const old = readBrand();
    if (old?.path === path) {
      if (old.name !== name || old.animation !== animation) writeBrand({ ...old, name, animation });
      return;
    }
    const abort = new AbortController();
    fetch(src, { signal: abort.signal })
      .then((r) => (r.ok ? r.blob() : Promise.reject(new Error("logo"))))
      .then((blob) => new Promise<string>((resolve, reject) => {
        const fr = new FileReader();
        fr.onload = () => resolve(String(fr.result));
        fr.onerror = () => reject(fr.error);
        fr.readAsDataURL(blob);
      }))
      // Logo inej firmy na zariadení neostane ani vtedy, keď sa nové nepodarí načítať.
      .then((logo) => writeBrand({ name, logo, path, animation }), () => { if (!abort.signal.aborted) writeBrand(null); });
    return () => abort.abort();
  }, [name, path, src, animation]);
  return null;
}
