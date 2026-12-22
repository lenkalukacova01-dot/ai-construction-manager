"use client";
import { UploadButton } from "@/components/direct-upload";
import { completeFleetUpload, startFleetUpload } from "./actions";

/** Fotka, dokument alebo bloček k vozidlu. */
export function FleetFileUpload({ vehicleId, kind, refId = null, label }: { vehicleId: string; kind: "photo" | "document" | "receipt" | "fault"; refId?: string | null; label: string }) {
  return <UploadButton label={label} imagesOnly={kind === "photo" || kind === "fault"} complete={completeFleetUpload}
    start={(name, type, size) => startFleetUpload(vehicleId, kind, refId, name, type, size)} />;
}
