/** Výkres s nákresom ako súbor: stiahnutie, systémové zdieľanie a príloha do chatu. Súbor vždy vytvorí server. */
export type DrawingFormat = "pdf" | "jpg" | "png" | "original";

export const FORMAT_LABEL: Record<DrawingFormat, string> = { pdf: "PDF", jpg: "JPG", png: "PNG", original: "Pôvodný súbor" };

export async function fetchDrawing(base: string, o: { format: DrawingFormat; page: number | null; resolved: boolean }): Promise<File> {
  const q = new URLSearchParams({ format: o.format });
  if (o.page) q.set("page", String(o.page));
  if (!o.resolved) q.set("resolved", "false");
  const res = await fetch(`${base}?${q}`);
  if (!res.ok || res.redirected) throw new Error((!res.redirected && (await res.text())) || "Súbor sa nepodarilo pripraviť.");
  const name = /filename\*=UTF-8''([^;]+)/.exec(res.headers.get("Content-Disposition") ?? "")?.[1];
  const blob = await res.blob();
  return new File([blob], name ? decodeURIComponent(name) : `vykres.${o.format === "original" ? "pdf" : o.format}`, { type: blob.type });
}

export function saveFile(file: File) {
  const url = URL.createObjectURL(file);
  const a = document.createElement("a");
  a.href = url;
  a.download = file.name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export const canShareFile = (file: File) => typeof navigator.canShare === "function" && navigator.canShare({ files: [file] });
