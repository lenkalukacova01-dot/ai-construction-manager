"use client";
import dynamic from "next/dynamic";
import type { RoutePoint } from "@/lib/types-fleet";

const LeafletMap = dynamic(() => import("./leaflet-map"), { ssr: false, loading: () => <div className="h-96 animate-pulse rounded-lg bg-slate-100" /> });
export function RouteMap({ route }: { route: RoutePoint[] }) {
  return <LeafletMap route={route} className="h-96" />;
}
