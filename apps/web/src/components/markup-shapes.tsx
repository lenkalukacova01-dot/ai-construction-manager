import type { Geometry, MarkupKind } from "@/lib/types-markup";

/** Vykreslenie jednej značky do SVG s rozmermi strany w × h (súradnice značky sú pomerné 0–1). Bez stavu – použiteľné aj na serveri. */
export type ShapeProps = {
  kind: MarkupKind; geometry: Geometry; color: string; text?: string | null; w: number; h: number;
  resolved?: boolean; selected?: boolean; label?: number;
};

function cloudPath(x1: number, y1: number, x2: number, y2: number, r: number): string {
  const [l, t, rt, b] = [Math.min(x1, x2), Math.min(y1, y2), Math.max(x1, x2), Math.max(y1, y2)];
  const seg = (ax: number, ay: number, bx: number, by: number) => {
    const len = Math.hypot(bx - ax, by - ay);
    const n = Math.max(1, Math.round(len / (r * 2)));
    let d = "";
    for (let i = 1; i <= n; i++) {
      const px = ax + ((bx - ax) * i) / n;
      const py = ay + ((by - ay) * i) / n;
      d += ` A ${len / n / 2} ${len / n / 2} 0 0 1 ${px} ${py}`;
    }
    return d;
  };
  return `M ${l} ${t}` + seg(l, t, rt, t) + seg(rt, t, rt, b) + seg(rt, b, l, b) + seg(l, b, l, t) + " Z";
}

export function MarkupShape({ kind, geometry: g, color, text, w, h, resolved, selected, label }: ShapeProps) {
  const unit = Math.max(w, h) / 1000;
  const sw = Math.max(2, 3 * unit);
  const opacity = resolved ? 0.45 : 1;
  const halo = selected ? { filter: "drop-shadow(0 0 4px rgba(37,99,235,0.9))" } : undefined;
  const common = { stroke: color, strokeWidth: sw, fill: "none", strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
  let body: React.ReactNode = null;
  let anchor: [number, number] = [0, 0];

  if ("x1" in g) {
    const [x1, y1, x2, y2] = [g.x1 * w, g.y1 * h, g.x2 * w, g.y2 * h];
    anchor = [Math.min(x1, x2), Math.min(y1, y2)];
    if (kind === "arrow") {
      const a = Math.atan2(y2 - y1, x2 - x1);
      const hl = Math.max(14 * unit, sw * 4);
      const p1 = [x2 - hl * Math.cos(a - Math.PI / 7), y2 - hl * Math.sin(a - Math.PI / 7)];
      const p2 = [x2 - hl * Math.cos(a + Math.PI / 7), y2 - hl * Math.sin(a + Math.PI / 7)];
      anchor = [x1, y1];
      body = (
        <>
          <line x1={x1} y1={y1} x2={x2} y2={y2} {...common} />
          <polygon points={`${x2},${y2} ${p1[0]},${p1[1]} ${p2[0]},${p2[1]}`} fill={color} stroke={color} strokeWidth={sw / 2} />
        </>
      );
    } else if (kind === "cloud") {
      body = <path d={cloudPath(x1, y1, x2, y2, Math.max(10 * unit, 6))} {...common} />;
    } else {
      body = <rect x={Math.min(x1, x2)} y={Math.min(y1, y2)} width={Math.abs(x2 - x1)} height={Math.abs(y2 - y1)} {...common} />;
    }
  } else if ("points" in g) {
    anchor = [g.points[0][0] * w, g.points[0][1] * h];
    body = <polyline points={g.points.map(([x, y]) => `${x * w},${y * h}`).join(" ")} {...common} />;
  } else {
    const [x, y] = [g.x * w, g.y * h];
    anchor = [x, y];
    if (kind === "pin") {
      const r = 11 * unit + 4;
      body = (
        <g>
          <path d={`M ${x} ${y} l ${-r * 0.7} ${-r * 1.4} a ${r} ${r} 0 1 1 ${r * 1.4} 0 Z`} fill={color} stroke="#fff" strokeWidth={sw / 2} />
          <circle cx={x} cy={y - r * 2} r={r * 0.38} fill="#fff" />
        </g>
      );
      anchor = [x + r, y - r * 2.6];
    } else {
      const fs = (g.size ?? 16) * unit * 1.4;
      anchor = [x - (10 * unit + 4) - 4 * unit, y + fs / 2];
      body = (
        <text x={x} y={y} fill={color} fontSize={fs} fontWeight={600} fontFamily="system-ui, sans-serif"
          paintOrder="stroke" stroke="#fff" strokeWidth={fs / 6} dominantBaseline="hanging">
          {(text ?? "").split("\n").map((line, i) => <tspan key={i} x={x} dy={i === 0 ? 0 : fs * 1.2}>{line}</tspan>)}
        </text>
      );
    }
  }

  return (
    <g opacity={opacity} style={halo}>
      {body}
      {label !== undefined && (
        <g>
          <circle cx={anchor[0]} cy={anchor[1]} r={10 * unit + 4} fill="#0f172a" />
          <text x={anchor[0]} y={anchor[1]} fill="#fff" fontSize={11 * unit + 4} textAnchor="middle" dominantBaseline="central"
            fontFamily="system-ui, sans-serif" fontWeight={700}>{label}</text>
        </g>
      )}
    </g>
  );
}
