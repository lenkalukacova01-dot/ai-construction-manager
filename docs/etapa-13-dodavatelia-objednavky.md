# Etapa 13 – Dodávatelia a objednávky (MVP 3)

Dátum: 20. 12. 2026 · vetva `feat/dodavatelia` (z `feat/hr`). Všetko je iba lokálne, nič nebolo nahraté na GitHub.

## Čo bolo vytvorené

- **Register dodávateľov a subdodávateľov:**
  - názov, typ, IČO, DIČ, IČ DPH, adresa, kontaktná osoba, telefón, e-mail, IBAN, profesie/sortiment, poznámka;
  - IČO sa kontroluje podľa kontrolnej číslice, IBAN podľa kontrolného súčtu (medzery a malé písmená sa upravia);
  - IČO je vo firme jedinečné, dodávateľ bez IČO musí mať jedinečný názov;
  - vyhľadávanie podľa názvu, IČO alebo profesie, filter dodávateľ/subdodávateľ;
  - deaktivácia namiesto mazania (história objednávok zostáva).
- **Hodnotenie dodávateľa:** cena, kvalita, dodržanie termínov a komunikácia (1–5) s komentárom, voliteľne k stavbe. Každý používateľ má na dodávateľa a stavbu jedno hodnotenie, opätovné uloženie ho prepíše. Priemer sa zobrazuje v registri.
- **Objednávky na stavbu:**
  - hlavička: dodávateľ, predmet, termín a miesto dodania, poznámka; mena sa preberá zo stavby;
  - položky: popis, MJ, množstvo, cena bez DPH, sadzba DPH (23/19/5/0 %), voliteľne skladový materiál a položka rozpočtu;
  - sumy počíta databáza: riadok = množstvo × cena zaokrúhlené na centy, DPH zo súčtu za každú sadzbu (rovnako ako pri faktúrach).
- **Schvaľovanie:**
  - postup návrh → odoslaná → schválená; schvaľovateľ môže objednávku vrátiť s povinným dôvodom;
  - vlastnú objednávku nemožno schváliť (firma to môže povoliť v nastaveniach, napr. keď má jedného schvaľovateľa);
  - limit schvaľovania bez DPH: nad limit schvaľuje iba rola s neobmedzeným schvaľovaním (vlastník, projektový manažér);
  - číslo `OBJ-RRRR-NNNN` sa pridelí až pri schválení, bez medzier, samostatne pre každú firmu;
  - odoslaná a schválená objednávka je uzamknutá proti úpravám.
- **Príjem dodávky:**
  - čiastočný aj úplný, po položkách, s dátumom (nie v budúcnosti), dodacím listom a poznámkou;
  - prijať nemožno viac, ako bolo objednané;
  - materiálová položka sa môže prijať priamo na sklad: vznikne skladová príjemka v cene z objednávky (vážený priemer sa prepočíta);
  - stav sa sám mení na „čiastočne dodaná“ / „dodaná“.
- **Väzba na faktúry:** prijatú faktúru možno priradiť k schválenej objednávke (aj priamo z detailu objednávky). Detail ukazuje vyfakturovanú sumu a rozdiel faktúra − objednávka s upozornením, ak je faktúra vyššia.
- **Zaviazané náklady stavby:** karta Objednávky na stavbe ukazuje objednané (schválené), vyfakturované a zaviazané = objednané, ešte nevyfakturované. Uzavretá objednávka už nič nezaväzuje.
- **Storno a uzavretie:** storno vyžaduje dôvod a nie je možné, ak už bola prijatá dodávka alebo je priradená faktúra. Schválenú stornuje alebo uzavrie iba schvaľovateľ.
- **Web:** stránky Dodávatelia (register, detail, hodnotenie, nastavenie limitu), Objednávky (celá firma, filter podľa stavu, fronta „Čaká na vaše schválenie“), detail objednávky (položky, postup, príjem, faktúry), karta Objednávky na stavbe a odkaz na objednávku v detaile faktúry.

## Databáza

Migrácia `20261219001400_procurement.sql`, schéma `procurement`:

- `settings` – limit schvaľovania a povolenie vlastného schválenia pre firmu;
- `suppliers`, `supplier_evaluations` (jedno hodnotenie na používateľa, dodávateľa a stavbu);
- `number_series` – číselný rad objednávok po firmách a rokoch;
- `purchase_orders` (stavy `draft`, `submitted`, `approved`, `partially_received`, `received`, `closed`, `cancelled`), `purchase_order_lines` (`net_amount` je generovaný stĺpec, `received_qty ≤ quantity`), `receipts`;
- `finance.invoices.purchase_order_id` s cudzím kľúčom (stavba, objednávka), iba pre prijaté faktúry;
- funkcie `submit_order`, `can_approve`, `decide_order`, `cancel_order`, `receive_line` (volá `stock.receive`), `close_order`, `recalc` a triggre `guard_order`, `guard_line`, `after_line`, `finance.guard_invoice_po`.

