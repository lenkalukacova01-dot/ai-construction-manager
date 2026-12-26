/** Časti stavby v piatich skupinách. Zoznam vidí server aj prehliadač; ikony sú v components/project-icon.tsx. */
export type ProjectGroup = "overview" | "finance" | "progress" | "docs" | "quality";
export const PROJECT_GROUPS: { key: ProjectGroup; label: string; hint: string }[] = [
  { key: "overview", label: "Prehľad", hint: "" },
  { key: "finance", label: "Financie", hint: "rozpočet, náklady, faktúry a zmeny" },
  { key: "progress", label: "Priebeh", hint: "termíny, denník, úlohy a ľudia" },
  { key: "docs", label: "Dokumenty", hint: "výkresy, model, pas budovy a portály" },
  { key: "quality", label: "Kvalita", hint: "kontroly, nedostatky a bezpečnosť" },
];
export const PROJECT_PAGES = {
  budget: ["finance", "Rozpočet"],
  costs: ["finance", "Náklady"],
  invoices: ["finance", "Faktúry"],
  orders: ["finance", "Objednávky"],
  changes: ["finance", "Zmeny"],
  economics: ["finance", "Ekonomika"],
  forecast: ["finance", "Predikcia"],
  schedule: ["progress", "Harmonogram"],
  diary: ["progress", "Denník"],
  tasks: ["progress", "Úlohy"],
  attendance: ["progress", "Dochádzka"],
  logistics: ["progress", "Doprava a materiál"],
  "what-if": ["progress", "Čo ak?"],
  documents: ["docs", "Dokumentácia"],
  bim: ["docs", "BIM model"],
  passport: ["docs", "Pas budovy"],
  portal: ["docs", "Portály"],
  quality: ["quality", "Kvalita"],
  safety: ["quality", "BOZP"],
} as const satisfies Record<string, readonly [ProjectGroup, string]>;
export type ProjectPage = keyof typeof PROJECT_PAGES;
