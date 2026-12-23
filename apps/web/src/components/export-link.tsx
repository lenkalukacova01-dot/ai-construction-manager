import type { ReactNode } from "react";

/** Odkaz na stiahnutie súboru. Obyčajné <a>, aby ho Next nenačítal vopred. */
export function ExportLink({ href, children = "Excel" }: { href: string; children?: ReactNode }) {
  return <a className="text-sm font-semibold text-accent-700 hover:underline" href={href}>{children}</a>;
}
