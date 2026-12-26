/** Dochádzkový panel: párovanie, logo firmy, farebné bubliny, privítanie, fajka po zápise, X po chybe, režim bez signálu.
 *  Potrebuje rovnaké prostredie ako screens.mjs. SHOTS=priečinok uloží snímky, LOGO=súbor PNG. */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { chromium } from "playwright";

const BASE = process.env.BASE_URL ?? "http://localhost:3000", API = `${process.env.API_URL ?? "http://localhost:8000"}/api/v1`;
const AUTH = process.env.NEXT_PUBLIC_SUPABASE_URL ?? "http://localhost:9999";
const { SHOTS, LOGO = "public/icons/icon-192.png" } = process.env;
const AXE = createRequire(import.meta.url).resolve("axe-core/axe.min.js");

const auth = await (await fetch(`${AUTH}/auth/v1/token?grant_type=password`, { method: "POST", body: JSON.stringify({ email: "demo@example.sk", password: "Ukazka-heslo-2026" }) })).json();
async function api(method, path, body) {
  const form = body instanceof FormData;
  const r = await fetch(API + path, { method, headers: { Authorization: `Bearer ${auth.access_token}`, ...(form ? {} : { "Content-Type": "application/json" }) }, body: form ? body : body && JSON.stringify(body) });
  assert.ok(r.ok, `${method} ${path}: ${r.status} ${await r.clone().text()}`);
  return r.status === 204 ? null : r.json();
}
const org = (await api("GET", "/me")).memberships[0].organization_id;
const project = (await api("GET", `/organizations/${org}/projects`)).items.find((p) => p.name === "Bytový dom Záhrady");
const people = await api("GET", `/organizations/${org}/employees`);
const maria = (people.items ?? people).find((e) => e.last_name === "Kráľová");
const { pin } = await api("POST", `/employees/${maria.id}/attendance-pin`);
const logo = new FormData();
logo.set("file", new Blob([readFileSync(LOGO)], { type: "image/png" }), "logo.png");
await api("PUT", `/organizations/${org}/logo`, logo);
const { code } = await api("POST", `/organizations/${org}/attendance/panel/devices`, { project_id: project.id, name: "Tablet test" });

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, locale: "sk-SK", reducedMotion: "reduce", hasTouch: true, deviceScaleFactor: SHOTS ? 2 : 1 });
const page = await ctx.newPage();
const problems = [];
page.on("pageerror", (e) => problems.push(e.message));
const shot = (name) => (SHOTS ? page.screenshot({ path: `${SHOTS}/panel-${name}.png` }) : undefined);
async function audit(label) {
  await page.addScriptTag({ path: AXE });
  const found = await page.evaluate(async () => (await window.axe.run(document, { runOnly: ["color-contrast", "label", "button-name", "image-alt"] })).violations.flatMap((v) => v.nodes.map((n) => `${v.id}: ${n.html.slice(0, 160)}`)));
  const over = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  problems.push(...found.map((f) => `${label} ${f}`), ...(over > 1 ? [`${label} presah ${over} px`] : []));
}
const enterPin = async (value) => { for (const n of value) await page.getByRole("button", { name: n, exact: true }).click(); await page.getByRole("button", { name: "OK", exact: true }).click(); };
const pick = () => page.getByRole("button", { name: /Kráľová Mária/ }).click();

await page.goto(`${BASE}/panel`);
await page.getByLabel("Párovací kód").fill(code);
await audit("párovanie");
await shot("parovanie");
await page.getByRole("button", { name: "Spárovať tablet" }).click();
await page.getByRole("heading", { name: "Vyberte svoje meno" }).waitFor();
await page.getByAltText("Logo Ukážkové stavby s.r.o.").waitFor();
const colors = await page.$$eval(".panel-bubble", (l) => l.map((b) => getComputedStyle(b).borderTopColor));
assert.ok(colors.length > 1 && new Set(colors).size === Math.min(colors.length, 8), `farby bublín: ${colors}`);
await audit("mená");
await shot("mena");

// Nesprávny PIN: privítanie, X a dôvod
await pick();
await page.getByRole("heading", { name: "Dobrý deň, Mária" }).waitFor();
await audit("PIN");
await shot("privitanie");
await enterPin(pin === "0000" ? "1111" : "0000");
await page.locator(".panel-mark.text-mark-no").waitFor();
await shot("zly-pin");

// Príchod: fajka, čas, potom späť na zoznam
await enterPin(pin);
await page.getByRole("button", { name: /PRÍCHOD/ }).waitFor();
await audit("výber");
await shot("vyber");
await page.getByRole("button", { name: /PRÍCHOD/ }).click();
await page.getByText("Príchod zapísaný").waitFor();
assert.equal(await page.locator(".panel-mark.text-accent-600").count(), 1);
await audit("zapísané");
await shot("zapisane");
await page.getByText("Ťuknutím pokračujte").click();
await page.getByText(/V práci od/).waitFor();

// Server zápis odmietne: tmavomodré X, dôvod a návrat k tlačidlám
await pick();
await enterPin(pin);
await page.route("**/api/panel/events", (r) => r.fulfill({ status: 409, contentType: "application/json", body: JSON.stringify({ detail: "Mesiac je uzavretý." }) }));
await page.getByRole("button", { name: /ODCHOD/ }).click();
await page.getByText("Odchod sa nezapísal").waitFor();
assert.equal(await page.locator(".panel-mark.text-mark-no").count(), 1);
await audit("nezapísané");
await shot("nezapisane");
await page.getByText("Ťuknutím pokračujte").click();
await page.getByText("Mesiac je uzavretý.").waitFor();
await page.unroute("**/api/panel/events");

// Bez signálu sa záznam uloží v tablete a po pripojení sa odošle; logo ostáva
await ctx.setOffline(true);
await page.getByRole("button", { name: /ODCHOD/ }).click();
await page.getByText("Odchod zapísaný").waitFor();
await page.getByText("Tablet je bez signálu. Záznam je uložený a odošle sa sám.").waitFor();
await page.getByText("Ťuknutím pokračujte").click();
await page.getByText("Bez signálu, čaká 1").waitFor();
await page.getByAltText("Logo Ukážkové stavby s.r.o.").waitFor();
await ctx.setOffline(false);
await page.getByText("Pripojené").waitFor();

// Na výšku a v tmavom režime
await page.setViewportSize({ width: 800, height: 1280 });
await audit("na výšku");
await shot("na-vysku");
await page.evaluate(() => { document.documentElement.dataset.theme = "dark"; });
await page.evaluate(async () => { await new Promise(requestAnimationFrame); await Promise.allSettled(document.getAnimations().map((a) => a.finished)); await new Promise(requestAnimationFrame); });   // merajú sa až ustálené farby
await audit("tmavý režim");
await shot("tmavy");
await browser.close();
await api("DELETE", `/organizations/${org}/logo`);
if (problems.length) { console.error(problems.join("\n")); process.exit(1); }
console.log("Dochádzkový panel je v poriadku.");
