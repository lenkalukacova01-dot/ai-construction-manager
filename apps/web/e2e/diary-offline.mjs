// Denník bez signálu: zápis v telefóne, odoslanie po pripojení, bez zdvojenia, konflikt dňa a pripojenie k záznamu.
// Zapisuje do databázy, spúšťajte iba proti testovacej. Prostredie: BASE_URL, EMAIL, PASSWORD, SHOTS (priečinok na obrázky).
import assert from "node:assert/strict";
import { chromium } from "playwright";
const B = process.env.BASE_URL ?? "http://localhost:3000", shots = process.env.SHOTS;
const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, locale: "sk-SK", colorScheme: process.env.THEME ?? "light" });
const p = await ctx.newPage();
const shot = (n) => shots && p.screenshot({ path: `${shots}/dennik-${n}.png` });
p.on("pageerror", (e) => { throw e; });
await p.goto(B + "/login");
await p.getByLabel("E-mail").fill(process.env.EMAIL ?? "demo@example.sk");
await p.getByLabel("Heslo", { exact: true }).fill(process.env.PASSWORD ?? "Ukazka-heslo-2026");
await p.getByRole("button", { name: "Prihlásiť sa", exact: true }).click();
await p.waitForURL("**/dashboard");
// Aplikácia sa na pozadí sama pripraví na prácu bez signálu.
await p.waitForFunction(() => Object.keys(sessionStorage).some((k) => k.startsWith("acm-diary-ready")), null, { timeout: 20_000 });

const stamp = Date.now(), day = (n) => new Date(Date.UTC(2025, 0, 1 + (Math.floor(stamp / 1000) % 600) + n)).toISOString().slice(0, 10);
const write = async (date, text) => {
  await p.getByLabel("Stavba").selectOption({ index: 1 });
  await p.getByLabel("Dátum").fill(date);
  await p.getByLabel("Vykonané práce").fill(text);
};
// 1. bez signálu: otvorenie z telefónu, rozpísaný text prežije zatvorenie, zápis čaká
await ctx.setOffline(true);
await p.waitForTimeout(300);
await shot("1-bez-signalu");
await p.getByRole("link", { name: "Otvoriť zápis" }).click();
await p.waitForURL("**/diary");
await write(day(0), `Betónovanie ${stamp}`);
await p.waitForTimeout(200);
await p.reload();
assert.equal(await p.getByLabel("Vykonané práce").inputValue(), `Betónovanie ${stamp}`, "rozpísaný text sa stratil");
await shot("2-formular");
await p.getByRole("button", { name: "Uložiť v telefóne" }).click();
await p.getByText("Čaká na odoslanie").waitFor();
await shot("3-caka");
// 2. odpoveď servera sa stratí: zápis prejde, telefón to nevie a pošle ho znova
let lost = 0;
await p.route("**/api/diary/sync", async (r) => { if (lost++) return r.continue(); await r.fetch(); await r.abort(); });
await ctx.setOffline(false);
await p.waitForFunction(() => document.body.innerText.includes("Pripojené"), null, { timeout: 15_000 });
await p.getByRole("button", { name: "Pripojené" }).click();
await p.getByText("Zápis je v denníku.").waitFor({ timeout: 15_000 });
assert.ok(lost >= 2, "druhý pokus neprebehol");
await shot("4-odoslane");
// 3. ten istý deň znova: rozhodne človek, text sa pripojí iba raz
await write(day(0), `Dodatok ${stamp}`);
await p.getByRole("button", { name: "Zapísať do denníka" }).click();
await p.getByText("Za tento deň už záznam v denníku je.").waitFor({ timeout: 15_000 });
await shot("5-konflikt");
await p.getByRole("button", { name: "Pripojiť k záznamu" }).click();
await p.getByRole("link", { name: "Otvoriť záznam" }).click();
await p.waitForURL("**/projects/*/diary/*");
const entry = await p.getByLabel("Vykonané práce").first().inputValue();
for (const t of [`Betónovanie ${stamp}`, `Dodatok ${stamp}`]) assert.equal(entry.split(t).length - 1, 1, `„${t}“ má byť v zázname raz`);
// 4. výpadok pri vypĺňaní denníka priamo v stavbe
await p.goto(p.url().replace(/\/[^/]+$/, ""));
await p.getByRole("button", { name: "Nový denný záznam" }).click();
await ctx.setOffline(true);
await p.getByLabel("Dátum").first().fill(day(1));
await p.getByLabel("Vykonané práce").first().fill(`Zo stavby ${stamp}`);
await p.getByRole("button", { name: "Vytvoriť záznam" }).click();
await p.getByText("V telefóne čakajú zápisy do denníka: 1").waitFor();
assert.equal(await p.locator(".action-sheet:popover-open").count(), 0, "hárok sa mal po uložení zavrieť");
await shot("6-stavba-caka");
await ctx.setOffline(false);
await p.getByText("Zápis z telefónu je v denníku").waitFor({ timeout: 15_000 });
await p.getByText(`Zo stavby ${stamp}`).waitFor();
console.log("denník bez signálu v poriadku");
await browser.close();
