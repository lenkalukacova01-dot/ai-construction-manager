/** Kontrola obrazoviek na telefóne a počítači v oboch režimoch: prihlásenie, logo firmy, kontrast (WCAG AA) a presahy.
 * Potrebuje bežiaci web (BASE_URL), API s ukážkovou databázou (apps/api/scripts/seed_demo.py) a e2e/mock-auth.mjs.
 * Snímky uloží do priečinka SHOTS, ak je nastavený. */
import { strict as assert } from "node:assert";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const BASE = process.env.BASE_URL ?? "http://localhost:3000";
const SHOTS = process.env.SHOTS;
const AXE = createRequire(import.meta.url).resolve("axe-core/axe.min.js");
const LOGO = process.env.LOGO ?? fileURLToPath(new URL("../public/icons/icon-192.png", import.meta.url));
const PASSWORD = "Ukazka-heslo-2026";
const PAGES = ["/diary", "/dashboard", "/projects", "/invoices", "/cash-flow", "/attendance", "/employees", "/stock", "/orders", "/suppliers", "/leave", "/fleet/vehicles", "/fleet/devices", "/quality", "/approvals", "/settings/organization", "/settings/users", "/audit"];
const problems = [];

const browser = await chromium.launch();
async function open(name, viewport, theme, state) {
  const ctx = await browser.newContext({ viewport, locale: "sk-SK", storageState: state, reducedMotion: "reduce", deviceScaleFactor: SHOTS ? 2 : 1 });
  if (theme) await ctx.addInitScript((t) => localStorage.setItem("acm-theme", t), theme);
  const page = await ctx.newPage();
  page.on("pageerror", (e) => problems.push(`${name} ${page.url()}: ${e.message}`));
  return page;
}
async function audit(page, label) {
  await page.waitForFunction(() => !document.querySelector("[role=status][aria-label^=Načítavam]"));   // stavba má zástupný tvar aj v sebe
  await page.addScriptTag({ path: AXE });
  const found = await page.evaluate(async () => (await window.axe.run(document, { runOnly: ["color-contrast", "label", "button-name", "link-name", "image-alt"] })).violations
    .flatMap((v) => v.nodes.map((n) => `${v.id}: ${n.html.slice(0, 140)} | ${n.any[0]?.message?.slice(0, 160) ?? ""}`)));
  problems.push(...found.map((f) => `${label} ${f}`));
  const broken = await page.evaluate(() => [...document.images].filter((i) => i.complete && !i.naturalWidth && i.src).map((i) => i.src.slice(0, 120)));
  problems.push(...broken.map((s) => `${label} obrázok sa nenačítal: ${s}`));
  const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  if (over > 1) problems.push(`${label} presah do šírky o ${over} px`);
}
/** Na telefóne sú tabuľky karty, nič sa neposúva do strany (okrem Ganttovho diagramu a záložiek). */
async function noSideScroll(page, label) {
  const wide = await page.$$eval("main table", (l) => l.filter((t) => t.clientWidth && t.scrollWidth > t.parentElement.clientWidth + 2).map((t) => t.className));
  problems.push(...wide.map((c) => `${label} tabuľka sa nezmestí: ${c}`));
}
const shot = (page, name) => (SHOTS ? page.screenshot({ path: `${SHOTS}/${name}.png` }) : undefined);
const submit = (page) => page.getByRole("button", { name: "Prihlásiť sa", exact: true }).click();
async function login(page, email) {
  await page.goto(`${BASE}/login`);
  await page.getByLabel("E-mail").fill(email);
  await page.getByLabel("Heslo", { exact: true }).fill(PASSWORD);
  await submit(page);
  await page.waitForURL("**/dashboard");
}

const phone = { width: 390, height: 844 };
const desktop = { width: 1440, height: 900 };

