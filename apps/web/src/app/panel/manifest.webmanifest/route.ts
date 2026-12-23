/** Vlastný manifest: po pridaní na plochu tabletu sa otvorí priamo dochádzkový panel na celú obrazovku. */
export const dynamic = "force-static";
export function GET() {
  return Response.json({
    id: "/panel", name: "Dochádzkový panel", short_name: "Dochádzka", description: "Príchody a odchody na stavbe", start_url: "/panel", scope: "/panel",
    display: "fullscreen", background_color: "#0a1c33", theme_color: "#0a1c33", lang: "sk",
    icons: [{ src: "/icons/icon.svg", sizes: "any", type: "image/svg+xml", purpose: "any" }],
  }, { headers: { "Content-Type": "application/manifest+json" } });
}
