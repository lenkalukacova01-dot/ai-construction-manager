"use client";
import { useEffect, useRef, useState } from "react";
import jsQR from "jsqr";
import { Flashlight, ImageUp } from "lucide-react";

type Detector = { detect(source: CanvasImageSource): Promise<{ rawValue: string }[]> };
type DetectorClass = { new (o: { formats: string[] }): Detector; getSupportedFormats(): Promise<string[]> };
const REPEAT_MS = 3000;

function decode(source: CanvasImageSource, w: number, h: number, canvas: HTMLCanvasElement, max: number): string | null {
  const k = Math.min(1, max / Math.max(w, h));
  canvas.width = Math.round(w * k); canvas.height = Math.round(h * k);
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx || !canvas.width || !canvas.height) return null;
  ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
  const d = ctx.getImageData(0, 0, canvas.width, canvas.height);
  return jsQR(d.data, d.width, d.height)?.data || null;
}

/** Čítačka QR kódov z kamery. Ten istý kód sa niekoľko sekúnd po načítaní ignoruje, aby sa položka nespracovala dvakrát. */
export function Scanner({ paused, onCode }: { paused: boolean; onCode: (text: string) => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [torch, setTorch] = useState<boolean | null>(null);
  const live = useRef({ paused, onCode });
  useEffect(() => { live.current = { paused, onCode }; });
  const last = useRef({ text: "", at: 0 });

  useEffect(() => {
    let stop = false, timer = 0, stream: MediaStream | null = null, detector: Detector | null = null;
    const canvas = document.createElement("canvas");
    async function tick() {
      const v = video.current;
      if (stop || !v) return;
      if (!live.current.paused && v.readyState >= 2 && !document.hidden) {
        let text: string | null = null;
        try {
          if (detector) text = (await detector.detect(v))[0]?.rawValue ?? null;
          else text = decode(v, v.videoWidth, v.videoHeight, canvas, 800);
        } catch { detector = null; }
        if (text && !stop && !live.current.paused) {
          const now = Date.now();
          const again = text === last.current.text && now - last.current.at < REPEAT_MS;
          last.current = { text, at: now };
          if (!again) live.current.onCode(text);
        }
      }
      timer = window.setTimeout(tick, 150);
    }
    (async () => {
      if (!navigator.mediaDevices?.getUserMedia) return setError("Prehliadač nesprístupnil kameru. Použite fotografiu kódu alebo vyhľadanie položky.");
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 } } });
      } catch (e) {
        return setError(e instanceof DOMException && e.name === "NotAllowedError" ? "Kamera nie je povolená. Povoľte ju v nastaveniach prehliadača, alebo položku vyhľadajte." : "Kameru sa nepodarilo spustiť. Položku môžete vyhľadať.");
      }
      if (stop || !video.current) return stream.getTracks().forEach((t) => t.stop());
      const caps = stream.getVideoTracks()[0].getCapabilities?.() as (MediaTrackCapabilities & { torch?: boolean }) | undefined;
      if (caps?.torch) setTorch(false);
      const D = (window as unknown as { BarcodeDetector?: DetectorClass }).BarcodeDetector;
      if (D && (await D.getSupportedFormats().catch(() => [] as string[])).includes("qr_code")) detector = new D({ formats: ["qr_code"] });
      video.current.srcObject = stream;
      await video.current.play().catch(() => undefined);
      tick();
    })();
    const track = () => stream?.getVideoTracks()[0];
    const onTorch = (e: Event) => track()?.applyConstraints({ advanced: [{ torch: (e as CustomEvent<boolean>).detail } as MediaTrackConstraintSet] }).catch(() => undefined);
    window.addEventListener("acm-torch", onTorch);
    return () => { stop = true; clearTimeout(timer); window.removeEventListener("acm-torch", onTorch); stream?.getTracks().forEach((t) => t.stop()); };
  }, []);

  async function fromPhoto(file: File | undefined) {
    if (!file) return;
    try {
      const img = await createImageBitmap(file);
      const text = decode(img, img.width, img.height, document.createElement("canvas"), 1600);
      if (text) onCode(text); else setError("Na fotografii sa nenašiel QR kód.");
    } catch { setError("Fotografiu sa nepodarilo prečítať."); }
  }
  return (
    <div className="relative overflow-hidden rounded-2xl bg-navy-900">
      <video ref={video} muted playsInline aria-label="Obraz z kamery" className="aspect-[4/3] w-full object-cover sm:aspect-video" />
      <div aria-hidden className="pointer-events-none absolute inset-0 grid place-items-center"><span className="h-2/3 max-h-56 aspect-square rounded-2xl border-4 border-white/80" /></div>
      {error && <p role="alert" className="absolute inset-x-3 top-3 rounded-lg bg-surface/95 px-3 py-2 text-sm text-crit-600">{error}</p>}
      <div className="absolute inset-x-3 bottom-3 flex justify-between">
        <label className="flex min-h-11 cursor-pointer items-center gap-2 rounded-full bg-surface/90 px-4 text-sm font-semibold"><ImageUp size={18} />Z fotky<input type="file" accept="image/*" capture="environment" className="sr-only" onChange={(e) => { fromPhoto(e.target.files?.[0]); e.target.value = ""; }} /></label>
        {torch !== null && <button type="button" aria-pressed={torch} onClick={() => { window.dispatchEvent(new CustomEvent("acm-torch", { detail: !torch })); setTorch(!torch); }} className="flex min-h-11 items-center gap-2 rounded-full bg-surface/90 px-4 text-sm font-semibold"><Flashlight size={18} />Svetlo</button>}
      </div>
    </div>
  );
}
