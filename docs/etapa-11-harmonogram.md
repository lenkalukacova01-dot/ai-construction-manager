# Etapa 11 – harmonogram stavby (MVP 2)

Dátum: 20. 12. 2026 · vetva `feat/harmonogram` (z `feat/dashboard-mvp2`). Všetko je iba lokálne, nič nebolo nahraté na GitHub.

## Čo bolo vytvorené

- **Etapy** (napr. Zemné práce, Hrubá stavba) a **činnosti** s kódom, termínom, trvaním, zodpovednou osobou, partiou, plánovanými hodinami, väzbou na položku rozpočtu, plnením v % a stavom.
  - Stavy: nová, pripravená, čaká na materiál, prebieha, pozastavená, na kontrole, dokončená, schválená.
- **Míľniky:** jednodňová činnosť, napríklad odovzdanie hrubej stavby.
- **Nadväznosti** „najprv dokončiť A, potom začať B“ s odstupom v dňoch (napr. +7 dní na vyzretie betónu, záporný odstup znamená prekrytie).
- **Výpočet kritickej cesty:** pre každú činnosť najskorší a najneskorší začiatok a koniec a rezerva v dňoch. Činnosti s nulovou rezervou sú na kritickej ceste.
- **Kontrola nadväzností:** ak činnosť začína skôr, než to dovoľuje predchodca, je označená a zobrazí sa jej najskorší možný začiatok.
  - Tlačidlo „Posunúť termíny podľa nadväzností“ posunie takéto činnosti a zachová ich trvanie. Dokončené a schválené činnosti sa neposúvajú.
- **Základný plán (baseline):** uloží aktuálne termíny. Pri neskoršej zmene ukazuje oneskorenie v dňoch.
- **Plnenie stavby:** priemer plnenia činností vážený ich trvaním.
- **Väzba úloh na činnosť:** úloha môže patriť k činnosti harmonogramu a pri činnosti sa zobrazuje počet otvorených úloh.
- **Webová záložka „Harmonogram“** v projekte:
  - prehľad (začiatok, koniec, plnenie, kritická cesta, nedodržané nadväznosti, činnosti po termíne);
  - Ganttov diagram so zoskupením podľa etáp, kritickou cestou (červená farba a značka „K“), plnením, základným plánom, míľnikmi, čiarou dneška a tooltipom;
  - tabuľka činností ako textová alternatíva diagramu, s riadkovou úpravou;
  - formuláre pre činnosti, nadväznosti a etapy.

## Databáza

Migrácia `supabase/migrations/20261219001200_schedule.sql`, schéma `schedule`:

- **Tabuľky:**
  - `phases` (etapy);
  - `activities` (trvanie počítané v databáze);
  - `dependencies` (unikátna dvojica, zákaz väzby na seba, obe činnosti z tej istej stavby);
  - nový stĺpec `tasks.tasks.activity_id`.
- **Funkcie:** `schedule.set_baseline(project)`, spúšťače `guard_activity` a `guard_dependency` a `tasks.guard_task_activity`.
- **Kontroly:** koniec nie je pred začiatkom, míľnik trvá jeden deň, plnenie 0–100 %, skutočný koniec nie je pred skutočným začiatkom.

## API

- Čítanie: `GET /projects/{id}/schedule` vráti celý harmonogram s výpočtom kritickej cesty.
- Etapy: `POST /projects/{id}/schedule/phases`, `PATCH` a `DELETE /schedule-phases/{id}`. Etapu s činnosťami nemožno zmazať (409).
- Činnosti: `POST /projects/{id}/schedule/activities`, `PATCH` a `DELETE /schedule-activities/{id}`.
- Nadväznosti: `POST /projects/{id}/schedule/dependencies`, `DELETE /schedule-dependencies/{id}`.
- Termíny: `POST /projects/{id}/schedule/baseline` a `POST /projects/{id}/schedule/reschedule`.
- Úlohy (`/projects/{id}/tasks`, `/tasks/{id}`) prijímajú `activity_id`.

## Bezpečnosť

- **Oprávnenia:**
  - `schedule.read.assigned|all` a `schedule.manage.assigned|all`;
  - projektový manažér a stavbyvedúci: čítanie aj správa pridelených stavieb;
  - majster, zamestnanec a subdodávateľ: čítanie pridelených stavieb;
  - účtovník: čítanie všetkých stavieb.
- **RLS:** každá tabuľka je chránená RLS. Nepridelený používateľ a cudzia firma nevidia nič a ich úprava nezmení ani jeden riadok (overené priamo v databáze).
- **Zodpovedná osoba** (napr. majster) smie meniť iba plnenie, stav a skutočné termíny svojej činnosti a nesmie ju schváliť. Stráži to databázový spúšťač, nielen skryté tlačidlo.
- **Pravidlá stavov:**
  - schváliť možno iba dokončenú činnosť;
  - pri dokončení sa doplní plnenie 100 % a skutočné termíny;
  - plnenie 100 % presunie činnosť na kontrolu, nie rovno na „dokončená“.
- **Cykly v nadväznostiach** odmietne databáza. Kontrola zamyká stavbu, takže dve súčasné väzby nemôžu spolu vytvoriť cyklus.
- **Úlohy:** väzbu úlohy na činnosť smie nastaviť iba správca úloh, a iba na činnosť z tej istej stavby.
- **Audit:** každá zmena sa zapíše do auditného záznamu a súbežné úpravy zachytáva optimistické zamykanie (verzia riadku).

## Testy

- API: **44 testov, všetky prechádzajú** (2 nové v `tests/test_schedule.py`).
- **Výpočet:** presné dátumy kritickej cesty na vzorovej sieti (najskorší a najneskorší začiatok, rezervy, koniec stavby, detekcia cyklu).
- **Celý tok cez API:**
  - etapy, činnosti a nadväznosti;
  - odmietnutie cyklu, duplicity, väzby na seba a činnosti z inej stavby;
  - kritická cesta Výkopy → Základy → míľnik a rezerva Prípojok 2 dni;
  - posun termínov;
  - základný plán a oneskorenie;
  - vážené plnenie 60,53 %;
  - práva majstra, schvaľovanie, väzba úloh;
  - izolácia medzi stavbami a firmami.
- **Web:** `tsc`, `eslint` a `next build` prechádzajú. Ganttov diagram bol vykreslený so vzorovými dátami a vizuálne skontrolovaný, vrátane tooltipu.

## Nájdené a opravené chyby

- Pri dokončení činnosti naplánovanej do budúcnosti databáza odmietla zápis, lebo skutočný začiatok vyšiel po skutočnom konci. Teraz sa berie skorší z dátumov (dnes alebo plánovaný začiatok).
- Príznak „môže upravovať“ vracal pri činnosti bez zodpovednej osoby prázdnu hodnotu namiesto „nie“. Opravené.

## Čo ešte nie je implementované

- Pracovný kalendár: počíta sa v kalendárnych dňoch, bez víkendov a sviatkov.
- Iné typy nadväzností než „koniec → začiatok“ (začiatok → začiatok a podobne).
- Presúvanie pruhov myšou priamo v diagrame. Termíny sa menia vo formulári.
- Skutočne odpracované hodiny z dochádzky zatiaľ nie sú priradené k činnostiam.
- Export harmonogramu do PDF alebo MS Project.
