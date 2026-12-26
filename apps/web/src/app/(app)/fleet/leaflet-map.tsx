"use client";
import "leaflet/dist/leaflet.css";
import { useEffect, useRef, useState } from "react";
import type * as Leaflet from "leaflet";
import type { RoutePoint } from "@/lib/types-fleet";

export type MapMarker = { id: string; lat: number; lng: number; color: string; label: string; heading?: number | null };
// Podklad mapy sa dá zmeniť premennou prostredia (napr. vlastný alebo platený mapový server).
const TILES = process.env.NEXT_PUBLIC_MAP_TILE_URL || "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const ATTRIBUTION = process.env.NEXT_PUBLIC_MAP_ATTRIBUTION || '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>';

/** Mapa: značky vozidiel a trasa. Texty sa vkladajú ako text (nie HTML), aby názov vozidla nemohol vložiť skript. */
export default function LeafletMap({ markers = [], route, selected, onSelect, className = "h-[65dvh]" }: {
  markers?: MapMarker[]; route?: RoutePoint[] | null; selected?: string | null; onSelect?: (id: string) => void; className?: string;
}) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<Leaflet.Map | null>(null);
  const layers = useRef<{ L: typeof Leaflet; markers: Leaflet.LayerGroup; route: Leaflet.LayerGroup } | null>(null);
  const fitted = useRef(false);
  const select = useRef(onSelect);
  const [ready, setReady] = useState(false);
  const [tileError, setTileError] = useState(false);
  useEffect(() => { select.current = onSelect; }, [onSelect]);

  useEffect(() => {
    let gone = false;
    void (async () => {
      const L = await import("leaflet");
      if (gone || !el.current || map.current) return;
      const m = L.map(el.current, { center: [48.7, 19.5], zoom: 7 });
      m.attributionControl.setPrefix(false);
      L.tileLayer(TILES, { maxZoom: 19, attribution: ATTRIBUTION, referrerPolicy: "strict-origin-when-cross-origin" })
        .on("tileerror", () => setTileError(true)).on("tileload", () => setTileError(false)).addTo(m);
      map.current = m;
      layers.current = { L, markers: L.layerGroup().addTo(m), route: L.layerGroup().addTo(m) };
      setReady(true);
    })();
    return () => { gone = true; map.current?.remove(); map.current = null; layers.current = null; };
  }, []);

  useEffect(() => {
    const x = layers.current; const m = map.current;
    if (!ready || !x || !m) return;
    x.markers.clearLayers();
    for (const p of markers) {
      const label = document.createElement("span");
      label.textContent = p.label;
      x.L.circleMarker([p.lat, p.lng], { radius: p.id === selected ? 12 : 9, color: p.id === selected ? "#0f2a4a" : "#ffffff", weight: 3, fillColor: p.color, fillOpacity: 1 })
        .bindTooltip(label, { permanent: markers.length <= 40, direction: "top", offset: [0, -8] })
        .on("click", () => select.current?.(p.id)).addTo(x.markers);
    }
    if (!fitted.current && markers.length && !route?.length) {
      m.fitBounds(x.L.latLngBounds(markers.map((p) => [p.lat, p.lng])), { padding: [40, 40], maxZoom: 14 });
      fitted.current = true;
    }
  }, [markers, selected, ready, route]);

  useEffect(() => {
    const x = layers.current; const m = map.current;
    if (!ready || !x || !m) return;
    x.route.clearLayers();
    if (!route?.length) return;
    // Výpadok signálu dlhší ako 10 minút = prerušená čiara, nie vymyslená cesta.
    let part: [number, number][] = []; let last = 0;
    const flush = () => { if (part.length > 1) x.L.polyline(part, { color: "#1e5eff", weight: 4, opacity: 0.85 }).addTo(x.route); part = []; };
    for (const p of route) {
      const t = new Date(p.recorded_at).getTime();
      if (last && t - last > 600_000) flush();
      part.push([p.lat, p.lng]); last = t;
    }
    flush();
    const dot = (p: RoutePoint, color: string, text: string) => x.L.circleMarker([p.lat, p.lng], { radius: 7, color: "#fff", weight: 2, fillColor: color, fillOpacity: 1 }).bindTooltip(text).addTo(x.route);
    dot(route[0], "#16a34a", "Začiatok"); dot(route[route.length - 1], "#dc2626", "Koniec");
    m.fitBounds(x.L.latLngBounds(route.map((p) => [p.lat, p.lng])), { padding: [30, 30], maxZoom: 16 });
  }, [route, ready]);

  return (
    <div className="relative">
      <div ref={el} className={`z-0 w-full rounded-lg bg-slate-100 ${className}`} role="region" aria-label="Mapa" />
      {tileError && <p className="absolute left-14 top-2 z-[500] rounded bg-surface/95 px-2 py-1 text-xs text-warn-600 shadow">Mapový podklad sa nenačítal, polohy sú však správne.</p>}
    </div>
  );
}
