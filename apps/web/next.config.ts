import type { NextConfig } from "next";

const securityHeaders = [
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(self), geolocation=(self), microphone=(self)" },
  { key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains; preload" },
];

const nextConfig: NextConfig = {
  poweredByHeader: false,
  // Vercel Services neposkytuje /_next/image (vracia 404). Obrázky sú preto vopred zmenšené a podávajú sa priamo.
  images: { unoptimized: true },
  // Na vlastnom serveri (Docker, Oracle Cloud …) sa zostaví samostatný server (NEXT_OUTPUT=standalone); Vercel to nepotrebuje.
  output: process.env.NEXT_OUTPUT === "standalone" ? "standalone" : undefined,
  // Import rozpočtu (do 4 MB, limit Vercel Functions je 4,5 MB) ide cez server action; dokumenty idú priamo do úložiska, nie cez Next.js.
  experimental: { serverActions: { bodySizeLimit: "4.5mb" } },
  turbopack: {
    rules: {
      "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" },
    },
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
