# Etapa 12 – HR: personálna karta, doklady, dovolenky a neprítomnosti (MVP 2)

Dátum: 20. 12. 2026 · vetva `feat/hr` (z `feat/harmonogram`). Všetko je iba lokálne, nič nebolo nahraté na GitHub.

## Čo bolo vytvorené

- **Personálna karta zamestnanca:**
  - organizačná jednotka, nadriadený, dátum nástupu a skončenia, stav pracovného pomeru, druh zmluvy;
  - úväzok, týždenný pracovný čas, pracovný rozvrh, kvalifikácia;
  - telefón, e-mail, kontakt v núdzi a poznámka.
- **Personálne doklady s dátumom platnosti:**
  - typy: zmluvy, dodatky, dohody, potvrdenia, školenia BOZP, odborné preukazy, lekárske prehliadky, OOPP, prevzatie pomôcok, certifikáty;
  - stav „platný / končí o X dní / neplatný“;
  - archivácia starých dokladov namiesto mazania.
- **Upozornenia na končiacu platnosť:**
  - zobrazujú sa na stránke Zamestnanci a na dashboarde;
  - hranicu (predvolene 30 dní) si firma nastaví sama.
- **Žiadosti o neprítomnosť:**
  - druhy: dovolenka, lekár, neplatené voľno, platené voľno, PN, prekážka v práci a iná neprítomnosť;
  - celé dni alebo poldeň;
  - zamestnanec žiada za seba, HR môže zadať žiadosť aj za iného.
- **Výpočet dní:** počítajú sa pracovné dni bez víkendov a sviatkov z firemného kalendára. Počet sa uloží pri podaní žiadosti.
- **Schvaľovanie:**
  - schvaľuje stavbyvedúci alebo projektový manažér stavby, na ktorej zamestnanec pracuje, alebo HR;
  - zamietnutie vyžaduje dôvod;
  - žiadateľ môže čakajúcu žiadosť upraviť alebo zrušiť, schválenú môže zrušiť iba schvaľovateľ.
- **Konflikty kapacít pri schvaľovaní:**
  - kto ďalší z tých istých stavieb chýba v rovnakom čase;
  - či má zamestnanec na tieto dni už zapísanú dochádzku;
  - zostatok dovolenky po schválení, s upozornením, ak by bol záporný.
- **Nárok na dovolenku** po rokoch (nárok a prenesené dni). Prehľad ukazuje čerpané, čakajúce a zostávajúce dni.
- **Firemný kalendár sviatkov:**
  - tlačidlo doplní štátne sviatky SR podľa zákona platného v decembri 2026;
  - od roku 2025 nie je voľno 1. 9. ani 17. 11., v roku 2026 dočasne ani 8. 5. a 15. 9.;
  - kalendár sa dá upraviť, keď sa zákon zmení.
- **Podklady pre mzdy:** mesačný prehľad schválených neprítomností po druhoch v pracovných dňoch, s exportom do CSV. Mzdy systém nepočíta.
- **Web:**
  - nová stránka „Neprítomnosti“ (moje žiadosti, nárok, schvaľovanie, mesačný prehľad tímu, podklady pre mzdy);
  - detail zamestnanca s kartou, dokladmi, dovolenkou a neprítomnosťami;
  - stránka „Sviatky a nastavenia“;
  - dashboard má kartu „Ľudia“ (dnes neprítomní, neplatné a končiace doklady) a schvaľovanie neprítomností v karte „Čaká na vás“.

## Databáza

Migrácia `supabase/migrations/20261219001300_hr_leave.sql` v schéme `workforce`:

- **Tabuľky:**
  - `employee_cards` (karta, 1 na zamestnanca);
  - `employee_documents` (doklady);
  - `hr_settings` (hranica upozornení);
  - `holidays` (sviatky);
  - `leave_balances` (nárok po rokoch);
  - `leave_requests` (žiadosti).
- **Funkcie:**
  - výpočet a prehľady: `working_days`, `warning_days`, `vacation_days`, `leave_overlaps`;
  - prístup: `in_team`, `can_approve_leave`, `can_see_leave`, `leave_note`;
  - schvaľovanie: `decide_leave`;
  - strážny spúšťač `guard_leave`.
- **Kontroly:**
  - koniec nie je pred začiatkom, žiadosť nepresahuje cez prelom rokov;
  - poldeň iba na jeden deň, zamietnutie iba s dôvodom;
  - nárok v násobkoch pol dňa;
  - platnosť dokladu nie je pred vydaním, skončený pracovný pomer má dátum skončenia.

## API

- **Karta:** `GET`, `PUT /employees/{id}/card`. Pribudol aj `GET /employees/{id}` (detail zamestnanca).
- **Doklady:**
  - `GET` a `POST /employees/{id}/documents`;
  - `PATCH /employee-documents/{id}` (úprava aj archivácia);
  - `GET /organizations/{org}/hr/expiring`.
- **Nastavenia a sviatky:**
  - `GET` a `PUT /organizations/{org}/hr/settings`;
  - `GET` a `POST /organizations/{org}/holidays`, `DELETE /holidays/{id}`;
  - `POST /organizations/{org}/holidays/suggest?year=`.
