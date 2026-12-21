# Etapa 29 – Automatické čítanie dokumentov na pozadí a schválené zmenové listy v ekonomike a harmonograme

Stav:
- **Funkčné testy API prešli: 94 z 94.** Pribudli 2 nové testy.
- **Web sa zostaví bez chýb** (`tsc`, `eslint`, `next build`).
- Obrazovky neboli vyskúšané v prehliadači so skutočným prihlásením, lebo lokálne nebeží Supabase Auth.

## Čo vzniklo

### 1. Automatické čítanie textu dokumentov
- Nová plánovaná úloha `GET /api/v1/internal/documents/text-index/run`. Chráni ju rovnaký kľúč `ACM_CRON_SECRET` ako e-maily.
- Úloha prečíta text nových (aktuálnych) verzií dokumentov, takže netreba klikať „Prečítať text“. Pracuje po dávkach (20 súborov, najviac približne 50 s) a vráti, či ešte niečo zostáva.
- Ak je dokument sken, úloha použije **iba OCR na serveri (Tesseract)**. Platené OCR cez AI sa na pozadí nikdy nespúšťa.
- Firma môže automatické čítanie vypnúť v Nastavenia → Organizácia, prepínačom „Automaticky čítať text nahratých dokumentov“.
- Ak súbor nejde prečítať (napr. výpadok úložiska), úloha ho skúsi znova najskôr o 15 minút a najviac trikrát. Jeden zlý súbor nezastaví ostatné.
- Bezpečnosť:
  - Úloha beží pod rolou `service_role` a smie iba tri výslovne povolené funkcie: zoznam čakajúcich verzií, záznam pokusu a uloženie textu. Priamy zápis do tabuliek nesmie (overené testom).
  - Bežný používateľ tieto funkcie volať nesmie (overené testom).
  - Firma, stavba a dokument sa pri uložení dopĺňajú z verzie dokumentu, takže sa nedajú podvrhnúť.
  - Text uložený úlohou vidí rovnako iba ten, kto vidí dokument (RLS).

### 2. Schválené zmenové listy v ekonomike (controlling)
- Pri položke zmenového listu sa dá zadať **odhad vlastného nákladu na MJ**. Je to interný údaj a vidí ho iba ten, kto má prístup k ekonomike stavby.
- Do ekonomiky sa započítajú **iba schválené** zmenové listy. Zmeny na schválení sú zobrazené zvlášť.
- Na stránke Ekonomika pribudla karta „Schválené zmenové listy“:
  - zmluvná cena so zmenami;
  - plánované náklady so zmenami (rozpočet + odhad nákladov zmien);
  - plánovaná marža so zmenami;
  - predĺženie termínu a suma zmien, ktoré čakajú na schválenie.
- Po položkách rozpočtu (podľa kódu) sa ukáže náklad zmien a upravený plán. Prognóza nákladov (EAC) počíta s upraveným plánom.
- **Prognóza marže** sa pri schválených zmenách počíta zo zmluvnej ceny so zmenami. Inak by sa práce naviac javili ako strata.
- **Pôvodný rozpočet sa nemení.** Schválený rozpočet zostáva uzamknutý a zmeny sa k nemu pripočítavajú.
- Ak položka schválenej zmeny nemá odhad nákladu, aplikácia ho **nedomýšľa**. Upozorní, koľko takých položiek je. Ich náklad sa prejaví, až keď sa zapíšu skutočné náklady.
- V zozname zmenových listov stavby pribudla dlaždica „Odhad nákladu schválených zmien“ s počtom položiek bez odhadu.

### 3. Schválené zmenové listy v harmonograme
- Harmonogram ukazuje **termín dokončenia po schválených zmenách**: zmluvný termín + predĺženie zo zmenových listov.
- Porovná ho s koncom podľa nadväzností činností. Ukáže buď „harmonogram končí o X dní neskôr“ (červeno), alebo rezervu.
- AI predikcia oneskorenia porovnáva harmonogram s **upraveným termínom**, nie s pôvodným.

