"use client";
import { useState } from "react";
import { analyzePhoto, decidePhotoFinding, issueFromPhotoFinding } from "@/app/(app)/ai-photo-actions";
import { formatDateTime } from "@/lib/i18n";
import { PHOTO_CATEGORY, PHOTO_SEVERITY, type PhotoAnalysis, type PhotoFinding, type PhotoInfo } from "@/lib/types-ai-photo";
import { Alert, Badge, Button, Input, Select, cx } from "./ui";

const TONE = { critical: "crit", high: "crit", medium: "warn", low: "neutral" } as const;
const BOX = { safety: "#dc2626", quality: "#ea580c", progress: "#2563eb", material: "#16a34a", other: "#64748b" } as const;

/** Fotka s vyznačenými oblasťami návrhov AI a rozhodovaním. Návrhy sú iba podnet – rozhoduje človek. */
export function PhotoAiPanel({ info, projectId, members }: { info: PhotoInfo; projectId: string; members: { user_id: string; name: string }[] }) {
  const [analyses, setAnalyses] = useState(info.analyses);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const [issueFor, setIssueFor] = useState<string | null>(null);
  const current = analyses[0] ?? null;

  function replace(a: PhotoAnalysis) {
    setAnalyses((list) => list.map((x) => (x.id === a.id ? a : x)));
  }

  async function run() {
    setBusy(true);
    setErr(null);
    const r = await analyzePhoto(info.id);
    setBusy(false);
    if (!r.ok) return setErr(r.message);
    setAnalyses((l) => [r.data, ...l]);
  }

  async function decide(f: PhotoFinding, status: PhotoFinding["status"]) {
    setBusy(true);
    const r = await decidePhotoFinding(f.id, status);
    setBusy(false);
    if (!r.ok) return setErr(r.message);
    replace(r.data);
  }

  async function makeIssue(f: PhotoFinding, fd: FormData) {
    setBusy(true);
    const r = await issueFromPhotoFinding(f.id, {
      title: String(fd.get("title") ?? "").trim() || undefined, due_date: String(fd.get("due_date") ?? "") || undefined,
      responsible_user_id: String(fd.get("responsible") ?? "") || undefined,
    });
    setBusy(false);
    if (!r.ok) return setErr(r.message);
    replace(r.data);
    setIssueFor(null);
  }

  const regions = current?.findings.filter((f) => f.region && f.status !== "rejected") ?? [];
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_420px]">
      <figure className="flex flex-col gap-2">
        <div className="relative overflow-hidden rounded-xl border border-slate-200 bg-slate-100">
          {info.url ? (
            <>
              {/* eslint-disable-next-line @next/next/no-img-element -- krátkodobá podpísaná URL z úložiska */}
              <img src={info.url} alt={info.caption ?? info.file_name} className="block w-full" />
              <svg viewBox="0 0 1 1" preserveAspectRatio="none" className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden>
                {regions.map((f) => (
                  <rect key={f.id} x={f.region!.x1} y={f.region!.y1} width={f.region!.x2 - f.region!.x1} height={f.region!.y2 - f.region!.y1}
                    fill={hover === f.id ? `${BOX[f.category]}33` : "none"} stroke={BOX[f.category]} strokeWidth={hover === f.id ? 4 : 2.5}
                    vectorEffect="non-scaling-stroke" strokeDasharray={f.status === "proposed" ? "6 4" : undefined} />
                ))}
              </svg>
            </>
          ) : <div className="flex aspect-[4/3] items-center justify-center text-sm text-slate-500">Náhľad nie je dostupný.</div>}
        </div>
        <figcaption className="text-sm text-slate-600">{info.caption ?? info.file_name} · {info.author_name ?? "—"} · {formatDateTime(info.created_at)}</figcaption>
      </figure>

      <section className="flex flex-col gap-4">
        <div className="rounded-xl border border-slate-200 bg-surface p-4">
          <h2 className="font-semibold">AI kontrola fotky</h2>
          <p className="mt-1 text-sm text-slate-600">AI navrhne možné nedostatky kvality a BOZP. Každý návrh treba overiť na mieste a potvrdiť alebo zamietnuť.</p>
          {err && <div className="mt-3"><Alert tone="crit">{err}</Alert></div>}
          {!info.vision_ready && <div className="mt-3"><Alert tone="warn">Zvolený poskytovateľ AI nevie čítať obrázky. Správca môže v Nastavenia → AI zvoliť Google Gemini, OpenAI alebo Mistral.</Alert></div>}
          {info.can_analyze && info.vision_ready && (
            <Button type="button" className="mt-3" disabled={busy} aria-busy={busy} onClick={run}>{busy ? "Analyzujem…" : current ? "Analyzovať znova" : "Analyzovať fotku"}</Button>
          )}
        </div>

        {current && (
          <div className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-surface p-4 text-sm">
            <p className="text-xs text-slate-500">{formatDateTime(current.created_at)} · {current.created_by_name} · {current.provider}{current.model ? ` / ${current.model}` : ""}</p>
            {current.status === "error" && <Alert tone="crit">{current.message ?? "Analýza zlyhala."}</Alert>}
            {current.summary && <p>{current.summary}</p>}
            {current.status === "ok" && current.message && <Alert tone="info">{current.message}</Alert>}
            {current.status === "ok" && current.findings.length === 0 && <p className="text-slate-500">AI na fotke nenašla nič podozrivé. To neznamená, že je všetko v poriadku.</p>}
            <ul className="flex flex-col gap-2">
              {current.findings.map((f) => (
                <li key={f.id} onMouseEnter={() => setHover(f.id)} onMouseLeave={() => setHover(null)}
                  className={cx("rounded-lg border p-3", f.status === "rejected" ? "border-slate-100 opacity-60" : "border-slate-200")}>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="h-3 w-3 rounded-sm" style={{ background: BOX[f.category] }} aria-hidden />
                    <span className="font-medium">{f.label}</span>
                    <Badge>{PHOTO_CATEGORY[f.category]}</Badge>
                    {f.severity && <Badge tone={TONE[f.severity]}>{PHOTO_SEVERITY[f.severity]}</Badge>}
                    {f.status !== "proposed" && <Badge tone={f.status === "confirmed" ? "ok" : "neutral"}>{f.status === "confirmed" ? "potvrdené" : "zamietnuté"}</Badge>}
                  </div>
                  {f.description && <p className="mt-1 text-slate-700">{f.description}</p>}
                  <p className="mt-1 text-xs text-slate-500">Istota AI: {Math.round(f.confidence * 100)} %{f.decided_by_name ? ` · rozhodol(a) ${f.decided_by_name}` : ""}</p>
                  {f.issue_id && <a href={`/projects/${projectId}/quality`} className="mt-1 inline-block text-accent-700 underline">Zapísaný nedostatok</a>}
                  {current.can_decide && !f.issue_id && (
                    <div className="mt-2 flex flex-wrap gap-2">
                      {f.status !== "confirmed" && <Button type="button" variant="secondary" disabled={busy} onClick={() => decide(f, "confirmed")}>Potvrdiť</Button>}
                      {f.status !== "rejected" && <Button type="button" variant="secondary" disabled={busy} onClick={() => decide(f, "rejected")}>Zamietnuť</Button>}
                      {f.status !== "proposed" && <Button type="button" variant="ghost" disabled={busy} onClick={() => decide(f, "proposed")}>Vrátiť</Button>}
                      {(f.category === "safety" || f.category === "quality") && f.status !== "rejected" && (
                        <Button type="button" disabled={busy} onClick={() => setIssueFor(issueFor === f.id ? null : f.id)}>Zapísať nedostatok</Button>
                      )}
                    </div>
                  )}
                  {issueFor === f.id && (
                    <form className="mt-3 flex flex-col gap-2 border-t border-slate-100 pt-3" onSubmit={(e) => { e.preventDefault(); void makeIssue(f, new FormData(e.currentTarget)); }}>
                      <Input name="title" defaultValue={f.label} maxLength={200} aria-label="Názov nedostatku" />
                      <div className="grid grid-cols-2 gap-2">
                        <Select name="responsible" defaultValue="" aria-label="Zodpovedný"><option value="">Bez zodpovedného</option>{members.map((m) => <option key={m.user_id} value={m.user_id}>{m.name}</option>)}</Select>
                        <Input name="due_date" type="date" aria-label="Termín odstránenia" />
                      </div>
                      <Button type="submit" disabled={busy}>Zapísať nedostatok</Button>
                    </form>
                  )}
                </li>
              ))}
            </ul>
            <p className="text-xs text-slate-500">{current.disclaimer}</p>
          </div>
        )}
        {analyses.length > 1 && <p className="text-xs text-slate-500">Starších analýz: {analyses.length - 1}. Zobrazuje sa najnovšia.</p>}
      </section>
    </div>
  );
}
