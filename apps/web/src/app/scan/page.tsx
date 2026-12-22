import type { Metadata } from "next";
import { ScanApp } from "./scan-app";

export const metadata: Metadata = { title: "Skenovať QR" };
// Stránka neobsahuje žiadne údaje firmy, preto sa smie uložiť v telefóne na prácu bez signálu.
export const dynamic = "force-static";

export default function ScanPage() {
  return <ScanApp />;
}
