import Link from "next/link";
import { formatDateTime, formatDuration, formatNumber } from "@/lib/i18n";
import type { Trip } from "@/lib/types-fleet";
import { Table, Td } from "@/components/data-table";
import { Badge } from "@/components/ui";

const place = (name: string | null, lat: number | null, lng: number | null) => name ?? (lat !== null && lng !== null ? `${lat.toFixed(4)}, ${lng.toFixed(4)}` : "—");
export function TripTable({ trips, vehicle = true }: { trips: Trip[]; vehicle?: boolean }) {
  if (trips.length === 0) return <p className="text-sm text-slate-500">V tomto období nie sú jazdy.</p>;
  return (
    <Table head={["Začiatok", ...(vehicle ? ["Vozidlo"] : []), "!Odkiaľ → kam", "Vodič", "Stavba / účel", ">Trvanie", "+>Km", ""]} min={860}>
      {trips.map((t) => (
        <tr key={t.id}>
          <Td className="whitespace-nowrap"><Link className="font-semibold text-accent-700 hover:underline" href={`/fleet/trips/${t.id}`}>{formatDateTime(t.started_at)}</Link></Td>
          {vehicle && <Td>{t.vehicle_code} · {t.vehicle_name}</Td>}
          <Td>{place(t.start_place, t.start_lat, t.start_lng)} → {place(t.end_place, t.end_lat, t.end_lng)}</Td><Td>{t.driver_name ?? "—"}</Td>
          <Td>{[t.project_number, t.purpose].filter(Boolean).join(" · ") || "—"}</Td><Td r>{formatDuration(t.duration_seconds)}</Td><Td r className="font-medium">{formatNumber(t.distance_km, 1)}</Td>
          <Td><span className="flex flex-wrap gap-1">{t.status === "open" && <Badge tone="ok">prebieha</Badge>}{t.source === "manual" && <Badge>ručne</Badge>}{t.is_private && <Badge>súkromná</Badge>}{t.km_mismatch && <Badge tone="warn">rozdiel km</Badge>}{t.signal_gap && <Badge>výpadok GPS</Badge>}</span></Td>
        </tr>
      ))}
    </Table>
  );
}
