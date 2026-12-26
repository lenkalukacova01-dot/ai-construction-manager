"use client";
import { useEffect, useRef, useState } from "react";
import { CameraOff } from "lucide-react";
import { BigButton } from "./ui";

/** Predná kamera: náhľad, odpočet a automatická snímka. Súbor z tabletu sa vybrať nedá. Bez kamery sa záznam uloží bez fotky. */
export function Camera({ title, onDone, onCancel }: { title: string; onDone: (photo: string | null) => void; onCancel: () => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const done = useRef(false);
  const [left, setLeft] = useState<number | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let stream: MediaStream | null = null, stopped = false;
    const stop = () => { stopped = true; stream?.getTracks().forEach((t) => t.stop()); };
    const guard = window.setTimeout(() => { if (!stream) setFailed(true); }, 8000);
    (async () => {
      try {
        const s = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user", width: { ideal: 1280 }, height: { ideal: 960 } }, audio: false });
        stream = s;
        if (stopped) return stop();
        const v = video.current!;
        v.srcObject = s;
        await v.play();
        setLeft(3);
      } catch { if (!stopped) setFailed(true); }
    })();
    return () => { clearTimeout(guard); stop(); };
  }, []);

  useEffect(() => {
    if (left === null || done.current) return;
    if (left > 0) { const t = window.setTimeout(() => setLeft(left - 1), 800); return () => clearTimeout(t); }
    const v = video.current!;
    done.current = true;
    const scale = Math.min(1, 1024 / Math.max(v.videoWidth, v.videoHeight));
    const c = document.createElement("canvas");
    c.width = Math.round(v.videoWidth * scale); c.height = Math.round(v.videoHeight * scale);
    c.getContext("2d")!.drawImage(v, 0, 0, c.width, c.height);
    onDone(c.width >= 100 && c.height >= 100 ? c.toDataURL("image/jpeg", 0.8) : null);
  }, [left, onDone]);

  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-6 p-6">
      <h1 className="text-3xl font-bold">{title}</h1>
      {failed ? (
        <div className="flex flex-col items-center gap-6 text-center">
          <CameraOff size={72} className="text-slate-400" aria-hidden />
          <p className="max-w-md text-xl text-slate-600">Kamera nefunguje alebo nie je povolená. Záznam sa uloží bez fotografie.</p>
          <BigButton tone="dark" onClick={() => onDone(null)}>Pokračovať bez fotky</BigButton>
        </div>
      ) : (
        <div className="relative overflow-hidden rounded-3xl bg-navy-950 shadow-lg">
          <video ref={video} playsInline muted className="h-[55dvh] w-auto max-w-full -scale-x-100 object-cover" />
          <p className="absolute inset-x-0 bottom-4 text-center text-6xl font-bold text-white drop-shadow-lg" aria-live="polite">{left === null ? "…" : left || "✓"}</p>
        </div>
      )}
      <button type="button" onClick={onCancel} className="min-h-14 px-6 text-xl font-semibold text-slate-600">Zrušiť</button>
    </div>
  );
}
