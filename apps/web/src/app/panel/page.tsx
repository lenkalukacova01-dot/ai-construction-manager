import type { Metadata, Viewport } from "next";
import { PanelApp } from "./panel-app";

export const metadata: Metadata = {
  title: "Dochádzkový panel", manifest: "/panel/manifest.webmanifest", robots: { index: false, follow: false },
  appleWebApp: { capable: true, title: "Dochádzka", statusBarStyle: "black-translucent" },
};
export const viewport: Viewport = { themeColor: "#0a1c33", width: "device-width", initialScale: 1, maximumScale: 1, userScalable: false };
// Stránka neobsahuje žiadne údaje firmy, preto sa smie uložiť v tablete na prácu bez signálu.
export const dynamic = "force-static";

export default function PanelPage() {
  return <PanelApp />;
}
