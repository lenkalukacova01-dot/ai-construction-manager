/** Bežné formáty hárkov a kotúčov s QR štítkami (rozmery v mm). */
export const LABEL_FORMATS: Record<string, { label: string; v: Record<string, string> }> = {
  a4_24: { label: "A4, 24 etikiet 70 × 37 mm", v: { printer: "a4", width: "70", height: "37", margin_top: "0", margin_left: "0", gap_x: "0", gap_y: "0" } },
  a4_40: { label: "A4, 40 etikiet 52,5 × 29,7 mm", v: { printer: "a4", width: "52.5", height: "29.7", margin_top: "0", margin_left: "0", gap_x: "0", gap_y: "0" } },
  a4_21: { label: "A4, 21 etikiet 63,5 × 38,1 mm", v: { printer: "a4", width: "63.5", height: "38.1", margin_top: "15", margin_left: "7.2", gap_x: "2.5", gap_y: "0" } },
  a4_8: { label: "A4, 8 etikiet 105 × 74 mm", v: { printer: "a4", width: "105", height: "74", margin_top: "0", margin_left: "0", gap_x: "0", gap_y: "0" } },
  t_50: { label: "Termotlačiareň 50 × 30 mm", v: { printer: "thermal", width: "50", height: "30" } },
  t_62: { label: "Termotlačiareň 62 × 29 mm", v: { printer: "thermal", width: "62", height: "29" } },
  t_100: { label: "Termotlačiareň 100 × 50 mm", v: { printer: "thermal", width: "100", height: "50" } },
};
