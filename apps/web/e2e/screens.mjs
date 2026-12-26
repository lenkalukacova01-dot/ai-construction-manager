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
const PAGES = ["/dashboard", "/projects", "/invoices", "/cash-flow", "/attendance", "/employees", "/stock", "/orders", "/quality", "/approvals", "/settings/organization", "/settings/users", "/audit"];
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
  await page.addScriptTag({ path: AXE });
  const found = await page.evaluate(async () => (await window.axe.run(document, { runOnly: ["color-contrast", "label", "button-name", "link-name", "image-alt"] })).violations
    .flatMap((v) => v.nodes.map((n) => `${v.id}: ${n.html.slice(0, 140)} | ${n.any[0]?.message?.slice(0, 160) ?? ""}`)));
  problems.push(...found.map((f) => `${label} ${f}`));
  const broken = await page.evaluate(() => [...document.images].filter((i) => i.complete && !i.naturalWidth && i.src).map((i) => i.src.slice(0, 120)));
  problems.push(...broken.map((s) => `${label} obrázok sa nenačítal: ${s}`));
  const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  if (over > 1) problems.push(`${label} presah do šírky o ${over} px`);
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

// 3. Všetky hlavné stránky v oboch režimoch
const views = [["telefón", phone], ["počítač", desktop]].flatMap(([n, v]) => ["light", "dark"].map((t) => [n, v, t]));
await Promise.all(views.map(async ([n, v, t]) => {
  const p = await open(n, v, t, state);
  for (const path of PAGES) {
    const r = await p.goto(BASE + path);
    if (r.status() >= 400) problems.push(`${path}: ${r.status()}`);
    await audit(p, `${path} ${n} ${t}`);
    if (["/dashboard", "/projects", "/invoices"].includes(path)) await shot(p, `${path.slice(1)}-${n === "telefón" ? "telefon" : "pocitac"}-${t}`);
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
