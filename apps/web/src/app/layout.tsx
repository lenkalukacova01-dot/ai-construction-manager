import type { Metadata, Viewport } from "next";
import { GeistSans } from "geist/font/sans";
import { APPLE_SPLASH } from "@/lib/app-icons";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "AI Construction Manager", template: "%s · AI Construction Manager" },
  description: "Intelligent Construction ERP & Project Management System",
  applicationName: "AI Construction Manager",
  icons: {
    icon: [{ url: "/icons/icon-32.png", sizes: "32x32", type: "image/png" }, { url: "/icons/icon-192.png", sizes: "192x192", type: "image/png" }],
    apple: [{ url: "/icons/apple-touch-icon.png", sizes: "180x180" }],
  },
  appleWebApp: { capable: true, title: "AI CM", statusBarStyle: "default", startupImage: APPLE_SPLASH },
};

export const viewport: Viewport = { themeColor: "#faf8f5", width: "device-width", initialScale: 1, viewportFit: "cover" };

// Nastaví uložený vzhľad ešte pred vykreslením, aby stránka v tmavom režime nezablikala.
const THEME = `try{var t=localStorage.getItem("acm-theme");document.documentElement.dataset.theme=t==="dark"||t==="system"&&matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"}catch(e){}`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="sk" className={GeistSans.variable} suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: THEME }} /></head>
      <body>{children}</body>
    </html>
  );
}
