"use client";
import { useEffect, useRef, useState } from "react";
import { cx } from "@/components/ui";

/** Slučka presne nad statickým obrázkom scény. Načíta sa až po stránke a iba ak si používateľ neželá menej pohybu ani dát. */
export function SceneVideo() {
  const ref = useRef<HTMLVideoElement>(null);
  const [src, setSrc] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  useEffect(() => {
    const net = (navigator as Navigator & { connection?: { saveData?: boolean; effectiveType?: string } }).connection;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches || net?.saveData || /2g|3g/.test(net?.effectiveType ?? "")) return;
    let timer: ReturnType<typeof setTimeout>;
    const start = () => { timer = setTimeout(() => setSrc(`/media/slucka-${document.documentElement.dataset.theme === "dark" ? "tmava" : "svetla"}.mp4`), 1500); };
    if (document.readyState === "complete") start(); else addEventListener("load", start, { once: true });
    return () => { removeEventListener("load", start); clearTimeout(timer); };
  }, []);
  // Úsporný režim telefónu môže automatické prehrávanie zakázať; vtedy ostane obrázok.
  useEffect(() => { if (src) ref.current?.play().catch(() => {}); }, [src]);
  if (!src) return null;
  return (
    <video ref={ref} src={src} muted loop playsInline preload="auto" aria-hidden tabIndex={-1} disablePictureInPicture onPlaying={() => setPlaying(true)}
      className={cx("absolute left-[-2.9%] top-[-8.87%] w-[105.85%] max-w-none transition-opacity duration-700 [mask-image:url(/media/slucka-maska.webp)] [mask-size:100%_100%]", playing ? "opacity-100" : "opacity-0")} />
  );
}