// 1. Prihlásenie: značka AI CM, zobrazenie hesla, chyba nechá e-mail vyplnený
const page = await open("prihlásenie", phone);
await page.goto(`${BASE}/login`);
await page.getByText("AI Construction").waitFor();
await audit(page, "/login svetlý");
await shot(page, "login-telefon");
await page.getByLabel("E-mail").fill("demo@example.sk");
const pass = page.getByLabel("Heslo", { exact: true });
await pass.fill("zle-heslo");
await page.getByRole("button", { name: "Zobraziť heslo" }).click();
assert.equal(await pass.getAttribute("type"), "text");
await submit(page);
await page.getByText("Nesprávny e-mail alebo heslo.").waitFor();
assert.equal(await page.getByLabel("E-mail").inputValue(), "demo@example.sk");
await shot(page, "login-chyba");
await login(page, "demo@example.sk");

// 2. Logo firmy: nahratie, animácia, hlavička, zapamätanie pre prihlásenie, odstránenie
await page.goto(`${BASE}/settings/organization`);
await page.locator("input[name=logo]").setInputFiles({ name: "velke.png", mimeType: "image/png", buffer: Buffer.alloc(2 * 1024 * 1024 + 1) });
await page.getByText("Súbor má viac ako 2 MB").waitFor();
await page.locator("input[name=logo]").setInputFiles(LOGO);
await page.getByAltText("Náhľad nového loga").waitFor();
await page.getByText("Poskočenie").click();
await page.getByRole("button", { name: "Uložiť logo" }).click();
await page.getByText("Logo bolo uložené.").waitFor();
assert.ok(await page.getByLabel("Poskočenie").isChecked(), "voľba animácie po uložení ostáva");
await page.locator("header img[alt^='Logo ']").waitFor();
await audit(page, "/settings/organization s logom");
await shot(page, "logo-nastavenia");
await page.waitForFunction(() => localStorage.getItem("acm-brand")?.includes("bounce"));
const state = await page.context().storageState();

const known = await open("známe zariadenie", phone, null, { cookies: [], origins: state.origins });
await known.goto(`${BASE}/login`);
await known.getByAltText("Logo Ukážkové stavby s.r.o.").waitFor();
assert.match(await known.getByAltText("Logo Ukážkové stavby s.r.o.").getAttribute("class"), /logo-bounce/);
await audit(known, "/login s logom firmy");
await shot(known, "login-logo-firmy");
await known.getByRole("button", { name: "Toto nie je moja firma" }).click();
await known.getByText("AI Construction").waitFor();
assert.equal(await known.evaluate(() => localStorage.getItem("acm-brand")), null);

// Robotník logo vidí, ale nastaviť ho nemôže
const worker = await open("robotník", phone);
await login(worker, "robotnik@example.sk");
await worker.locator("header img[alt^='Logo ']").waitFor();
await worker.goto(`${BASE}/settings/organization`);
await worker.waitForURL("**/dashboard");

// 3. Spodná lišta, panel Viac a horné menu
const nav = page.getByRole("navigation", { name: "Hlavné menu" });
await page.goto(`${BASE}/dashboard`);
for (const [label, path] of [["Projekty", "/projects"], ["Chat", "/chat"], ["Čaká na mňa", "/approvals"], ["Dashboard", "/dashboard"]]) {
  const link = nav.getByRole("link", { name: label });
  const size = await link.boundingBox();
  assert.ok(size.width >= 48 && size.height >= 48, `${label}: dotyková plocha ${size.width}×${size.height}`);
  await link.click();
  await page.waitForURL(`**${path}`);
  assert.equal(await link.getAttribute("aria-current"), "page");
}
await nav.getByRole("button", { name: "Viac" }).click();
const sheet = page.getByRole("dialog", { name: "Všetky moduly" });
await sheet.getByRole("link", { name: "Sklad", exact: true }).waitFor();
await audit(page, "panel Viac");
await shot(page, "viac-telefon");
const vibrate = sheet.getByRole("checkbox", { name: "Jemné zavibrovanie pri ťuknutí" });
await vibrate.uncheck();
assert.equal(await page.evaluate(() => localStorage.getItem("acm-vibrate")), "0");
await page.keyboard.press("Escape");
await sheet.waitFor({ state: "hidden" });
await nav.getByRole("button", { name: "Viac" }).click();
await sheet.getByRole("link", { name: "Sklad", exact: true }).click();
await page.waitForURL("**/stock");
await sheet.waitFor({ state: "hidden" });
await page.goto(`${BASE}/settings/organization`);