## API

- `GET/POST /organizations/{org}/suppliers`, `GET/PATCH /suppliers/{id}`, `POST /suppliers/{id}/evaluations`
- `GET/PUT /organizations/{org}/procurement/settings`
- `GET /organizations/{org}/purchase-orders` (filter stavu, dodávateľa, `scope=approve`)
- `GET /projects/{id}/procurement` – objednávky stavby a zaviazané náklady
- `POST /projects/{id}/purchase-orders`, `GET/PATCH/DELETE /purchase-orders/{id}`
- `POST /purchase-orders/{id}/lines`, `PATCH/DELETE /purchase-order-lines/{id}`
- `POST /purchase-orders/{id}/submit | decide | cancel | close | receive`
- faktúry: `purchase_order_id` pri vytvorení a úprave, `purchase_order_number` vo výstupe

## Bezpečnosť

- RLS na všetkých tabuľkách; objednávky vidí iba ten, kto má `purchase.read` pre danú stavbu (pridelenú alebo všetky). Subdodávateľ objednávky ani register nevidí.
- Oprávnenia: `supplier.read|manage`, `purchase.read/write/approve/receive` (`.assigned` / `.all`), `purchase.approve.unlimited`, `procurement.settings.manage`.
  - projektový manažér: všetko na svojich stavbách, bez limitu, správa dodávateľov;
  - stavbyvedúci: zadáva, schvaľuje (do limitu) a prijíma na svojich stavbách;
  - majster: zadáva a prijíma na svojich stavbách, neschvaľuje;
  - skladník: číta všetky objednávky, prijíma, spravuje dodávateľov;
  - účtovník: číta všetky objednávky, spravuje dodávateľov.
- Stav, číslo a sumy objednávky mení iba schvaľovací postup v databáze (triggre to vynútia aj pri priamom zápise). Prijaté množstvo mení iba príjem.
- Príjem na sklad overí aj skladové oprávnenie (`stock.receive`): majster môže prijať dodávku na stavbu, ale nie na sklad.
- Optimistické zamykanie (verzia) pri všetkých krokoch postupu; každý zápis sa zapisuje do auditu.

## Testy

`apps/api/tests/test_procurement.py` – 3 testy, všetky prešli:

1. **Register a hodnotenie:** IČO duplicitné (409) a s chybnou kontrolnou číslicou (422), chybný IBAN (422), normalizácia IBAN, jedinečný názov bez IČO, kto smie pridať dodávateľa, vyhľadávanie, priemer hodnotení (3,125 → 3,13) a prepísanie vlastného hodnotenia, deaktivácia a zákaz objednávky u neaktívneho, zastaraná verzia (409), izolácia firiem (cudzí dodávateľ aj cudzia stavba).
2. **Celý postup:** sumy s DPH vypočítané ručne (176,00 + 40,30 = 216,30 vrátane zaokrúhlenia 0,9999 → 1,00), odoslanie bez položiek (422), uzamknutie po odoslaní, majster neschvaľuje, vlastná objednávka a limit (403), fronta schvaľovania, vrátenie s dôvodom, číslovanie 0001/0002, príjem: budúci dátum a prekročenie (422), majster na sklad (403), skladová karta 4 ks / 22,00 € a 10 ks / 55,00 €, faktúra iba k schválenej objednávke a iba prijatá, vyfakturované a rozdiel, zaviazané náklady pred a po storne a po uzavretí, viditeľnosť pre subdodávateľa, inú stavbu, sklad a cudziu firmu.
3. **Vlastné schválenie a zamykanie:** bez nastavenia ani majiteľ neschváli vlastnú objednávku, po povolení áno; zastaraná verzia (409).

Celá sada: **50 testov prešlo** (vrátane faktúr po úprave väzby na objednávky). Ruff bez chýb. Web: TypeScript, ESLint a `next build` bez chýb, vizuálna kontrola zoznamu objednávok a formulára príjmu.

## Nájdené a opravené chyby

- Číslo objednávky bolo jedinečné v celej databáze, takže druhá firma nemohla schváliť svoju prvú objednávku `OBJ-2026-0001` (chyba 409). Opravené na jedinečnosť v rámci firmy; odhalil ju test.
- Test predpokladal, že majster prijme materiál na sklad. Skladový modul to správne odmietol, preto je pravidlo teraz výslovne zdokumentované a otestované.

## Čo ešte nie je implementované

- Odoslanie objednávky dodávateľovi e-mailom a tlač/PDF objednávky.
- Objednávky na dashboarde v časti „Čaká na vás“ (zatiaľ len stránka Objednávky s frontou na schválenie).
- Úprava jednotlivej položky vo webe (API to vie; vo webe sa položka odstráni a pridá znova).
- Dopytovanie viacerých dodávateľov a porovnanie cenových ponúk.
- Rámcové zmluvy a zmluvy so subdodávateľmi (zádržné, súpis vykonaných prác).
