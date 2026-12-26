"use client";
import { useCallback, useState } from "react";
import { MarkupShape } from "@/components/markup-shapes";
import type { PublicMarkupShare } from "@/lib/types-markup";

export function SharedDrawing({ src, page, markups }: { src: string; page: number; markups: PublicMarkupShare["markups"] }) {
  const [size, setSize] = useState<{ w: number; h: number } | null>(null);
  const [zoom, setZoom] = useState(1);
  // Obrázok sa môže načítať skôr, než stránka ožije; udalosť load by vtedy neprišla a značky by sa nezobrazili.
  const loaded = useCallback((img: HTMLImageElement | null) => {
    if (img?.complete && img.naturalWidth) setSize({ w: img.naturalWidth, h: img.naturalHeight });
  }, []);
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center gap-2 text-sm">
        <button type="button" className="rounded border border-slate-300 px-3 py-1" aria-label="Oddialiť" onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))}>−</button>
        <span className="w-12 text-center tabular-nums">{Math.round(zoom * 100)} %</span>
        <button type="button" className="rounded border border-slate-300 px-3 py-1" aria-label="Priblížiť" onClick={() => setZoom((z) => Math.min(4, z + 0.25))}>+</button>
      </div>
      <div tabIndex={0} role="region" aria-label="Výkres" className="max-h-[80vh] overflow-auto rounded-xl border border-slate-200 bg-slate-100">
        <div className="relative" style={{ width: `${zoom * 100}%` }}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img key={page} src={src} alt={`Strana ${page} výkresu`} className="block w-full" ref={loaded} onLoad={(e) => loaded(e.currentTarget)} />
          {size && (
            <svg viewBox={`0 0 ${size.w} ${size.h}`} className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden>
              {markups.map((m, i) => (
                <MarkupShape key={m.id} kind={m.kind} geometry={m.geometry} color={m.color} text={m.text} w={size.w} h={size.h}
                  resolved={m.status === "resolved"} label={i + 1} />
              ))}
            </svg>
          )}
        </div>
      </div>
    </div>
  );
}
