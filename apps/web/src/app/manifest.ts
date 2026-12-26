import type { MetadataRoute } from "next";
import { APP_ICONS } from "@/lib/app-icons";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "AI Construction Manager",
    short_name: "AI CM",
    description: "Inteligentné riadenie stavebnej spoločnosti",
    start_url: "/dashboard",
    display: "standalone",
    background_color: "#111519",
    theme_color: "#faf8f5",
    lang: "sk",
    icons: APP_ICONS,
  };
}
