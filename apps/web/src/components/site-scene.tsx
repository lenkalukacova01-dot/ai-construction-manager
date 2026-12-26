"use client";
import dynamic from "next/dynamic";
import { Component, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { cx } from "./ui";

const Canvas3D = dynamic(() => import("./site-scene-canvas"), { ssr: false });

/** Zariadenie, ktoré 3D zvládne bez sekania a používateľ si neželá menej pohybu ani menej dát. */
function capable() {
  const nav = navigator as Navigator & { deviceMemory?: number; connection?: { saveData?: boolean; effectiveType?: string } };
  if (matchMedia("(prefers-reduced-motion: reduce)").matches || nav.connection?.saveData || /2g|3g/.test(nav.connection?.effectiveType ?? "")) return false;
  if ((nav.deviceMemory ?? 8) < 4 || (nav.hardwareConcurrency ?? 8) < 4) return false;
  try {
    const gl = document.createElement("canvas").getContext("webgl2", { failIfMajorPerformanceCaveat: true });
    if (!gl) return false;
    const info = gl.getExtension("WEBGL_debug_renderer_info");
    const card = String(gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER));
    gl.getExtension("WEBGL_lose_context")?.loseContext();
    return !/swiftshader|llvmpipe|softpipe|basic render|software/i.test(card);   // bez grafickej karty by 3D zaťažilo procesor
  } catch { return false; }
}

class Fallback extends Component<{ children: ReactNode; onError: () => void }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch() { this.props.onError(); }
  render() { return this.state.failed ? null : this.props.children; }
}

/** Ilustračná scéna stavby (className musí určiť polohu): najprv obrázok, potom na schopnom zariadení živý 3D model. */
export function SiteScene({ className }: { className: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const [load, setLoad] = useState(false);
  const [visible, setVisible] = useState(false);
  const [ready, setReady] = useState(false);
  const [slow, setSlow] = useState(false);
  const onReady = useCallback(() => setReady(true), []);
  useEffect(() => {
    if (!ref.current || !capable()) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const io = new IntersectionObserver(([e]) => {
      setVisible(e.isIntersecting);
      if (e.isIntersecting) timer ??= setTimeout(() => setLoad(true), 1200);   // až po vykreslení stránky
    });
    io.observe(ref.current);
    return () => { io.disconnect(); clearTimeout(timer); };
  }, []);
  return (
    <div ref={ref} aria-hidden className={className}>
      {/* eslint-disable-next-line @next/next/no-img-element -- vopred zmenšené WebP */}
      <img src="/media/stavba-mala.webp" alt="" width={760} height={683} fetchPriority="high" decoding="async" className={cx("h-full w-full object-contain transition-opacity duration-500", ready && !slow && "opacity-0")} />
      {load && !slow && <div className={cx("absolute inset-0 transition-opacity duration-500", ready ? "opacity-100" : "opacity-0")}>
        <Fallback onError={() => setReady(false)}><Canvas3D playing={visible} onReady={onReady} onSlow={() => setSlow(true)} /></Fallback>
      </div>}
    </div>
  );
}
