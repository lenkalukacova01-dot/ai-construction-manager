/** Zvuk pre denník hlasom: nahrávanie s prevodom na WAV (16 kHz, mono) a rozpoznávanie reči v prehliadači. */
const RATE = 16000;

export type Recorder = { stop: () => Promise<Blob>; cancel: () => void };

export async function startRecorder(): Promise<Recorder> {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
  const release = () => stream.getTracks().forEach((t) => t.stop());
  let rec: MediaRecorder;
  try {
    rec = new MediaRecorder(stream);
    rec.start();
  } catch (e) {
    release();
    throw e;
  }
  const chunks: Blob[] = [];
  rec.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
  return {
    stop: () => new Promise((resolve, reject) => {
      const finish = () => { release(); toWav(new Blob(chunks, { type: rec.mimeType })).then(resolve, reject); };
      // Hovor alebo iná aplikácia mohli nahrávanie už ukončiť.
      if (rec.state === "inactive") return finish();
      rec.onstop = finish;
      rec.stop();
    }),
    cancel: () => { if (rec.state !== "inactive") rec.stop(); release(); },
  };
}

/** Každý prehliadač nahráva v inom formáte; WAV prečítajú všetci poskytovatelia. */
async function toWav(blob: Blob): Promise<Blob> {
  const ctx = new AudioContext();
  let audio: AudioBuffer;
  try {
    audio = await ctx.decodeAudioData(await blob.arrayBuffer());
  } finally {
    void ctx.close();
  }
  const off = new OfflineAudioContext(1, Math.max(1, Math.ceil(audio.duration * RATE)), RATE);
  const src = off.createBufferSource();
  src.buffer = audio;
  src.connect(off.destination);
  src.start();
  const pcm = (await off.startRendering()).getChannelData(0);
  const v = new DataView(new ArrayBuffer(44 + pcm.length * 2));
  const tag = (o: number, s: string) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  tag(0, "RIFF"); v.setUint32(4, 36 + pcm.length * 2, true); tag(8, "WAVEfmt ");
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, RATE, true);
  v.setUint32(28, RATE * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); tag(36, "data"); v.setUint32(40, pcm.length * 2, true);
  for (let i = 0; i < pcm.length; i++) v.setInt16(44 + i * 2, Math.max(-1, Math.min(1, pcm[i])) * 0x7fff, true);
  return new Blob([v], { type: "audio/wav" });
}

// ------------------------------------------------------------ rozpoznávanie v prehliadači (bez kľúča)
type RecognitionResult = { isFinal: boolean; 0: { transcript: string } };
type Recognition = {
  lang: string; continuous: boolean; interimResults: boolean; start: () => void; stop: () => void; abort: () => void;
  onresult: ((e: { results: ArrayLike<RecognitionResult> }) => void) | null; onerror: ((e: { error: string }) => void) | null; onend: (() => void) | null;
};
function recognitionClass(): (new () => Recognition) | undefined {
  const w = window as unknown as Record<string, new () => Recognition>;
  return w.SpeechRecognition ?? w.webkitSpeechRecognition;
}
export const canRecognize = () => typeof window !== "undefined" && !!recognitionClass();
export const canRecord = () => typeof window !== "undefined" && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== "undefined";

/** Počúva po vetách a po každej začne znova: nepretržitý režim na Androide opakuje text a na iPhone sa sám zastavuje. */
export function startRecognition(lang: string, on: { final: (t: string) => void; interim: (t: string) => void; end: (error?: string) => void }) {
  const Cls = recognitionClass();
  if (!Cls) throw new Error("unsupported");
  let active = true;
  let error: string | undefined;
  let quickEnds = 0;
  const listen = () => {
    const r = new Cls();
    const began = Date.now();
    let pending = "";
    r.lang = lang; r.continuous = false; r.interimResults = true;
    r.onresult = (e) => {
      const last = e.results[e.results.length - 1];
      const text = Array.from(e.results).map((x) => x[0].transcript).join(" ").trim();
      pending = last.isFinal ? "" : text;
      if (last.isFinal) on.final(text);
      on.interim(pending);
    };
    r.onerror = (e) => { if (!["no-speech", "aborted"].includes(e.error)) { error = e.error; active = false; } };
    r.onend = () => {
      if (pending) { on.final(pending); on.interim(""); }
      // Ak sa počúvanie stále hneď ukončí, nemá zmysel ho donekonečna spúšťať.
      quickEnds = Date.now() - began < 400 ? quickEnds + 1 : 0;
      if (quickEnds >= 5) { active = false; error = "audio-capture"; }
      if (active) current = listen(); else on.end(error);
    };
    r.start();
    return r;
  };
  let current = listen();
  return { stop: () => { active = false; current.stop(); }, cancel: () => { active = false; on.end = () => {}; on.final = () => {}; current.abort(); } };
}
