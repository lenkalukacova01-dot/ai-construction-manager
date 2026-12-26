"use client";
import { usePathname } from "next/navigation";
import { ModuleIcon } from "./module-icon";

// Prvá zhoda vyhráva; časti projektu a konkrétne podstránky sú pred modulmi.
const ICONS: [RegExp, string][] = [
  [/^\/projects\/[^/]+\/(budget|costs|economics|forecast|what-if)/, "cash-flow"],
  [/^\/projects\/[^/]+\/invoices|^\/invoices/, "faktury"],
  [/^\/projects\/[^/]+\/orders|^\/orders/, "objednavky"],
  [/^\/projects\/[^/]+\/(attendance)|^\/attendance/, "dochadzka"],
  [/^\/projects\/[^/]+\/schedule|^\/leave/, "nepritomnosti"],
  [/^\/projects\/[^/]+\/(quality|safety)|^\/quality/, "kvalita"],
  [/^\/projects\/[^/]+\/(passport|bim)|^\/passports/, "pasy-budov"],
  [/^\/projects\/[^/]+\/logistics|^\/fleet/, "vozovy-park"],
  [/^\/projects\/[^/]+\/tasks|^\/approvals|^\/notifications/, "caka-na-mna"],
  [/^\/projects\/[^/]+\/(changes|documents)|^\/settings\/workflows/, "postupy"],
  [/^\/stock/, "sklad"], [/^\/suppliers/, "dodavatelia"], [/^\/employees/, "zamestnanci"], [/^\/cash-flow/, "cash-flow"],
  [/^\/chat/, "chat"], [/^\/ai/, "ai"], [/^\/audit/, "audit"], [/^\/settings\/users/, "pouzivatelia"], [/^\/settings\/ai/, "nastavenie-ai"], [/^\/settings/, "firma"],
];

/** Obrázok prázdneho stavu: 3D ikona modulu, v ktorom používateľ práve je. */
export function EmptyIcon() {
  const path = usePathname();
  return <ModuleIcon name={ICONS.find(([re]) => re.test(path))?.[1] ?? "projekty"} size={88} />;
}
