/** Ikony vytvára design/make_icons.py z public/brand/app-icon-source.jpg. */
export const APP_ICONS = [
  { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" as const },
  { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" as const },
  { src: "/icons/icon-maskable-192.png", sizes: "192x192", type: "image/png", purpose: "maskable" as const },
  { src: "/icons/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" as const },
];

/** Úvodná obrazovka na iPhone: šírka a výška v bodoch, hustota displeja. */
const IPHONES = [[440, 956, 3], [430, 932, 3], [402, 874, 3], [393, 852, 3], [428, 926, 3], [390, 844, 3], [414, 896, 3], [375, 812, 3], [414, 896, 2], [375, 667, 2]] as const;
export const APPLE_SPLASH = IPHONES.map(([w, h, r]) => ({
  url: `/icons/splash-${w * r}x${h * r}.jpg`,
  media: `(device-width: ${w}px) and (device-height: ${h}px) and (-webkit-device-pixel-ratio: ${r}) and (orientation: portrait)`,
}));
