# Etapa 8 – faktúry, úhrady a cash flow (MVP 2)

Dátum: 19. 12. 2026 · vetva `feat/faktury` (vychádza z `main`, len lokálne)

## Čo bolo vytvorené

**Databáza** (migrácia `20261219001000_finance_invoices.sql`, schéma `finance`):

- `finance.invoices`: hlavička faktúry. Obsahuje:
  - smer (prijatá alebo vydaná), stav (návrh, schválená, stornovaná) a režim DPH (štandardná, prenesenie daňovej povinnosti, oslobodené);
  - partnera (IČO s kontrolou kontrolnej číslice, DIČ, IČ DPH), dátumy vystavenia, DUZP a splatnosti;
  - súčty (`total_net`, `total_vat`, `total_gross`, `paid_amount`). Tie počítajú iba triggre, ručne sa nemenia.
- `finance.invoice_lines`: riadky. Sadzba DPH je len 0, 5, 19 alebo 23 %. Riadok má typ nákladu a kód položky rozpočtu. Suma bez DPH je generovaný stĺpec `round(množstvo × cena, 2)`.
- `finance.payments`: úhrady. Dajú sa iba zapísať alebo zrušiť, nie upraviť.
- `finance.number_series`: číselná rada vydaných faktúr pre každú firmu a rok.
- Stĺpec `controlling.cost_entries.invoice_id` prepája náklad stavby s faktúrou.

**Výpočty a pravidlá:**

- **Rekapitulácia DPH** sa počíta po sadzbách zo súčtu základov, nie po riadkoch. Zaokrúhľuje sa polovica nahor na centy. Pri prenesení daňovej povinnosti alebo oslobodení je DPH vždy 0. Riadok so sadzbou nad 0 % vtedy databáza odmietne, aj pri neskoršej zmene režimu.
- **Mena** sa vždy preberá zo stavby. Databáza ju nedovolí zmeniť.
- **Duplicitná prijatá faktúra** (rovnaké IČO alebo meno dodávateľa a rovnaké číslo) skončí chybou 409. Stornovaná faktúra sa nepočíta, takže opravnú faktúru s rovnakým číslom zapísať možno.
- **Schválenie prijatej faktúry** (`finance.approve_invoice`):
  - faktúra sa uzamkne;
  - suma bez DPH sa zapíše ako skutočný náklad stavby, zoskupená podľa položky rozpočtu a typu nákladu;
  - náklady z faktúry sa nedajú ručne meniť ani mazať, menia sa iba schválením alebo stornom faktúry.
- **Vystavenie vydanej faktúry**:
  - číslo `FA{rok}-0001` sa pridelí v tej istej transakcii, takže v rade nevzniká medzera ani pri neúspešnom schválení;
  - variabilný symbol sa doplní automaticky;
  - číslo nemožno zadať ani podvrhnúť.
- **Úhrady**:
  - zapisujú sa iba k schváleným faktúram, dátum nesmie byť v budúcnosti;
  - preplatok databáza odmietne;
  - súbežné úhrady sa radia cez zámok riadku faktúry, takže spolu faktúru preplatiť nemôžu;
  - stav úhrady je neuhradená, čiastočne alebo uhradená.
- **Storno** (`finance.cancel_invoice`) vyžaduje dôvod a faktúru bez úhrad. Náklady z faktúry sa archivujú, takže zmiznú z ukazovateľov stavby.
- **Cash flow** (`finance.cash_flow`) počíta po mesiacoch a menách:
  - skutočné príjmy a výdavky z úhrad;
  - očakávané z neuhradených zostatkov v mesiaci splatnosti, a ak je faktúra po splatnosti, v aktuálnom mesiaci;
  - návrhy a stornované faktúry sa nezapočítavajú;
  - obdobie má 1 až 36 mesiacov.

**API** (`app/routers/finance.py`):

- `GET /organizations/{org}/invoices`: filtre podľa stavby, smeru a stavu, neuhradené, po splatnosti a hľadanie.
- `POST /projects/{id}/invoices`; `GET`, `PATCH` a `DELETE /invoices/{id}`.
- `POST /invoices/{id}/lines`, `DELETE /invoice-lines/{id}`.
- `POST /invoices/{id}/approve` (s verziou pre optimistický zámok), `POST /invoices/{id}/cancel`.
- `POST /invoices/{id}/payments`, `DELETE /payments/{id}`.
- `GET /organizations/{org}/cash-flow?date_from&date_to[&project_id]`: vracia aj pohľadávky a záväzky po splatnosti.

**Web:**

- V menu pribudli položky „Faktúry“ a „Cash flow“ a stavba má novú záložku „Faktúry“.
- Zoznam faktúr má filtre (prijaté, vydané, neuhradené, po splatnosti, návrhy), hľadanie a súčty v centoch. Súčty sa zobrazia iba pri jednej mene.
- Detail faktúry obsahuje:
  - údaje faktúry, riadky a rekapituláciu DPH;
  - schválenie alebo vystavenie s potvrdením;
  - úhrady (zapísať, zrušiť), storno s dôvodom a zmazanie návrhu.
