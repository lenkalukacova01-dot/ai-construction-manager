import { APP_ICONS } from "@/lib/app-icons";

/** Vlastný manifest: po pridaní na plochu tabletu sa otvorí priamo dochádzkový panel na celú obrazovku. */
export const dynamic = "force-static";
export function GET() {
  return Response.json({
    id: "/panel", name: "Dochádzkový panel", short_name: "Dochádzka", description: "Príchody a odchody na stavbe", start_url: "/panel", scope: "/panel",
    display: "fullscreen", background_color: "#0c0f14", theme_color: "#0c0f14", lang: "sk",
    icons: APP_ICONS,
  }, { headers: { "Content-Type": "application/manifest+json" } });
}
