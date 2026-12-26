"use client";
import { Eye, EyeOff } from "lucide-react";
import { useState, type ComponentProps } from "react";
import { Input } from "./ui";

export function PasswordInput(p: Omit<ComponentProps<typeof Input>, "type">) {
  const [shown, setShown] = useState(false);
  return (
    <div className="relative">
      <Input {...p} type={shown ? "text" : "password"} className="pr-12" autoCapitalize="none" spellCheck={false} />
      <button type="button" aria-label={shown ? "Skryť heslo" : "Zobraziť heslo"} aria-pressed={shown} onClick={() => setShown(!shown)}
        className="absolute inset-y-0 right-0 grid w-12 place-items-center rounded-lg text-slate-500 hover:text-slate-900">
        {shown ? <EyeOff size={18} aria-hidden /> : <Eye size={18} aria-hidden />}
      </button>
    </div>
  );
}
