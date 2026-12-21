# Etapa 9 – sklad (MVP 2)

Dátum: 19. 12. 2026 · vetva `feat/sklad` (vychádza z `main`, len lokálne)

## Čo bolo vytvorené

**Databáza** (migrácia `20261219001100_stock_warehouse.sql`, schéma `stock`):

- `stock.warehouses`: sklady firmy. Kód je unikátny bez ohľadu na veľkosť písmen, sklad môže byť priradený k stavbe.
  - Mena ocenenia sa určí pri založení (predvolená mena firmy) a už sa nemení. Hodnota zásob tak nezmení význam ani pri zmene nastavení firmy.
  - Sklad so zásobou nemožno zrušiť.
- `stock.materials`: katalóg materiálu s kódom, mernou jednotkou, typom nákladu a minimálnou zásobou. Mernú jednotku materiálu s pohybmi nemožno zmeniť.
- `stock.balances`: stav zásoby (množstvo a hodnota) pre každý sklad a materiál.
  - Mení sa výhradne funkciami pohybov.
  - Kontroly v databáze: množstvo ≥ 0, hodnota ≥ 0, a bez množstva nemôže zostať hodnota.
- `stock.movements`: nemenný denník pohybov (príjem, výdaj, inventúra, storno) s poradovým číslom.
  - Množstvo má znamienko (+ príjem, − výdaj).
  - Jednotková cena je generovaný stĺpec.
- Stĺpec `controlling.cost_entries.stock_movement_id` prepája náklad stavby s výdajkou.

**Ocenenie a pravidlá:**

- **Vážený aritmetický priemer** (zákon o účtovníctve § 25).
  - Príjem pridá `round(množstvo × cena, 2)`.
  - Výdaj sa ocení `round(množstvo × hodnota / stav, 2)`.
  - Výdaj celého zostatku vezme celú zostatkovú hodnotu, takže na sklade nezostanú centy po zaokrúhlení.
- **Záporný stav nie je dovolený.** Každý pohyb zamkne riadok zásoby, takže súbežné výdaje sa nemôžu prekryť.
- **Výdajka na stavbu** zapíše skutočný náklad stavby: zdroj „sklad“, typ nákladu z katalógu, voliteľne kód položky rozpočtu. Náklad sa nedá ručne meniť ani mazať.
  - Stavba musí byť v mene skladu. Prepočet mien zatiaľ nie je.
- **Inventúra** nastaví napočítaný stav a vyžaduje dôvod.
  - Manko odíde v priemernej cene, prebytok sa ocení priemernou cenou.
  - Pri prebytku na prázdnom sklade treba zadať cenu.
- **Storno pohybu** vyžaduje dôvod.
  - Výdaj sa dá stornovať kedykoľvek: vráti presne vydané množstvo a hodnotu a náklad stavby sa archivuje.
  - Príjem alebo inventúra sa dá stornovať, iba ak je posledným pohybom daného materiálu na sklade. Tak sa nepokazí priemerná cena neskorších výdajov.
  - Dvojité storno ani storno storna nie sú možné.

**API** (`app/routers/stock.py`):

- Sklady: `GET` a `POST /organizations/{org}/warehouses`, `PATCH /warehouses/{id}`.
- Katalóg: `GET` a `POST /organizations/{org}/materials` (hľadanie, filter pod minimom), `PATCH /materials/{id}`.
- Zásoby a pohyby: `GET /organizations/{org}/stock` (stav, priemerná cena, hodnota), `GET /organizations/{org}/stock-movements` (filtre podľa skladu, materiálu a stavby).
- Pohyby: `POST /warehouses/{id}/receipts | issues | adjustments`, `POST /stock-movements/{id}/reverse`.

**Web** (stránka „Sklad“ v menu):

- Prepínač skladov a upozornenie na materiál pod minimálnou zásobou.
- Zásoby s priemernou cenou a hodnotou skladu.
- Posledné pohyby so stornom a dôvodom.
- Katalóg materiálu.
- Formuláre podľa oprávnení: výdajka na stavbu, príjemka, inventúra, nový materiál, nový sklad.
- Náklady zo skladu majú v zozname nákladov stavby označenie „zo skladu“ namiesto tlačidla Stornovať.

## Oprávnenia

| Rola | Vidieť | Príjem | Výdaj na stavbu | Katalóg, sklady, inventúra, storno |
|---|---|---|---|---|
| Vlastník, skladník | áno | áno | všetky stavby | áno |
| Účtovník | áno | nie | nie | áno |
| Projektový manažér, stavbyvedúci | áno | áno | pridelené stavby | nie |
| Majster | áno | nie | pridelené stavby | nie |
| Zamestnanec, iné roly | nie | nie | nie | nie |

- Kto vidí náklady stavby, vidí aj výdaje zo skladu na ňu.
- Všetko vynucujú RLS politiky a funkcie v databáze. Tabuľky zásob a pohybov nemajú pre používateľov žiadne právo zápisu.

## Testy

API na tejto vetve: **26 testov, všetky prechádzajú**, z toho 4 nové v `tests/test_stock.py`:

1. **Vážený priemer a náklad stavby.**
   - Príjmy 10 × 10,00 a 5 × 13,3333 dávajú 15 ks za 166,67 € (priemer 11,1113).
   - Výdaj 4 ks stojí 44,45 €, výdaj zvyšných 11 ks presne 122,22 €.
   - Na stavbe je spolu presne 166,67 € a sklad má 0 ks / 0,00 €.
   - Overené ďalej: záporný stav, materiál s nulovou cenou (bez nákladu), minimálna zásoba, budúci dátum, duplicitné kódy, zmena MJ, zrušenie skladu so zásobou a stavba v inej mene.
2. **Storno a inventúra.**
   - Storno výdaja vráti 3 ks / 22,50 € a náklad stavby klesne na 0.
   - Príjem s ďalším pohybom stornovať nejde, posledný príjem áno.
   - Inventúra: manko −0,5 ks = −3,75 €, prebytok, nulovanie a cena pri prázdnom sklade.
   - Priame SQL nemení stav, pohyby ani náklady zo skladu.
3. **Roly a izolácia.** Overená je matica oprávnení z tabuľky vyššie a konečný stav 99 ks. Cudzia firma nevidí nič a nemôže použiť cudzí materiál ani vydať na cudziu stavbu (API aj RLS).
4. **Súbežné výdaje.** Dva výdaje po 6 ks z 10 ks v dvoch spojeniach: druhý čaká na zámok a je odmietnutý, na stavbe je náklad 6,00 €.

Web: `tsc`, `eslint` a `next build` prechádzajú.

## Chyby nájdené počas testov a opravené

- Predvolená mena firmy je v `core.organization_settings`, nie v `core.organizations`. Riešenie je mena pevne určená skladu pri založení, čo je zároveň bezpečnejšie.
- V BEFORE triggri ešte nie je vypočítaný generovaný stĺpec (`unit_cost`), preto ochrana nemennosti pohybov hlásila zmenu aj pri označení storna. Stĺpec je z porovnania vylúčený.

## Čo ešte nie je implementované alebo overené

- Presun medzi skladmi, rezervácie materiálu pre stavbu a objednávky u dodávateľov.
- Väzba príjemky na prijatú faktúru (modul faktúr je na vetve `feat/faktury`) a čiarové alebo QR kódy.
- Výdaj s prepočtom mien a vrátenie nespotrebovaného materiálu zo stavby (zatiaľ storno výdaja).
- Inventúrny súpis na tlač a export zásob.
- Zatiaľ neoverené so skutočným Supabase, Vercel a S3.
