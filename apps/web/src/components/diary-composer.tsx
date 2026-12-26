"use client";
import { useState } from "react";
import { Keyboard, Mic } from "lucide-react";
import type { VoiceInfo } from "@/lib/types-diary-voice";
import { DiaryForm } from "./diary-form";
import { DiaryVoice } from "./diary-voice";
import { cx } from "./ui";

/** Nový denný záznam: hlasom alebo ručne, podľa situácie. Prepnutím sa rozpísaný text nestratí. */
export function DiaryComposer({ projectId, voice, people, phone }: { projectId: string; phone: { key: string; project: string }; voice: VoiceInfo; people: { user_id: string; full_name: string }[] }) {
  const [mode, setMode] = useState<"voice" | "manual">("manual");
  const tab = (m: typeof mode, label: string, Icon: typeof Mic) => (
    <button type="button" aria-pressed={mode === m} onClick={() => setMode(m)}
      className={cx("inline-flex min-h-11 flex-1 items-center justify-center gap-2 rounded-lg px-4 text-sm font-semibold transition sm:flex-none",
        mode === m ? "bg-surface text-accent-700 shadow-sm" : "text-slate-600 hover:text-slate-900")}>
      <Icon className="h-4 w-4" aria-hidden /> {label}
    </button>
  );
  return (
    <div className="flex flex-col gap-5">
      <div role="group" aria-label="Spôsob zápisu" className="flex gap-1 self-stretch rounded-xl bg-slate-100 p-1 sm:self-start">
        {tab("voice", "Nadiktovať", Mic)}
        {tab("manual", "Písať ručne", Keyboard)}
      </div>
      <div hidden={mode !== "voice"}><DiaryVoice projectId={projectId} info={voice} people={people} visible={mode === "voice"} /></div>
      <div hidden={mode !== "manual"}><DiaryForm projectId={projectId} phone={phone} /></div>
    </div>
  );
}
