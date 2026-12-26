"use client";
import { useCallback, useMemo, useRef, useState } from "react";
import {
  carryMarkups, completeMarkupPhoto, createMarkup, deleteMarkup, issueFromMarkup, startMarkupPhoto, taskFromMarkup, updateMarkup,
} from "@/app/(app)/markup-actions";
import { KIND_LABEL, MARKUP_COLORS, type Geometry, type Markup, type MarkupKind } from "@/lib/types-markup";
import { MarkupShape } from "./markup-shapes";
import { Alert, Badge, Button, Input, Select, cx } from "./ui";

type Tool = "select" | MarkupKind;
const TOOLS: { id: Tool; label: string; icon: string }[] = [
  { id: "select", label: "Výber", icon: "↖" }, { id: "arrow", label: "Šípka", icon: "➝" }, { id: "cloud", label: "Oblak", icon: "☁" },
  { id: "rect", label: "Obdĺžnik", icon: "▭" }, { id: "text", label: "Text", icon: "T" }, { id: "pin", label: "Špendlík s poznámkou", icon: "📍" },
  { id: "freehand", label: "Voľná čiara", icon: "✎" },
];
const PHOTO_TYPES = ["image/jpeg", "image/png"];

export type EditorProps = {
  projectId: string; documentId: string; versionId: string; versionNo: number; pageCount: number; initialPage: number;
  markups: Markup[]; olderVersions: { id: string; version_no: number }[]; canIssue: boolean; canTask: boolean;
  members: { user_id: string; name: string }[];
};

const clamp = (v: number) => Math.min(1, Math.max(0, Math.round(v * 100000) / 100000));

