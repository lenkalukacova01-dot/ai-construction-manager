"use client";
import { ChevronDown } from "lucide-react";
import { useState } from "react";

/** Posledná bunka riadka: na telefóne rozbalí kartu (globals.css, .fold), na počítači je skrytá. */
export function RowToggle() {
  const [open, setOpen] = useState(false);
  return (
    <td className="row-toggle">
      <button type="button" aria-expanded={open} aria-label="Podrobnosti" onClick={() => setOpen(!open)}><ChevronDown size={18} aria-hidden /></button>
    </td>
  );
}