const wide = await open("horné menu", desktop, null, state);
await wide.goto(`${BASE}/dashboard`);
assert.ok(!(await wide.locator("nav [aria-haspopup=dialog]").isVisible()), "spodná lišta na počítači nie je");
const finance = wide.getByRole("button", { name: "Financie" });
await finance.click();
await audit(wide, "horné menu");
await shot(wide, "menu-pocitac");
await wide.keyboard.press("Escape");
assert.equal(await finance.getAttribute("aria-expanded"), "false");
await finance.click();
await wide.getByRole("link", { name: "Cash flow" }).first().click();
await wide.waitForURL("**/cash-flow");
await wide.goto(`${BASE}/dashboard`);
await wide.getByRole("link", { name: "Bytový dom Záhrady", exact: true }).first().click();
await wide.getByRole("heading", { name: "Bytový dom Záhrady", level: 2 }).waitFor();

// Bez obmedzenia pohybu sa na prihlásení prehrá slučka
const motion = await (await browser.newContext({ viewport: phone, locale: "sk-SK" })).newPage();
await motion.goto(`${BASE}/login`);
await motion.waitForFunction(() => document.querySelector("video")?.currentTime > 0, null, { timeout: 15000 });

// 4. Všetky hlavné stránky v oboch režimoch
const views = [["telefón", phone], ["počítač", desktop]].flatMap(([n, v]) => ["light", "dark"].map((t) => [n, v, t]));
await Promise.all(views.map(async ([n, v, t]) => {
  const p = await open(n, v, t, state);
  await p.goto(`${BASE}/projects`);
  const id = (await p.locator("a[href^='/projects/']", { hasText: "Bytový dom Záhrady" }).first().getAttribute("href")).split("/")[2];
  const detail = ["", "/budget", "/costs", "/economics", "/schedule", "/diary", "/tasks", "/changes"].map((s) => `/projects/${id}${s}`);
  for (const path of [...PAGES, ...detail]) {
    const r = await p.goto(BASE + path);
    if (r.status() >= 400) problems.push(`${path}: ${r.status()}`);
    await audit(p, `${path} ${n} ${t}`);
    if (n === "telefón") await noSideScroll(p, `${path} ${t}`);
    if (path === detail[2]) await shot(p, `naklady-${n === "telefón" ? "telefon" : "pocitac"}-${t}`);
    if (["/dashboard", "/projects", "/invoices", "/orders", "/stock"].includes(path)) await shot(p, `${path.slice(1)}-${n === "telefón" ? "telefon" : "pocitac"}-${t}`);
  }
  const l = await open(n, v, t);
  await l.goto(`${BASE}/login`);
  await l.getByText("AI Construction").waitFor();
  await audit(l, `/login ${n} ${t}`);
  await shot(l, `login-${n === "telefón" ? "telefon" : "pocitac"}-${t}`);
}));

if (!process.env.KEEP_LOGO) {
  await page.getByRole("button", { name: "Odstrániť logo" }).click();
  await page.getByText("Logo bolo odstránené.").waitFor();
  await page.waitForFunction(() => localStorage.getItem("acm-brand") === null);
}
await browser.close();
if (problems.length) {
  console.error([...new Set(problems)].join("\n"));
  console.error(`Nájdené problémy: ${problems.length}`);
  process.exit(1);
}
console.log("Obrazovky sú v poriadku.");
