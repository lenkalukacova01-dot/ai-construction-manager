import { cx } from "./ui";

/** 3D ikona modulu; názov modulu je vždy vedľa nej textom, preto je pre čítačky skrytá. */
export function ModuleIcon({ name, size = 48, className }: { name: string; size?: number; className?: string }) {
  // eslint-disable-next-line @next/next/no-img-element -- vopred zmenšené WebP s priehľadnosťou
  return <img src={`/media/icons/${name}.webp`} alt="" width={size} height={size} loading="lazy" decoding="async" className={cx("shrink-0 select-none", className)} draggable={false} />;
}
