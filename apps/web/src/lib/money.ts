/** Presná práca so sumami na 2 desatinné miesta (centy ako BigInt), bez chýb plávajúcej čiarky. */
export function toCents(v: string): bigint {
  const m = /^(-?)(\d+)(?:\.(\d+))?$/.exec(v.trim());
  if (!m) throw new Error(`Neplatná suma: ${v}`);
  const frac = (m[3] ?? "").padEnd(2, "0");
  if (frac.length > 2 && /[1-9]/.test(frac.slice(2))) throw new Error(`Suma má viac ako 2 desatinné miesta: ${v}`);
  const cents = BigInt(m[2]) * BigInt(100) + BigInt(frac.slice(0, 2));
  return m[1] ? -cents : cents;
}
export function fromCents(c: bigint): string {
  const neg = c < BigInt(0); const a = neg ? -c : c;
  return `${neg ? "-" : ""}${a / BigInt(100)}.${(a % BigInt(100)).toString().padStart(2, "0")}`;
}
export function subMoney(a: string, b: string): string {
  return fromCents(toCents(a) - toCents(b));
}
export function sumMoney(values: string[]): string {
  return fromCents(values.reduce((s, v) => s + toCents(v), BigInt(0)));
}
