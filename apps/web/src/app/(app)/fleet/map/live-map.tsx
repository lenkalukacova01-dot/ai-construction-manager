"use client";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { formatDateTime, formatNumber } from "@/lib/i18n";
import { CATEGORY, STATE, STATE_COLOR, STATE_TONE, type LiveVehicle, type RoutePoint, type VehicleState } from "@/lib/types-fleet";
import { Alert, Badge, Button, Input, Select, cx } from "@/components/ui";

const LeafletMap = dynamic(() => import("../leaflet-map"), { ssr: false, loading: () => <div className="h-[65dvh] animate-pulse rounded-lg bg-slate-100" /> });
const local = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);

export function LiveMap({ initial, selectedId }: { initial: LiveVehicle[]; selectedId: string | null }) {
  const [rows, setRows] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const [sel, setSel] = useState<string | null>(selectedId);
  const [f, setF] = useState({ q: "", category: "", project: "", driver: "", state: "" });
  const [range, setRange] = useState<{ from: string; to: string } | null>(null);
  const [route, setRoute] = useState<RoutePoint[] | null>(null);
  const [routeMsg, setRouteMsg] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (document.hidden) return;
    try {
      const r = await fetch("/fleet/map/data", { cache: "no-store" });
      if (!r.ok) throw new Error();
      setRows(await r.json());
      setError(null);
    } catch {
      setError("Polohy sa nepodarilo obnoviť. Zobrazujem posledné načítané.");
    }
  }, []);
  useEffect(() => {
    const t = setInterval(refresh, 20_000);
    return () => clearInterval(t);
  }, [refresh]);

  const uniq = (id: (r: LiveVehicle) => string | null, label: (r: LiveVehicle) => string) =>
    [...new Map(rows.filter(id).map((r) => [id(r)!, label(r)])).entries()].sort((a, b) => a[1].localeCompare(b[1], "sk"));
  const shown = useMemo(() => rows.filter((r) => (!f.category || r.category === f.category) && (!f.project || r.project_id === f.project) && (!f.driver || r.driver_employee_id === f.driver)
    && (!f.state || r.state === f.state) && (!f.q || `${r.code} ${r.name} ${r.plate ?? ""}`.toLowerCase().includes(f.q.toLowerCase()))), [rows, f]);
  const markers = useMemo(() => shown.filter((r) => r.lat !== null && r.lng !== null).map((r) => ({ id: r.vehicle_id, lat: r.lat!, lng: r.lng!, color: STATE_COLOR[r.state], label: `${r.code} ${r.name}` })), [shown]);
  const cur = rows.find((r) => r.vehicle_id === sel);

  const choose = (id: string) => {
    setSel(id); setRoute(null); setRouteMsg(null);
    const now = new Date(); const start = new Date(now); start.setHours(0, 0, 0, 0);
    setRange({ from: local(start), to: local(now) });
  };
  async function loadRoute() {
    if (!cur || !range) return;
    setRouteMsg("Načítavam…");
    const q = new URLSearchParams({ v: cur.vehicle_id, from: new Date(range.from).toISOString(), to: new Date(range.to).toISOString() });
    const r = await fetch(`/fleet/map/history?${q}`, { cache: "no-store" }).catch(() => null);
    const body = await r?.json().catch(() => null);
    if (!r?.ok) return setRouteMsg(body?.detail ?? "Trasu sa nepodarilo načítať.");
    setRoute(body); setRouteMsg(body.length ? `${body.length} bodov` : "V tomto období nie sú uložené polohy.");
  }
  const sf = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
      <div>
        <div className="mb-3 grid grid-cols-2 gap-2 sm:grid-cols-5">
          <Input id="m-q" aria-label="Hľadať vozidlo" placeholder="Hľadať…" value={f.q} onChange={sf("q")} />
          <Select id="m-c" aria-label="Kategória" value={f.category} onChange={sf("category")}><option value="">Kategória</option>{Object.entries(CATEGORY).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
          <Select id="m-p" aria-label="Stavba" value={f.project} onChange={sf("project")}><option value="">Stavba</option>{uniq((r) => r.project_id, (r) => `${r.project_number} ${r.project_name}`).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
          <Select id="m-d" aria-label="Vodič" value={f.driver} onChange={sf("driver")}><option value="">Vodič</option>{uniq((r) => r.driver_employee_id, (r) => r.driver_name ?? "").map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
          <Select id="m-s" aria-label="Stav" value={f.state} onChange={sf("state")}><option value="">Stav</option>{(Object.keys(STATE) as VehicleState[]).map((k) => <option key={k} value={k}>{STATE[k]}</option>)}</Select>
        </div>
        {error && <div className="mb-3"><Alert tone="warn">{error}</Alert></div>}
        <LeafletMap markers={markers} route={route} selected={sel} onSelect={choose} />
      </div>
      <div className="flex flex-col gap-3">
        {cur && (
          <section className="rounded-xl border border-slate-200 bg-surface p-4 text-sm shadow-sm">
            <div className="flex items-start justify-between gap-2"><h2 className="font-bold text-slate-900">{cur.code} · {cur.name}</h2><Badge tone={STATE_TONE[cur.state]}>{STATE[cur.state]}</Badge></div>
            <dl className="mt-2 grid grid-cols-2 gap-1 text-slate-600">
              <dt>Rýchlosť</dt><dd className="text-right">{cur.speed_kmh === null ? "—" : `${formatNumber(cur.speed_kmh, 0)} km/h`}</dd>
              <dt>Posledný údaj</dt><dd className="text-right">{cur.recorded_at ? formatDateTime(cur.recorded_at) : "žiadny"}</dd>
              <dt>Stavba</dt><dd className="text-right">{cur.project_number ?? "—"}</dd><dt>Vodič</dt><dd className="text-right">{cur.driver_name ?? "—"}</dd>
              {cur.fuel_liters && <><dt>Palivo</dt><dd className="text-right">{formatNumber(cur.fuel_liters, 0)} l</dd></>}
            </dl>
            {cur.paused && <p className="mt-2 text-xs text-slate-500">Mimo prevádzkového času sa poloha neukladá.</p>}
            <Link href={`/fleet/${cur.vehicle_id}`} className="mt-2 inline-block font-semibold text-accent-700">Karta vozidla</Link>
            {range && <div className="mt-3 flex flex-col gap-2 border-t border-slate-100 pt-3">
              <p className="font-semibold">Trasa za obdobie</p>
              <Input id="m-from" aria-label="Od" type="datetime-local" value={range.from} onChange={(e) => setRange({ ...range, from: e.target.value })} />
              <Input id="m-to" aria-label="Do" type="datetime-local" value={range.to} onChange={(e) => setRange({ ...range, to: e.target.value })} />
              <div className="flex gap-2"><Button className="flex-1" variant="secondary" onClick={loadRoute} disabled={!range.from || !range.to}>Zobraziť trasu</Button>{route && <Button variant="ghost" onClick={() => { setRoute(null); setRouteMsg(null); }}>Skryť</Button>}</div>
              {routeMsg && <p role="status" className="text-xs text-slate-500">{routeMsg}</p>}
            </div>}
          </section>
        )}
        <ul className="max-h-[60dvh] divide-y divide-slate-100 overflow-y-auto rounded-xl border border-slate-200 bg-surface text-sm shadow-sm">
          {shown.map((r) => (
            <li key={r.vehicle_id}><button type="button" onClick={() => choose(r.vehicle_id)} className={cx("flex w-full items-center gap-3 px-3 py-2.5 text-left hover:bg-slate-50", r.vehicle_id === sel && "bg-accent-50")}>
              <span aria-hidden className="h-3 w-3 shrink-0 rounded-full" style={{ background: STATE_COLOR[r.state] }} />
              <span className="min-w-0 flex-1"><span className="block truncate font-medium">{r.code} · {r.name}</span><span className="block truncate text-xs text-slate-500">{STATE[r.state]}{r.state === "moving" ? ` ${formatNumber(r.speed_kmh, 0)} km/h` : ""} · {r.recorded_at ? formatDateTime(r.recorded_at) : "bez údajov"}</span></span>
            </button></li>
          ))}
          {shown.length === 0 && <li className="p-4 text-slate-500">Žiadne vozidlo nezodpovedá filtru.</li>}
        </ul>
      </div>
    </div>
  );
}
