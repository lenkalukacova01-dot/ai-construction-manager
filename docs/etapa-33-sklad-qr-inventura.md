# Etapa 33: Sklad, QR kódy, mobilné skenovanie a inventúra (fázy 4 až 8)

Rozšírenie existujúceho skladu. Pôvodné sklady, materiál, zásoby aj pohyby ostávajú, nič sa nezdvojuje.

## 1. Čo bolo vytvorené

- **Sklady a pozície:** typ skladu, adresa, GPS, zodpovedný skladník, zóny, regály, pozície s vlastným QR kódom.
- **Karta položky:** druh (spotrebný materiál, náradie, drobný inventár, vratný obal), kategória, výrobca, katalógové a výrobné číslo, dodávateľ, minimum, cena, obvyklá pozícia, technické parametre, fotografie a dokumenty, stav podľa skladu a pozície, celá história.
- **Operácie:** príjem, výdaj na stavbu, presun, vrátenie, odpis, reklamácia, výpožička osobe a jej vrátenie. Každá má číslo dokladu, stav pred a po, autora, dôvod, PDF doklad a voliteľnú fotografiu.
- **Schvaľovanie:** výdaj nad nastavenú hodnotu (predvolene 1 000 €), odpis, reklamácia a citlivé položky čakajú na schvaľovateľa. Dovtedy sa stav nemení.
- **Skenovanie `/scan`:** kamera, fotografia alebo vyhľadanie, tlačidlá SČÍTAŤ, PRIDAŤ, ODČÍTAŤ a PRESUNÚŤ, súhrn s výsledným stavom pred potvrdením.
- **Práca bez signálu:** stránka sa otvorí bez internetu, zápisy sa uložia v telefóne a odošlú po pripojení. Ak sa stav medzitým zmenil, zápis sa neprepíše nasilu, ale vráti sa na rozhodnutie.
- **Inventúra:** riadna aj mimoriadna, celý sklad, kategória, položky, zóna, pozícia, opakovanie, pracovníci, skrytý evidovaný stav, manko, prebytok, nenájdené, neskontrolované, prepočítanie a schválenie.
- **Tlač QR etikiet:** filtre, jednotlivo aj hromadne, náhľad s počtom, hárky A4, vlastný rozmer, vynechanie použitých etikiet, termotlačiareň, PDF.
- **Stavby:** karta „Doprava a materiál“ s nákladmi na dopravu, mechanizáciu a materiál, nepotvrdené prevzatia a plánovaná potreba podľa harmonogramu.
- **Prehľad, upozornenia a návrh nákupu:** aplikácia navrhne množstvo, objednávku nikdy nevytvorí ani neodošle.
- **AI:** Material Manager číta spotrebu a návrh nákupu, nový Fleet Manager číta kilometre, náklady a nezrovnalosti. Mená osôb ani polohu nedostáva a nesmie nikoho označiť za vinného.

## 2. Čo je plne funkčné

Všetko z bodu 1 je napojené na databázu a prešlo skúškou podľa bodu 6.

## 3. Čo zatiaľ nefunguje alebo nie je overené

- Skenovanie bolo skúšané so simulovanou kamerou, do ktorej boli vložené skutočné vytlačené etikety. Na fyzickom telefóne (najmä iPhone) ho treba vyskúšať.
- Tlač na konkrétnej termotlačiarni nebola skúšaná. PDF má presný rozmer etikety, priamy jazyk ZPL sa nepoužíva.
- Samostatná aplikácia v App Store alebo Google Play neexistuje. Skenuje sa v mobilnom prehliadači alebo z ikony pridanej na plochu.
- Bez signálu funguje iba skenovanie, nie ostatné obrazovky. Prvé otvorenie musí byť so signálom a údaje v telefóne platia 7 dní.
- Presun sa nestornuje, opravuje sa opačným presunom. Vrátenie sa opravuje novým výdajom.
- Návrh nákupu sa do objednávky prepisuje ručne v časti Objednávky.

## 4. Zmeny v databáze

Migrácia `20261219003400_stock_extension.sql` (po `20261219003300_fleet.sql`). Nové tabuľky v schéme `stock`: settings, zones, locations, location_balances, qr_codes, requests, inventories, inventory_workers, inventory_lines, inventory_counts, counters, needs, files. Rozšírené: warehouses, materials, movements. Nové oprávnenia: `stock.transfer`, `stock.count`, `stock.approve`. Existujúce údaje sa zachovajú a položky dostanú QR kód automaticky.

**Zmena správania:** priama oprava množstva teraz vyžaduje oprávnenie schvaľovať. Skladník používa inventúru.

## 5. Potrebné nastavenia a integrácie

- `ACM_PUBLIC_APP_URL` musí byť adresa ostrej aplikácie **pred prvou tlačou etikiet**, lebo sa tlačí do QR kódu.
- Fotografie používajú existujúce úložisko dokumentov.
- Denné upozornenia používajú existujúcu dennú úlohu. Žiadna nová platená služba nie je potrebná.

## 6. Výsledky skúšok

| Skúška zo zadania | Výsledok |
|---|---|
| Vytvorenie položky a QR kódu | prešlo |
| Skenovanie mobilom | prešlo so simulovanou kamerou, na telefóne neskúšané |
| Príjem, výdaj, presun | prešlo (100 → 110 → 105 → 100) |
| Sčítanie nemení stav, manko 100 a 92 = 8 | prešlo |
| Rozdiel sa zapíše až po schválení | prešlo (54 → 46), skladník schváliť nemôže |
| Tlač jednotlivo, hromadne podľa filtra, PDF | prešlo, všetkých 34 etikiet v troch PDF sa dalo prečítať |
| Skenovanie bez signálu a synchronizácia | prešlo |
| Ochrana pred dvojitým zápisom (dvojklik, stratená odpoveď) | prešlo |
| Súbežná zmena stavu | prešlo, zápis sa vrátil na rozhodnutie |
| Výdaj zvýši náklad stavby, storno a vrátenie ho znížia | prešlo |
| Presun nevytvorí náklad | prešlo |
| Oddelenie firiem a oprávnenia | prešlo |

Server: 122 automatických testov prešlo, 1 je preskočený. Web: kontrola typov, pravidiel a zostavenie bez chyby.

Bezpečnosť: každá nová tabuľka má pravidlá prístupu podľa firmy, funkcie s vyššími právami majú pevnú cestu a neprihlásený ich nespustí (okrem príjmu GPS s vlastným tokenom), knižnice webu sú bez známych zraniteľností. Po odhlásení sa katalóg z telefónu zmaže.

## 7. Zostávajúce chyby

Zo skúšok neostáva otvorená žiadna známa chyba. Obmedzenia sú v bode 3.
