"use client";
import { Monitor, Moon, Sun } from "lucide-react";
import { useSyncExternalStore } from "react";
import { cx } from "./ui";

type Theme = "light" | "dark" | "system";
const KEY = "acm-theme";
const OPTIONS = [["light", "Svetlý", Sun], ["dark", "Tmavý", Moon], ["system", "Podľa zariadenia", Monitor]] as const;
const listeners = new Set<() => void>();

function read(): Theme {
  try {
    const v = localStorage.getItem(KEY);
    return v === "dark" || v === "system" ? v : "light";
  } catch { return "light"; }
}
function choose(t: Theme) {
  try { localStorage.setItem(KEY, t); } catch { /* voľba platí iba do obnovenia stránky */ }
  const dark = t === "dark" || (t === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  listeners.forEach((l) => l());
}
function subscribe(l: () => void) {
  listeners.add(l);
  return () => { listeners.delete(l); };
}

export function ThemeSwitch() {
  const theme = useSyncExternalStore(subscribe, read, () => "light" as Theme);
  return (
    <fieldset className="px-3 py-2">
      <legend className="mb-1.5 text-xs text-slate-500">Vzhľad aplikácie</legend>
      <div className="grid grid-cols-3 gap-1 rounded-lg bg-slate-100 p-1">
        {OPTIONS.map(([id, label, Icon]) => (
          <button key={id} type="button" aria-pressed={theme === id} aria-label={label} title={label} onClick={() => choose(id)}
            className={cx("flex min-h-10 items-center justify-center rounded-lg", theme === id ? "bg-surface text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-900")}><Icon size={18} aria-hidden /></button>
        ))}
      </div>
    </fieldset>
  );
}
