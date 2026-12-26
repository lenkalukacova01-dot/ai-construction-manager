"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import type * as THREE from "three";
import { formatDate } from "@/lib/i18n";
import { classLabel, type BimIndexRow, type BimScheduleRow } from "@/lib/types-bim";
import { Alert, Select, cx } from "./ui";

type Mode = "material" | "5d" | "4d";
type Scene = {
  three: typeof THREE;
  meshes: Map<string, THREE.Mesh[]>;
  mats: Record<"ghost" | "gray" | "green" | "orange" | "blue" | "sel", THREE.Material>;
  render: () => void;
  dispose: () => void;
};

const COLORS = { green: 0x16a34a, orange: 0xea580c, blue: 0x2563eb, gray: 0xcbd5e1, sel: 0xfacc15 };

/** 3D prehliadač IFC modelu (web-ifc + three.js). Geometria sa počíta v prehliadači, IFC súbor ide cez server aplikácie. */
export function BimViewer({ projectId, modelId, index, activities, initialSelect, initialMode, src }: {
  projectId: string; modelId: string; src?: string; index: BimIndexRow[]; activities: BimScheduleRow[] | null; initialSelect?: string; initialMode?: Mode;
}) {
  const box = useRef<HTMLDivElement>(null);
  const scene = useRef<Scene | null>(null);
  const [phase, setPhase] = useState<"loading" | "ready" | "error">("loading");
  const [progress, setProgress] = useState<string>("Sťahujem model…");
  const [err, setErr] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>(initialMode ?? "material");
  const [storey, setStorey] = useState("");
  const [selected, setSelected] = useState<string | null>(initialSelect ?? null);
  const [missing, setMissing] = useState(0);

  const byGid = useMemo(() => new Map(index.map((r) => [r.g, r])), [index]);
  const storeys = useMemo(() => [...new Set(index.map((r) => r.s ?? ""))].sort((a, b) => a.localeCompare(b, "sk")), [index]);
  const dates = useMemo(() => {
    if (!activities?.length) return null;
    const start = Math.min(...activities.map((a) => Date.parse(a.start_date)));
    const end = Math.max(...activities.map((a) => Date.parse(a.end_date)));
    return { start, end, days: Math.max(1, Math.round((end - start) / 86400000)) };
  }, [activities]);
  const [day, setDay] = useState(() => {
    if (!dates) return 0;
    const today = Math.floor((Date.now() - dates.start) / 86400000);
    return Math.min(dates.days, Math.max(0, today));
  });
  const stateAt = useMemo(() => {
    const m = new Map<string, "planned" | "running" | "done">();
    if (!activities || !dates) return m;
    const t = dates.start + day * 86400000;
    for (const a of activities) {
      const st = t > Date.parse(a.end_date) ? "done" : t >= Date.parse(a.start_date) ? "running" : "planned";
      for (const g of a.global_ids) {
        const prev = m.get(g);
        // prvok viacerých činností: rozhoduje najmenej pokročilá
        if (!prev || (prev === "done" && st !== "done") || (prev === "running" && st === "planned")) m.set(g, st);
      }
    }
    return m;
  }, [activities, dates, day]);

  // Načítanie modelu a scény (raz).
  useEffect(() => {
    let cancelled = false;
    let cleanup: (() => void) | null = null;
    (async () => {
      try {
        const [three, { OrbitControls }, WebIFC] = await Promise.all([
          import("three"), import("three/examples/jsm/controls/OrbitControls.js"), import("web-ifc"),
        ]);
        const res = await fetch(src ?? `/projects/${projectId}/bim/${modelId}/file`);
        if (!res.ok || !res.body) throw new Error("Model sa nepodarilo stiahnuť.");
        const total = Number(res.headers.get("Content-Length")) || 0;
        const reader = res.body.getReader();
        const chunks: Uint8Array[] = [];
        let got = 0;
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          chunks.push(value);
          got += value.length;
          if (!cancelled) setProgress(total ? `Sťahujem model… ${Math.round((got / total) * 100)} %` : `Sťahujem model… ${(got / 1048576).toFixed(1)} MB`);
        }
        const data = new Uint8Array(got);
        let off = 0;
        for (const c of chunks) { data.set(c, off); off += c.length; }
        if (cancelled) return;
        setProgress("Počítam geometriu…");

        const ifc = new WebIFC.IfcAPI();
        ifc.SetWasmPath("/web-ifc/", true);
        await ifc.Init(undefined, true);
        const mid = ifc.OpenModel(data);
        if (mid < 0) throw new Error("IFC model sa nepodarilo otvoriť.");

        const el = box.current!;
        const renderer = new three.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
        renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
        renderer.setSize(el.clientWidth, el.clientHeight);
        el.appendChild(renderer.domElement);
        const sc = new three.Scene();
        sc.background = new three.Color(0xf1f5f9);
        const camera = new three.PerspectiveCamera(45, el.clientWidth / el.clientHeight, 0.05, 20000);
        sc.add(new three.HemisphereLight(0xffffff, 0x94a3b8, 2.2));
        const sun = new three.DirectionalLight(0xffffff, 1.6);
        sun.position.set(50, 100, 30);
        sc.add(sun);
        const controls = new OrbitControls(camera, renderer.domElement);
        const render = () => renderer.render(sc, camera);
        controls.addEventListener("change", render);

        const matCache = new Map<string, THREE.Material>();
        const meshes = new Map<string, THREE.Mesh[]>();
        const group = new three.Group();
        ifc.StreamAllMeshes(mid, (fm) => {
          let gid: string | undefined;
          try { gid = ifc.GetLine(mid, fm.expressID)?.GlobalId?.value; } catch { gid = undefined; }
          const n = fm.geometries.size();
          for (let i = 0; i < n; i++) {
            const pg = fm.geometries.get(i);
            if (pg.geomType !== 0) continue;
            const g = ifc.GetGeometry(mid, pg.geometryExpressID);
            const v = ifc.GetVertexArray(g.GetVertexData(), g.GetVertexDataSize());
            const idx = ifc.GetIndexArray(g.GetIndexData(), g.GetIndexDataSize());
            const pos = new Float32Array(v.length / 2);
            const nor = new Float32Array(v.length / 2);
            for (let k = 0, j = 0; k < v.length; k += 6, j += 3) {
              pos[j] = v[k]; pos[j + 1] = v[k + 1]; pos[j + 2] = v[k + 2];
              nor[j] = v[k + 3]; nor[j + 1] = v[k + 4]; nor[j + 2] = v[k + 5];
            }
            const geo = new three.BufferGeometry();
            geo.setAttribute("position", new three.BufferAttribute(pos, 3));
            geo.setAttribute("normal", new three.BufferAttribute(nor, 3));
            geo.setIndex(new three.BufferAttribute(new Uint32Array(idx), 1));
            g.delete();
            const c = pg.color;
            const key = `${c.x.toFixed(3)}|${c.y.toFixed(3)}|${c.z.toFixed(3)}|${c.w.toFixed(2)}`;
            let mat = matCache.get(key);
            if (!mat) {
              mat = new three.MeshLambertMaterial({ color: new three.Color(c.x, c.y, c.z), transparent: c.w < 1, opacity: c.w, side: three.DoubleSide });
              matCache.set(key, mat);
            }
            const mesh = new three.Mesh(geo, mat);
            mesh.matrixAutoUpdate = false;
            mesh.matrix.fromArray(pg.flatTransformation);
            mesh.userData = { gid, orig: mat };
            group.add(mesh);
            if (gid) meshes.set(gid, [...(meshes.get(gid) ?? []), mesh]);
          }
          fm.delete?.();
        });
        ifc.CloseModel(mid);
        sc.add(group);
        group.updateMatrixWorld(true);
        const bb = new three.Box3().setFromObject(group);
        if (bb.isEmpty()) throw new Error("Model neobsahuje geometriu na zobrazenie (prvky môžu mať iba údaje bez tvaru).");
        const center = bb.getCenter(new three.Vector3());
        const size = bb.getSize(new three.Vector3()).length() || 10;
        camera.position.copy(center).add(new three.Vector3(size * 0.85, size * 0.6, size * 0.85));
        camera.near = size / 1000;
        camera.far = size * 20;
        camera.updateProjectionMatrix();
        controls.target.copy(center);
        controls.update();

        const mk = (color: number, opacity = 1) =>
          new three.MeshLambertMaterial({ color, transparent: opacity < 1, opacity, depthWrite: opacity >= 1, side: three.DoubleSide });
        const mats = { ghost: mk(COLORS.gray, 0.12), gray: mk(COLORS.gray), green: mk(COLORS.green), orange: mk(COLORS.orange), blue: mk(COLORS.blue), sel: mk(COLORS.sel) };

        const ray = new three.Raycaster();
        let down: { x: number; y: number } | null = null;
        const onDown = (e: PointerEvent) => { down = { x: e.clientX, y: e.clientY }; };
        const onUp = (e: PointerEvent) => {
          if (!down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 4) return;
          const r = renderer.domElement.getBoundingClientRect();
          ray.setFromCamera(new three.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), camera);
          const hit = ray.intersectObjects(group.children.filter((o) => o.visible && (o as THREE.Mesh).material !== mats.ghost), false)[0];
          setSelected((hit?.object.userData.gid as string | undefined) ?? null);
        };
        renderer.domElement.addEventListener("pointerdown", onDown);
        renderer.domElement.addEventListener("pointerup", onUp);
        const ro = new ResizeObserver(() => {
          renderer.setSize(el.clientWidth, el.clientHeight);
          camera.aspect = el.clientWidth / Math.max(1, el.clientHeight);
          camera.updateProjectionMatrix();
          render();
        });
        ro.observe(el);

        cleanup = () => {
          ro.disconnect();
          controls.dispose();
          group.traverse((o) => { if ((o as THREE.Mesh).geometry) (o as THREE.Mesh).geometry.dispose(); });
          matCache.forEach((m) => m.dispose());
          Object.values(mats).forEach((m) => m.dispose());
          renderer.dispose();
          renderer.domElement.remove();
        };
        if (cancelled) return cleanup();
        scene.current = { three, meshes, mats, render, dispose: cleanup };
        setMissing(index.filter((r) => !meshes.has(r.g)).length);
        setPhase("ready");
      } catch (e) {
        if (!cancelled) {
          setErr(e instanceof Error ? e.message : "Model sa nepodarilo zobraziť.");
          setPhase("error");
        }
      }
    })();
    return () => {
      cancelled = true;
      cleanup?.();
      scene.current = null;
    };
  }, [projectId, modelId, index, src]);

  // Farby podľa režimu, filter podlažia a výber.
  useEffect(() => {
    const s = scene.current;
    if (!s || phase !== "ready") return;
    for (const [gid, list] of s.meshes) {
      const row = byGid.get(gid);
      const visible = !storey || (row?.s ?? "") === storey;
      let mat: THREE.Material;
      if (gid === selected) mat = s.mats.sel;
      else if (mode === "5d") mat = row?.b ? s.mats.green : s.mats.gray;
      else if (mode === "4d") {
        const st = stateAt.get(gid);
        mat = st === "done" ? s.mats.green : st === "running" ? s.mats.orange : st === "planned" ? s.mats.blue : s.mats.ghost;
      } else mat = list[0].userData.orig as THREE.Material;
      for (const m of list) {
        m.visible = visible;
        m.material = gid === selected || mode !== "material" ? mat : (m.userData.orig as THREE.Material);
      }
    }
    s.render();
  }, [phase, mode, storey, selected, stateAt, byGid]);

  const sel = selected ? byGid.get(selected) : null;
  const selActs = selected && activities ? activities.filter((a) => a.global_ids.includes(selected)) : [];
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
      <div className="relative h-[70vh] min-h-[420px] overflow-hidden rounded-xl border border-slate-200 bg-slate-100">
        <div ref={box} className="absolute inset-0" aria-label="3D model stavby" role="img" />
        {phase === "loading" && <div className="absolute inset-0 flex items-center justify-center text-sm text-slate-600">{progress}</div>}
        {phase === "error" && <div className="absolute inset-x-4 top-4"><Alert tone="crit">{err}</Alert></div>}
        {phase === "ready" && (
          <p className="pointer-events-none absolute bottom-2 left-3 text-xs text-slate-500">Ťahaním otáčate, pravým tlačidlom posúvate, kolieskom približujete. Kliknutím vyberiete prvok.</p>
        )}
      </div>
      <aside className="flex flex-col gap-4 text-sm">
        <div className="flex flex-col gap-2 rounded-xl border border-slate-200 bg-surface p-4">
          <label className="font-medium" htmlFor="mode">Zobrazenie</label>
          <Select id="mode" name="mode" value={mode} onChange={(e) => setMode(e.target.value as Mode)}>
            <option value="material">farby z modelu</option>
            <option value="5d">5D: prepojenie s rozpočtom</option>
            {activities && <option value="4d">4D: postup podľa harmonogramu</option>}
          </Select>
          <label className="mt-2 font-medium" htmlFor="storey">Podlažie</label>
          <Select id="storey" name="storey" value={storey} onChange={(e) => setStorey(e.target.value)}>
            <option value="">všetky</option>
            {storeys.filter(Boolean).map((s) => <option key={s} value={s}>{s}</option>)}
          </Select>
          {mode === "5d" && (
            <ul className="mt-2 flex flex-col gap-1 text-xs">
              <li><Dot c="bg-green-600" /> prepojené s položkou rozpočtu</li>
              <li><Dot c="bg-slate-300" /> bez prepojenia</li>
            </ul>
          )}
          {mode === "4d" && dates && (
            <div className="mt-2 flex flex-col gap-1">
              <label htmlFor="day" className="text-xs text-slate-600">Stav k dátumu: <strong>{formatDate(new Date(dates.start + day * 86400000).toISOString().slice(0, 10))}</strong></label>
              <input id="day" type="range" min={0} max={dates.days} value={day} onChange={(e) => setDay(Number(e.target.value))} />
              <ul className="flex flex-col gap-1 text-xs">
                <li><Dot c="bg-green-600" /> hotové podľa plánu</li>
                <li><Dot c="bg-orange-600" /> prebieha podľa plánu</li>
                <li><Dot c="bg-blue-600" /> ešte nezačaté</li>
                <li><Dot c="bg-slate-300 opacity-50" /> bez činnosti (priehľadné)</li>
              </ul>
              <p className="text-xs text-slate-500">Farby vychádzajú z plánovaných termínov činností, nie zo skutočného stavu na stavbe.</p>
            </div>
          )}
          {phase === "ready" && missing > 0 && <p className="text-xs text-slate-500">{missing} prvkov nemá v modeli tvar (geometriu), preto ich nevidno.</p>}
        </div>
        <div className="rounded-xl border border-slate-200 bg-surface p-4">
          <h2 className="font-semibold">Vybraný prvok</h2>
          {!selected ? <p className="mt-1 text-slate-500">Kliknite na prvok v modeli.</p> : (
            <dl className="mt-2 flex flex-col gap-1">
              <dd className="font-medium">{sel?.n ?? "(bez názvu)"}</dd>
              <dd className="text-slate-600">{sel ? classLabel(sel.c) : "prvok mimo zoznamu"}{sel?.s ? ` · ${sel.s}` : ""}</dd>
              <dd className="font-mono text-[11px] text-slate-500">{selected}</dd>
              <dd className={cx("text-xs", sel?.b ? "text-ok-600" : "text-slate-500")}>{sel?.b ? "prepojený s rozpočtom" : "bez prepojenia s rozpočtom"}</dd>
              {selActs.map((a) => <dd key={a.activity_id} className="text-xs">{a.name}: {formatDate(a.start_date)} – {formatDate(a.end_date)}</dd>)}
              <dd className="mt-2"><a className="text-accent-700 hover:underline" href={`/projects/${projectId}/bim/${modelId}?q=${encodeURIComponent(selected)}`}>Detail a prepojenia →</a></dd>
            </dl>
          )}
        </div>
      </aside>
    </div>
  );
}

function Dot({ c }: { c: string }) {
  return <span className={cx("mr-1 inline-block h-2.5 w-2.5 rounded-full align-middle", c)} aria-hidden />;
}