- Pri zápise riadku prijatej faktúry sa ponúknu kódy z platného rozpočtu stavby.
- Stránka cash flow obsahuje:
  - výber obdobia, firemný alebo stavbový pohľad;
  - 6 dlaždíc (prijaté a zaplatené úhrady, čistý tok, čistý tok s očakávanými, pohľadávky a záväzky po splatnosti);
  - graf príjmov a výdavkov (očakávané šrafované), tooltip a tabuľku hodnôt.
- Náklady z faktúr majú v zozname nákladov označenie „z faktúry“ namiesto tlačidla Stornovať.

## Oprávnenia

| Rola | Čítať | Zapisovať návrh | Schváliť / stornovať | Úhrady |
|---|---|---|---|---|
| Vlastník, účtovník | všetky stavby | áno | áno | áno |
| Projektový manažér | pridelené stavby | áno | áno | nie |
| Stavbyvedúci | pridelené stavby | áno | nie | nie |
| Zamestnanec, iné roly | nie | nie | nie | nie |

- Firemný cash flow vyžaduje `dashboard.finance.read` alebo `invoice.read.all`. Cash flow stavby stačí s čítaním faktúr stavby.
- Všetko vynucujú RLS politiky a funkcie v databáze. Web iba skrýva tlačidlá.
- Citlivé stĺpce (súčty, stav, číslo vydanej faktúry, uhradená suma) nemajú právo `UPDATE`. Menia ich iba schvaľovacie a úhradové funkcie.

## Testy

API: **30 testov, všetky prechádzajú**, z toho 8 nových v `tests/test_finance.py`:

1. **DPH a zaokrúhlenie.** 3 × 0,02 € pri 23 % dáva DPH 0,01, nie 0,00 po riadkoch. Kontrolná faktúra so sadzbami 5, 19 a 23 % dáva 120,26 + 20,02 = 140,28. Zmazanie riadku súčty prepočíta. Overené je aj prenesenie daňovej povinnosti, zmena režimu a validácie (zlé IČO, splatnosť pred vystavením, chýbajúce číslo).
2. **Duplicita a mena.** Duplicitné číslo od toho istého dodávateľa vráti 409, od iného dodávateľa prejde. Menu nemožno zmeniť ani priamo v databáze.
3. **Schválenie prijatej faktúry.** Náklady vzniknú bez DPH a zoskupené: 350,01 € na položku 001 a 120 € práca. Ukazovateľ skutočných nákladov stavby ukáže 470,01. Overené ďalej:
   - zámok faktúry cez API aj priame SQL (súčty, riadky, stav, náklady);
   - storno s úhradou dostane 409, po zrušení úhrady prejde a náklady klesnú na 0;
   - číslo stornovanej faktúry možno použiť znova.
4. **Číselná rada.** Poradie je FA2026-0001 až 0003 bez medzier, neúspešné schválenie číslo nespotrebuje, každá firma má vlastnú radu a vydaná faktúra nevytvára náklad.
5. **Úhrady.** Preplatok, budúci dátum, nulová suma aj úhrada k návrhu sú odmietnuté. Overené sú stavy čiastočne a uhradená, nemennosť úhrady a filtre neuhradených a po splatnosti.
6. **Roly a izolácia.** Overená je matica oprávnení z tabuľky vyššie, cudzia firma nevidí nič (API aj RLS) a firemný a stavbový cash flow podľa roly.
7. **Cash flow.** Mesačné sumy sedia na cent s ručným výpočtom vrátane faktúry po splatnosti. Návrh a storno sa nepočítajú. Obdobie mimo 1–36 mesiacov vráti 422.
8. **Súbežné úhrady.** Dve úhrady po 100 € na faktúru 123 € v dvoch spojeniach: druhá čaká na zámok a je odmietnutá.

Web: `tsc`, `eslint` a `next build` prechádzajú. Graf cash flow bol vykreslený v prehliadači so vzorovými dátami a vizuálne skontrolovaný.

## Chyby nájdené počas testov a opravené

- Riadky a úhrady padali na spoločnom triggri `core.stamp_creator`, ktorý vyžaduje stĺpce `updated_by` a `version`. Dostali vlastný trigger `finance.stamp_child`.
- Zmena čísla vydanej faktúry sa ticho ignorovala. Teraz vráti zrozumiteľnú chybu 422.
- IČO v testoch kolidovalo s inými testami, preto má finančný test vlastný rozsah.

## Čo ešte nie je implementované alebo overené

- Dobropisy (záporné faktúry) a zálohové faktúry. Schválenie sumu ≤ 0 odmietne.
- Oddelenie povinností (kto faktúru zapísal, ju nesmie schváliť) a limity schvaľovania.
- PDF vydanej faktúry a odoslanie e-mailom, QR platba (PAY by square).
- Párovanie úhrad z bankového výpisu a kurzy mien (cash flow sa preto zobrazuje po menách, bez prepočtu).
- Napojenie na dashboard (karta cash flow) a pripomienky splatnosti.
- Zatiaľ neoverené so skutočným Supabase, Vercel a S3. Nasadenie čaká na prihlásenie.
- Moduly dochádzky a denníka sú na samostatných vetvách. Po zlúčení treba spustiť celú sadu testov spolu.