export function MarkupEditor(p: EditorProps) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [markups, setMarkups] = useState(p.markups);
  const [page, setPage] = useState(p.initialPage);
  const [size, setSize] = useState<{ w: number; h: number } | null>(null);
  const [tool, setTool] = useState<Tool>("cloud");
  const [color, setColor] = useState<string>(MARKUP_COLORS[0]);
  const [note, setNote] = useState("");
  const [zoom, setZoom] = useState(1);
  // Obrázok sa môže načítať skôr, než stránka ožije; udalosť load by vtedy neprišla a značky by sa nezobrazili.
  const loaded = useCallback((img: HTMLImageElement | null) => {
    if (img?.complete && img.naturalWidth) setSize({ w: img.naturalWidth, h: img.naturalHeight });
  }, []);
  const [draft, setDraft] = useState<{ kind: MarkupKind; geometry: Geometry } | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [showResolved, setShowResolved] = useState(true);

  const onPage = useMemo(() => markups.filter((m) => m.page === page && (showResolved || m.status === "open")), [markups, page, showResolved]);
  const numbers = useMemo(() => new Map(markups.filter((m) => m.page === page).map((m, i) => [m.id, i + 1])), [markups, page]);
  const sel = markups.find((m) => m.id === selected) ?? null;

  function goPage(n: number) {
    setPage(n);
    setSize(null);
    setSelected(null);
    const u = new URL(window.location.href);
    u.searchParams.set("page", String(n));
    window.history.replaceState(null, "", u);
  }

  function point(e: React.PointerEvent): [number, number] {
    const r = svgRef.current!.getBoundingClientRect();
    return [clamp((e.clientX - r.left) / r.width), clamp((e.clientY - r.top) / r.height)];
  }

  function replace(m: Markup) {
    setMarkups((all) => all.map((x) => (x.id === m.id ? m : x)));
  }

  async function save(kind: MarkupKind, geometry: Geometry) {
    if (kind === "text" && !note.trim()) {
      setMsg({ ok: false, text: "Pre textovú značku najprv napíšte text do poľa „Text / poznámka“." });
      return;
    }
    setBusy(true);
    const r = await createMarkup(p.versionId, { page, kind, geometry, color, text: note.trim() || null });
    setBusy(false);
    if (!r.ok) return setMsg({ ok: false, text: r.message });
    setMarkups((all) => [...all, r.data]);
    setSelected(r.data.id);
    setMsg(null);
    if (kind === "text" || kind === "pin") setNote("");
  }

  function down(e: React.PointerEvent<SVGSVGElement>) {
    if (tool === "select" || busy) return;
    const [x, y] = point(e);
    if (tool === "text" || tool === "pin") {
      void save(tool, { x, y, ...(tool === "text" ? { size: 16 } : {}) });
      return;
    }
    e.currentTarget.setPointerCapture(e.pointerId);
    setDraft(tool === "freehand" ? { kind: tool, geometry: { points: [[x, y]] } } : { kind: tool, geometry: { x1: x, y1: y, x2: x, y2: y } });
  }

  function move(e: React.PointerEvent<SVGSVGElement>) {
    if (!draft) return;
    const [x, y] = point(e);
    const g = draft.geometry;
    if ("points" in g) {
      const last = g.points[g.points.length - 1];
      if (Math.hypot(last[0] - x, last[1] - y) > 0.004 && g.points.length < 500) setDraft({ ...draft, geometry: { points: [...g.points, [x, y]] } });
    } else if ("x1" in g) setDraft({ ...draft, geometry: { ...g, x2: x, y2: y } });
  }

  function up() {
    if (!draft) return;
    const { kind, geometry: g } = draft;
    setDraft(null);
    if ("points" in g ? g.points.length < 2 : "x1" in g && Math.hypot(g.x2 - g.x1, g.y2 - g.y1) < 0.01) return;   // náhodné kliknutie
    void save(kind, g);
  }

  async function patch(m: Markup, body: Parameters<typeof updateMarkup>[1]) {
    setBusy(true);
    const r = await updateMarkup(m.id, body);
    setBusy(false);
    if (!r.ok) return setMsg({ ok: false, text: r.message });
    replace(r.data);
  }

  async function remove(m: Markup) {
    if (!window.confirm("Zmazať značku?")) return;
    const r = await deleteMarkup(m.id);
    if (!r.ok) return setMsg({ ok: false, text: r.message });
    setMarkups((all) => all.filter((x) => x.id !== m.id));
    setSelected(null);
  }

  async function photo(m: Markup, file: File | undefined) {
    if (!file) return;
    if (!PHOTO_TYPES.includes(file.type) || file.size > 15 * 1024 * 1024) return setMsg({ ok: false, text: "Fotka musí byť JPEG alebo PNG do 15 MB." });
    setBusy(true);
    try {
      const t = await startMarkupPhoto(m.id, file.type, file.size);
      if (!t.ok) return setMsg({ ok: false, text: t.message });
      const put = await fetch(t.data.upload_url, { method: t.data.method, headers: t.data.headers, body: file });
      if (!put.ok) return setMsg({ ok: false, text: "Úložisko fotku neprijalo." });
      const fin = await completeMarkupPhoto(m.id);
      if (!fin.ok) return setMsg({ ok: false, text: fin.message });
      replace(fin.data);
      setMsg({ ok: true, text: "Fotka je pripojená k značke." });
    } catch {
      setMsg({ ok: false, text: "Nahrávanie fotky zlyhalo." });
    } finally {
      setBusy(false);
    }
  }

  async function link(m: Markup, fd: FormData, what: "issue" | "task") {
    const title = String(fd.get("title") ?? "").trim();
    if (title.length < 3) return setMsg({ ok: false, text: "Zadajte názov (aspoň 3 znaky)." });
    setBusy(true);
    const r = what === "issue"
      ? await issueFromMarkup(m.id, { title, category: fd.get("category") === "safety" ? "safety" : "quality", severity: String(fd.get("severity") ?? "medium") })
      : await taskFromMarkup(m.id, { title, priority: String(fd.get("priority") ?? "normal"), assignee_id: String(fd.get("assignee") ?? "") || null });
    setBusy(false);
    if (!r.ok) return setMsg({ ok: false, text: r.message });
    replace(r.data);
    setMsg({ ok: true, text: what === "issue" ? "Nedostatok bol zapísaný a prepojený so značkou." : "Úloha bola zadaná a prepojená so značkou." });
  }

  async function carry(fd: FormData) {
    const from = String(fd.get("from") ?? "");
    setBusy(true);
    const r = await carryMarkups(p.versionId, from, fd.get("include_resolved") === "on");
    setBusy(false);
    if (!r.ok) return setMsg({ ok: false, text: r.message });
    setMsg({ ok: true, text: `Prenesené značky z verzie ${r.data.from_version_no}: ${r.data.copied}` + (r.data.skipped ? `, preskočené (strana už neexistuje): ${r.data.skipped}.` : ".") });
    window.location.reload();
  }

  return (
    <div className="grid gap-4 xl:grid-cols-[1fr_340px]">
      <div className="flex min-w-0 flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 bg-surface p-2" role="toolbar" aria-label="Nástroje značenia">
          {TOOLS.map((t) => (
            <button key={t.id} type="button" title={t.label} aria-label={t.label} aria-pressed={tool === t.id} onClick={() => setTool(t.id)}
              className={cx("h-10 min-w-10 rounded-lg px-2 text-lg", tool === t.id ? "bg-accent-600 text-on-accent" : "hover:bg-slate-100")}>{t.icon}</button>
          ))}
          <span className="mx-1 h-6 w-px bg-slate-200" />
          {MARKUP_COLORS.map((c) => (
            <button key={c} type="button" aria-label={`Farba ${c}`} aria-pressed={color === c} onClick={() => setColor(c)}
              className={cx("h-7 w-7 rounded-full border-2", color === c ? "border-navy-900" : "border-white")} style={{ background: c }} />
          ))}
          <span className="mx-1 h-6 w-px bg-slate-200" />
          <Input aria-label="Text / poznámka" placeholder="Text / poznámka" value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} className="h-10 w-56" />
          <span className="ml-auto flex items-center gap-1">
            <Button type="button" variant="secondary" aria-label="Oddialiť" onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))}>−</Button>
            <span className="w-12 text-center text-sm tabular-nums">{Math.round(zoom * 100)} %</span>
            <Button type="button" variant="secondary" aria-label="Priblížiť" onClick={() => setZoom((z) => Math.min(4, z + 0.25))}>+</Button>
          </span>
        </div>
        {msg && <Alert tone={msg.ok ? "ok" : "crit"}>{msg.text}</Alert>}
        <p className="text-xs text-slate-500">
          {tool === "select" ? "Kliknutím na značku ju vyberiete." : tool === "text" || tool === "pin"
            ? "Napíšte text alebo poznámku a kliknite do výkresu." : "Ťahaním myšou alebo prstom nakreslite značku."}
        </p>
        <div tabIndex={0} role="region" aria-label="Výkres" className="max-h-[75vh] overflow-auto rounded-xl border border-slate-200 bg-slate-100">
          <div className="relative" style={{ width: `${zoom * 100}%` }}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img key={page} src={`/projects/${p.projectId}/documents/${p.documentId}/markup/img/${p.versionId}/${page}`} alt={`Strana ${page} výkresu`}
              className="block w-full select-none" draggable={false} ref={loaded} onLoad={(e) => loaded(e.currentTarget)} />
            {size && (
              <svg ref={svgRef} viewBox={`0 0 ${size.w} ${size.h}`} className={cx("absolute inset-0 h-full w-full touch-none", tool !== "select" && "cursor-crosshair")}
                onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={() => setDraft(null)}>
                {onPage.map((m) => (
                  <g key={m.id} onPointerDown={(e) => { if (tool === "select") { e.stopPropagation(); setSelected(m.id); } }}
                    style={{ cursor: tool === "select" ? "pointer" : undefined }}>
                    <MarkupShape kind={m.kind} geometry={m.geometry} color={m.color} text={m.text} w={size.w} h={size.h}
                      resolved={m.status === "resolved"} selected={m.id === selected} label={numbers.get(m.id)} />
                  </g>
                ))}
                {draft && <MarkupShape kind={draft.kind} geometry={draft.geometry} color={color} w={size.w} h={size.h} />}
              </svg>
            )}
          </div>
        </div>
        {p.pageCount > 1 && (
          <nav className="flex items-center justify-center gap-2" aria-label="Strany výkresu">
            <Button type="button" variant="secondary" disabled={page <= 1} onClick={() => goPage(page - 1)}>Predchádzajúca</Button>
            <span className="text-sm">Strana {page} / {p.pageCount}</span>
            <Button type="button" variant="secondary" disabled={page >= p.pageCount} onClick={() => goPage(page + 1)}>Ďalšia</Button>
          </nav>
        )}
      </div>

      <aside className="flex flex-col gap-4">
        <section className="rounded-xl border border-slate-200 bg-surface p-4">
          <div className="mb-2 flex items-center justify-between">
            <h2 className="font-semibold">Značky na strane {page}</h2>
            <label className="flex items-center gap-1 text-xs"><input type="checkbox" checked={showResolved} onChange={(e) => setShowResolved(e.target.checked)} /> aj vyriešené</label>
          </div>
          {onPage.length === 0 ? <p className="text-sm text-slate-500">Zatiaľ žiadne značky.</p> : (
            <ol className="flex flex-col gap-1">
              {onPage.map((m) => (
                <li key={m.id}>
                  <button type="button" onClick={() => { setSelected(m.id); setTool("select"); }}
                    className={cx("w-full rounded-lg px-2 py-1.5 text-left text-sm", m.id === selected ? "bg-accent-50 ring-1 ring-accent-600" : "hover:bg-slate-50")}>
                    <span className="mr-2 inline-flex h-5 w-5 items-center justify-center rounded-full bg-navy-900 text-xs text-white">{numbers.get(m.id)}</span>
                    <span style={{ color: m.color }}>■</span> {KIND_LABEL[m.kind]}{m.text ? `: ${m.text.slice(0, 40)}` : ""}
                    {m.status === "resolved" && <> <Badge tone="ok">vyriešená</Badge></>}
                    {m.photo_url && " 📷"}{m.issue_id && " ⚠"}{m.task_id && " ☑"}
                  </button>
                </li>
              ))}
            </ol>
          )}
        </section>

        {sel && (
          <section className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-surface p-4 text-sm">
            <h2 className="font-semibold">{KIND_LABEL[sel.kind]} č. {numbers.get(sel.id)}</h2>
            <p className="text-xs text-slate-500">{sel.created_by_name ?? "používateľ"}{sel.carried_from ? " · prenesená zo staršej verzie" : ""}</p>
            {sel.text && <p className="whitespace-pre-wrap">{sel.text}</p>}
            {sel.photo_url && (
              <a href={sel.photo_url} target="_blank" rel="noreferrer">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={sel.photo_url} alt="Fotka pri značke" className="max-h-48 rounded-lg border border-slate-200" />
              </a>
            )}
            {sel.issue_id && <a className="text-accent-700 underline" href={`/projects/${p.projectId}/quality`}>Nedostatok ({sel.issue_status})</a>}
            {sel.task_id && <a className="text-accent-700 underline" href={`/projects/${p.projectId}/tasks`}>Úloha ({sel.task_status})</a>}
            {sel.can_edit && (
              <>
                <div className="flex flex-wrap gap-2">
                  <Button type="button" variant="secondary" disabled={busy}
                    onClick={() => patch(sel, { status: sel.status === "open" ? "resolved" : "open", version: sel.version })}>
                    {sel.status === "open" ? "Označiť ako vyriešenú" : "Znova otvoriť"}
                  </Button>
                  <Button type="button" variant="secondary" disabled={busy} onClick={() => patch(sel, { color, version: sel.version })}>Použiť zvolenú farbu</Button>
                  {note.trim() && <Button type="button" variant="secondary" disabled={busy} onClick={() => { void patch(sel, { text: note, version: sel.version }); setNote(""); }}>Nahradiť text</Button>}
                  <Button type="button" variant="danger" disabled={busy} onClick={() => remove(sel)}>Zmazať</Button>
                </div>
                <label className="flex flex-col gap-1">
                  <span className="font-medium">{sel.photo_url ? "Vymeniť fotku" : "Pripojiť fotku z miesta"}</span>
                  <input type="file" accept="image/jpeg,image/png" capture="environment" disabled={busy} onChange={(e) => photo(sel, e.target.files?.[0])} />
                </label>
                {p.canIssue && !sel.issue_id && (
                  <form className="flex flex-col gap-2 border-t border-slate-100 pt-3" onSubmit={(e) => { e.preventDefault(); void link(sel, new FormData(e.currentTarget), "issue"); }}>
                    <span className="font-medium">Zapísať nedostatok</span>
                    <Input name="title" placeholder="Názov nedostatku" defaultValue={sel.text?.slice(0, 200) ?? ""} maxLength={200} />
                    <div className="grid grid-cols-2 gap-2">
                      <Select name="category" defaultValue="quality"><option value="quality">Kvalita</option><option value="safety">BOZP</option></Select>
                      <Select name="severity" defaultValue="medium"><option value="low">Nízka</option><option value="medium">Stredná</option><option value="high">Vysoká</option><option value="critical">Kritická</option></Select>
                    </div>
                    <Button type="submit" variant="secondary" disabled={busy}>Zapísať nedostatok</Button>
                  </form>
                )}
                {p.canTask && !sel.task_id && (
                  <form className="flex flex-col gap-2 border-t border-slate-100 pt-3" onSubmit={(e) => { e.preventDefault(); void link(sel, new FormData(e.currentTarget), "task"); }}>
                    <span className="font-medium">Zadať úlohu</span>
                    <Input name="title" placeholder="Čo treba urobiť" defaultValue={sel.text?.slice(0, 200) ?? ""} maxLength={200} />
                    <div className="grid grid-cols-2 gap-2">
                      <Select name="assignee" defaultValue=""><option value="">Bez riešiteľa</option>{p.members.map((m) => <option key={m.user_id} value={m.user_id}>{m.name}</option>)}</Select>
                      <Select name="priority" defaultValue="normal"><option value="low">Nízka</option><option value="normal">Bežná</option><option value="high">Vysoká</option><option value="urgent">Urgentná</option></Select>
                    </div>
                    <Button type="submit" variant="secondary" disabled={busy}>Zadať úlohu</Button>
                  </form>
                )}
              </>
            )}
          </section>
        )}

        {p.olderVersions.length > 0 && (
          <form className="flex flex-col gap-2 rounded-xl border border-slate-200 bg-surface p-4 text-sm" onSubmit={(e) => { e.preventDefault(); void carry(new FormData(e.currentTarget)); }}>
            <h2 className="font-semibold">Preniesť značky do verzie {p.versionNo}</h2>
            <Select name="from" aria-label="Zo staršej verzie">{p.olderVersions.map((v) => <option key={v.id} value={v.id}>z verzie {v.version_no}</option>)}</Select>
            <label className="flex items-center gap-2"><input type="checkbox" name="include_resolved" /> aj vyriešené značky</label>
            <p className="text-xs text-slate-500">Značky sa skopírujú na rovnaké miesto. Ak sa výkres v novej revízii posunul, skontrolujte ich polohu.</p>
            <Button type="submit" variant="secondary" disabled={busy}>Preniesť značky</Button>
          </form>
        )}
      </aside>
    </div>
  );
}
