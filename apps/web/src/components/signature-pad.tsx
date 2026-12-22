"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "./ui";

type Point = { x: number; y: number };
const INK = "#0f235f";

/** Plocha na vlastnoručný podpis prstom, perom alebo myšou. Do formulára pridá pole `name` s PNG (data URL). */
export function SignaturePad({ name, label = "Váš podpis", onChange }: { name: string; label?: string; onChange?: (signed: boolean) => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  // Ťahy sú v násobkoch šírky plochy, aby podpis prežil otočenie telefónu.
  const strokes = useRef<Point[][]>([]);
  const pointer = useRef<number | null>(null);
  const [value, setValue] = useState("");

  const redraw = useCallback(() => {
    const c = canvas.current;
    const ctx = c?.getContext("2d");
    if (!c || !ctx) return;
    const w = c.clientWidth;
    const ratio = Math.min(Math.max(window.devicePixelRatio || 1, 2), 3);
    const [pw, ph] = [Math.round(w * ratio), Math.round(c.clientHeight * ratio)];
    if (c.width !== pw || c.height !== ph) { c.width = pw; c.height = ph; }
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, w, c.clientHeight);
    ctx.strokeStyle = ctx.fillStyle = INK;
    ctx.lineWidth = 2.6;
    ctx.lineCap = ctx.lineJoin = "round";
    for (const s of strokes.current) {
      const p = s.map((q) => ({ x: q.x * w, y: q.y * w }));
      ctx.beginPath();
      if (p.length === 1) { ctx.arc(p[0].x, p[0].y, 1.5, 0, 2 * Math.PI); ctx.fill(); continue; }
      ctx.moveTo(p[0].x, p[0].y);
      for (let i = 1; i < p.length - 1; i++) ctx.quadraticCurveTo(p[i].x, p[i].y, (p[i].x + p[i + 1].x) / 2, (p[i].y + p[i + 1].y) / 2);
      ctx.lineTo(p[p.length - 1].x, p[p.length - 1].y);
      ctx.stroke();
    }
  }, []);

  useEffect(() => {
    const c = canvas.current;
    if (!c) return;
    const ro = new ResizeObserver(redraw);
    ro.observe(c);
    return () => ro.disconnect();
  }, [redraw]);

  function update(v: string) {
    setValue(v);
    onChange?.(v !== "");
  }
  function add(e: React.PointerEvent<HTMLCanvasElement>) {
    const box = e.currentTarget.getBoundingClientRect();
    const events = e.nativeEvent.getCoalescedEvents?.() ?? [];
    const stroke = strokes.current[strokes.current.length - 1];
    for (const ev of events.length ? events : [e.nativeEvent]) stroke.push({ x: (ev.clientX - box.left) / box.width, y: (ev.clientY - box.top) / box.width });
    redraw();
  }
  function down(e: React.PointerEvent<HTMLCanvasElement>) {
    if (pointer.current !== null || e.button !== 0) return;
    pointer.current = e.pointerId;
    e.currentTarget.setPointerCapture(e.pointerId);
    strokes.current.push([]);
    add(e);
  }
  function up(e: React.PointerEvent<HTMLCanvasElement>) {
    if (pointer.current !== e.pointerId) return;
    pointer.current = null;
    // Náhodný dotyk alebo bodka ešte nie je podpis.
    const length = strokes.current.reduce((sum, s) => sum + s.reduce((l, p, i) => l + (i ? Math.hypot(p.x - s[i - 1].x, p.y - s[i - 1].y) : 0), 0), 0);
    update(length > 0.15 ? e.currentTarget.toDataURL("image/png") : "");
  }
  function clear() {
    strokes.current = [];
    pointer.current = null;
    redraw();
    update("");
  }

  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center justify-between gap-3">
        <span className="text-sm font-medium text-slate-700">{label}</span>
        <Button type="button" variant="ghost" onClick={clear}>Vymazať podpis</Button>
      </div>
      <div className="relative">
        <canvas ref={canvas} role="img" aria-label={value ? `${label}: podpísané` : `${label}: plocha na podpis prstom, perom alebo myšou`}
          onPointerDown={down} onPointerMove={(e) => { if (pointer.current === e.pointerId) add(e); }} onPointerUp={up} onPointerCancel={up}
          className="block h-48 w-full cursor-crosshair touch-none select-none rounded-lg border-2 border-dashed border-slate-300 bg-white" />
        <div aria-hidden className="pointer-events-none absolute inset-x-6 bottom-10 border-b border-slate-300" />
      </div>
      <p className="text-xs text-slate-500">Podpíšte sa prstom, perom alebo myšou nad čiaru.</p>
      <input type="hidden" name={name} value={value} />
    </div>
  );
}

/** Uložený podpis alebo pečiatka (PNG v base64 z API). */
export function InkImage({ data, alt, className }: { data: string; alt: string; className?: string }) {
  // eslint-disable-next-line @next/next/no-img-element -- malý obrázok priamo z API
  return <img src={`data:image/png;base64,${data}`} alt={alt} className={className} />;
}
