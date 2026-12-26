"use client";
import { useState } from "react";
import { useSearchParams } from "next/navigation";
import { Download, Share2 } from "lucide-react";
import { canShareFile, fetchDrawing, FORMAT_LABEL, saveFile, type DrawingFormat } from "@/lib/drawing-file";
import { Alert, Button, cx } from "./ui";

/** Strana výkresu, ktorú má človek práve otvorenú (editor ju drží v adrese). */
export function useDrawingPage(initial: number): number {
  return Number(useSearchParams().get("page")) || initial;
}

/** Stiahnutie a zdieľanie výkresu s nákresom ako súboru vo zvolenom formáte. */
export function DrawingFile({ base, page: initialPage, pageCount, onePage = false, original = false, canShare = true }: {
  base: string; page: number; pageCount: number; onePage?: boolean; original?: boolean; canShare?: boolean;
}) {
  const current = useDrawingPage(initialPage);
  const page = onePage ? initialPage : Math.min(Math.max(1, current), pageCount);
  const [format, setFormat] = useState<DrawingFormat>("pdf");
  const [whole, setWhole] = useState(false);
  const [resolved, setResolved] = useState(true);
  const [busy, setBusy] = useState<"save" | "share" | null>(null);
  const [prepared, setPrepared] = useState<{ file: File; page: number } | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const ready = prepared?.page === page ? prepared.file : null;      // iná strana potrebuje nový súbor
  const formats: DrawingFormat[] = original ? ["pdf", "jpg", "png", "original"] : ["pdf", "jpg", "png"];
  const choosePage = pageCount > 1 && !onePage && format === "pdf";

  function reset() {
    setPrepared(null);
    setMsg(null);
  }

  async function run(what: "save" | "share") {
    setBusy(what);
    setMsg(null);
    try {
      const file = (what === "share" && ready)
        || await fetchDrawing(base, { format, page: format === "original" || (choosePage && whole) ? null : page, resolved });
      if (what === "save") {
        saveFile(file);
        setMsg({ ok: true, text: `Súbor „${file.name}“ sa sťahuje.` });
      } else if (!canShareFile(file)) {
        saveFile(file);
        setMsg({ ok: true, text: "Tento prehliadač nevie zdieľať súbory. Súbor sa stiahol, priložte ho k e-mailu alebo správe." });
      } else {
        try {
          await navigator.share({ files: [file], title: file.name });
          setPrepared(null);
        } catch (e) {
          // prehliadač dovolí zdieľať iba krátko po ťuknutí; ak príprava trvala dlhšie, stačí ťuknúť znova
          if (e instanceof DOMException && e.name === "NotAllowedError") {
            setPrepared({ file, page });
            setMsg({ ok: true, text: "Súbor je pripravený. Ťuknite na „Zdieľať teraz“." });
          } else if (!(e instanceof DOMException && e.name === "AbortError")) throw e;
        }
      }
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error && e.message && !(e instanceof TypeError) ? e.message : "Súbor sa nepodarilo pripraviť. Skontrolujte pripojenie." });
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-surface p-4 text-sm">
      <h2 className="font-semibold">Stiahnuť alebo zdieľať súbor</h2>
      <fieldset>
        <legend className="mb-1.5 font-medium">Formát</legend>
        <div className="flex flex-wrap gap-2">
          {formats.map((f) => (
            <label key={f} className={cx("inline-flex min-h-11 cursor-pointer items-center rounded-full px-4 font-medium has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-accent-600",
              format === f ? "bg-accent-600 text-on-accent" : "bg-slate-100 text-slate-700 hover:bg-slate-200")}>
              <input type="radio" name="drawing_format" value={f} checked={format === f} onChange={() => { setFormat(f); reset(); }} className="sr-only" />
              {FORMAT_LABEL[f]}
            </label>
          ))}
        </div>
      </fieldset>
      <p className="text-xs text-slate-500">
        {format === "original" ? "Výkres tak, ako bol nahratý, bez nákresu a poznámok."
          : format === "pdf" ? "Výkres s nákresom, na konci je zoznam poznámok. Vhodné na tlač a e-mail."
            : `Obrázok ${pageCount > 1 ? `strany ${page} ` : ""}s nákresom a zoznamom poznámok. Vhodné do správ.`}
      </p>
      {format !== "original" && (
        <div className="flex flex-col gap-2">
          {choosePage && <label className="flex items-center gap-2"><input type="checkbox" checked={whole} onChange={(e) => { setWhole(e.target.checked); reset(); }} /> celý výkres (inak iba strana {page})</label>}
          <label className="flex items-center gap-2"><input type="checkbox" checked={resolved} onChange={(e) => { setResolved(e.target.checked); reset(); }} /> aj vyriešené značky</label>
        </div>
      )}
      <div aria-live="polite">{msg && <Alert tone={msg.ok ? "ok" : "crit"}>{msg.text}</Alert>}</div>
      <div className="flex flex-wrap gap-2">
        <Button type="button" className="flex-1 whitespace-nowrap" disabled={busy !== null} aria-busy={busy === "save"} onClick={() => run("save")}>
          <Download size={18} aria-hidden /> {busy === "save" ? "Pripravujem…" : "Stiahnuť"}
        </Button>
        {canShare && (
          <Button type="button" variant="secondary" className="flex-1 whitespace-nowrap" disabled={busy !== null} aria-busy={busy === "share"} onClick={() => run("share")}>
            <Share2 size={18} aria-hidden /> {busy === "share" ? "Pripravujem…" : ready ? "Zdieľať teraz" : "Zdieľať súbor"}
          </Button>
        )}
      </div>
    </section>
  );
}