## Databáza
Migrácia `20261219002800_auto_index_change_impact.sql`:
- `core.organization_settings.auto_index_documents`, predvolene zapnuté.
- `documents.index_attempts`: pokusy o prečítanie. Má RLS bez politík, takže je priamo neviditeľná.
- Funkcie pre plánovanú úlohu (iba `service_role`): `documents.pending_text_index`, `documents.mark_index_attempt`, `documents.store_text_index`.
- Riadky zmenových listov majú nový stĺpec `unit_cost` a vypočítaný `cost_amount`.
- `changes.project_summary` vracia aj `approved_cost` (iba s oprávnením na ekonomiku) a `approved_lines_without_cost`.
- `changes.revised_deadline(projekt)` vracia zmluvný termín, predĺženie a upravený termín. Smie ju volať ten, kto vidí harmonogram, zmeny alebo ekonomiku.
- `controlling.project_indicators` dopĺňa:
  - `changes`, `revised_contract_value`, `revised_planned_cost`, `revised_planned_margin`, `revised_consumption_pct`;
  - pri položkách `change_cost`, `change_price`, `revised_planned_cost`, `revised_variance`.

## API
- `GET/POST /internal/documents/text-index/run` – plánovaná úloha.
- `PATCH /organizations/{id}/security` – nové pole `auto_index_documents`.
- Zmenové listy: `unit_cost` pri vytvorení a úprave položky. V detaile sú `unit_cost` a `cost_amount` skryté bez oprávnenia na ekonomiku.
- `GET /projects/{id}/schedule` – pribudli `contract_end`, `extension_days`, `revised_end`, `finish_vs_deadline_days`.
- `GET /projects/{id}/indicators` – rozšírené ukazovatele (pozri vyššie).

## Testy (`tests/test_auto_index_changes.py`)
- **Čítanie na pozadí:**
  - bez kľúča alebo so zlým kľúčom 401;
  - DOCX a DXF (aj s prehľadom výkresu) sa prečítajú;
  - firma, ktorá to vypla, sa preskočí;
  - pri nedostupnom súbore sa zapíše 1 pokus a súbor sa hneď znova neskúša;
  - text má prázdne `indexed_by` a dá sa nájsť;
  - `service_role` nesmie priamo mazať z tabuliek a používateľ nesmie volať funkcie úlohy.
- **Zmeny v ekonomike – presné hodnoty:**
  - rozpočet 70 000 €, zmluva 100 000 € a skutočné náklady 30 000 €;
  - schválená zmena +6 000 € s odhadom nákladu 3 500 € → zmluva 106 000 €, plán 73 500 €, marža 32 500 €;
  - zmena na schválení (−800 €) sa nezapočíta;
  - položka bez odhadu sa spočíta medzi upozornenia;
  - pôvodný rozpočet sa nezmení.
- **Harmonogram:** +14 dní → termín 14. 11. 2026. Činnosť do 20. 11. znamená o 6 dní neskôr. Predikcia použije nový termín.
- **Celkovo: 94 testov prešlo.** `ruff` je bez chýb.

## Čo nefunguje alebo obmedzenia
- **Plánovanie úlohy si nastavíte pri nasadení** (Vercel Cron, GitHub Actions alebo cron na serveri). Na bezplatnom pláne Vercelu beží cron najviac raz denne.
- Skrývanie odhadu nákladu bez oprávnenia na ekonomiku je v kóde, ale **test ho nepokrýva**. Všetky predvolené roly, ktoré vidia zmenové listy, vidia aj ekonomiku. Overí sa pri vlastnej role.
- Zmenový list sa nepremieta do položiek harmonogramu (nové činnosti treba doplniť ručne). Premieta sa iba do termínu dokončenia.
- Odhad nákladu zmeny sa po schválení nedá upraviť, lebo schválený zmenový list je uzamknutý. Oprava sa robí novým zmenovým listom.