- **Nárok:** `GET`, `PUT /employees/{id}/leave-balance`.
- **Žiadosti:**
  - `GET /organizations/{org}/leave-requests?scope=mine|approve|all&month=&status=&employee_id=`;
  - `POST /organizations/{org}/leave-requests`;
  - `PATCH /leave-requests/{id}`;
  - `POST /leave-requests/{id}/cancel` a `POST /leave-requests/{id}/decide`.
- **Podklady pre mzdy:** `GET /organizations/{org}/leave/summary?month=` a `.../summary.csv`.
- **Dashboard:** `GET /organizations/{org}/dashboard/operations` má novú sekciu `hr`.

## Bezpečnosť

- **Nové oprávnenia:**
  - `hr.cards.read|manage`, `hr.documents.read|manage`, `hr.settings.manage`;
  - `leave.request.own`, `leave.read.assigned|all`, `leave.approve.assigned|all`, `leave.balances.manage`.
- **Oprávnenia podľa rolí:**
  - HR a vlastník: všetko;
  - projektový manažér a stavbyvedúci: vlastné žiadosti, prehľad tímu a schvaľovanie tímu;
  - majster: vlastné žiadosti a prehľad tímu, bez schvaľovania;
  - skladník, zamestnanec a účtovník: iba vlastné žiadosti.
- **Personálnu kartu a doklady** vidí iba HR a samotný zamestnanec. Majster ani stavbyvedúci ich nevidia ani priamo v databáze (overené testom).
- **Dôvod žiadosti** (napr. diagnóza pri lekárovi) vidí iba žiadateľ a HR. Stĺpec nemá právo čítania ani pre prihlásených používateľov a číta sa iba cez kontrolovanú funkciu.
- **Tím** sú zamestnanci pridelení na stavbu alebo tí, čo na nej za posledných 90 dní pracovali. Vedúci inej stavby ich žiadosti nevidí.
- **Pravidlá schvaľovania:**
  - nikto nesmie schváliť vlastnú žiadosť, platí to aj pre HR a stavbyvedúceho;
  - stav žiadosti mení iba schvaľovacia funkcia, priamy zápis „schválené“ odmietne databáza;
  - spracovanú žiadosť nemožno meniť.
- **Prekrývanie:** dve súbežné žiadosti toho istého zamestnanca sa nemôžu prekryť. Kontrola zamyká záznam zamestnanca.
- **Audit a súbežné úpravy:** každá zmena sa zapíše do auditu a súbežné úpravy zachytáva optimistické zamykanie.
- **Izolácia:** cudzia firma nevidí nič (404).

## Testy

- API: **47 testov, všetky prechádzajú** (3 nové v `tests/test_hr.py`).
- **Výpočty:**
  - Veľká noc 2026 a 2027;
  - zoznam sviatkov SR pre roky 2026 a 2027;
  - 22. – 31. 3. 2027 = 6 pracovných dní (Veľký piatok a Veľkonočný pondelok sa nepočítajú);
  - poldeň = 0,5;
  - zostatok 25 + 2,5 − 6 = 21,5;
  - mesačný prehľad pre mzdy a CSV.
- **Pravidlá:**
  - odmietnutie prekrytia, žiadosti iba cez víkend, žiadosti cez prelom rokov a poldňa na viac dní;
  - úprava schválenej žiadosti odmietnutá;
  - súbežná úprava karty (409);
  - archivovaný doklad sa nehlási;
  - zmena hranice upozornení.
- **Roly:**
  - majster nesmie schvaľovať;
  - vedúci inej stavby nevidí žiadosti (404);
  - vlastnú žiadosť nikto neschváli;
  - HR schváli žiadosť stavbyvedúceho;
  - priamy zápis do databázy je zablokovaný.
- **Konflikty:** kolegyňa chýbajúca v rovnakom čase a 8 h zapísanej dochádzky v deň PN.
- **Web:** `tsc`, `eslint` a `next build` prechádzajú. Zoznam žiadostí bol vykreslený so vzorovými dátami a vizuálne skontrolovaný.

## Nájdené a opravené chyby

- Stavbyvedúci nevidel zostatok dovolenky žiadateľa, takže nevedel posúdiť žiadosť. Schvaľovateľ teraz zostatok vidí, nárok však naďalej mení iba HR.
- Mesačný prehľad vracal dni raz ako „6“ a inokedy ako „6.0“. Zjednotené na jedno desatinné miesto.

## Čo ešte nie je implementované

- Nahratie súboru (skenu) k personálnemu dokladu. Zatiaľ sa evidujú iba údaje a platnosť.
- Upozornenia e-mailom alebo push na končiace doklady a nové žiadosti. Zatiaľ sú iba v aplikácii.
- Pracovný kalendár pre jednotlivé úväzky (napr. 4-dňový týždeň). Dni sa počítajú Po–Pi.
- Automatický výpočet nároku podľa veku a dĺžky pomeru. Nárok zadáva HR.
- Prenos neprítomností do dochádzky ako hodín (napr. 8 h dovolenky). Prehľad pre mzdy je zatiaľ samostatný.
- Majster nevidí platnosť BOZP školení svojich ľudí. Ide o citlivé údaje, preto ich vidí iba HR; dá sa doplniť ako samostatné oprávnenie.
