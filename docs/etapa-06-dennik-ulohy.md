# Etapa 6 – stavebný denník a úlohy (MVP 2, modul 2)

Dátum: 19. 12. 2026

## Čo bolo vytvorené

### Stavebný denník

- Každá stavba má jeden denný záznam na deň. Zapísať sa dá iba dnešný alebo minulý deň.
- Záznam obsahuje:
  - počasie, teplotu min/max, počet pracovníkov;
  - vykonané práce, materiál a dodávky, mechanizmy;
  - kontroly a zápisy dozoru, udalosti, prekážky a úrazy.
- Podpis stavbyvedúceho záznam uzamkne. Podpísaný záznam už nikto nezmení ani nezmaže, ani vlastník firmy.
- Opravy a doplnky k podpísanému záznamu sa zapisujú ako samostatné **nemenné doplnky** s autorom a časom.
- Podpis sa viaže na verziu záznamu. Ak záznam medzitým niekto upravil, podpis sa odmietne a podpisujúci musí
  skontrolovať aktuálny obsah.
- Pri zázname je viditeľné, kto ho zapísal a kto a kedy ho podpísal. Každá zmena je v audit logu.

### Úlohy na stavbe

- Úloha má:
  - názov, popis, riešiteľa, termín a prioritu (nízka, bežná, vysoká, urgentná);
  - stav: nová, rieši sa, hotová, zrušená.
- Úlohy zadáva vedenie stavby. Riešiteľ musí byť aktívny člen firmy. Na výber sa ponúkajú ľudia pridelení na
  stavbu.
- Riešiteľ vidí iba svoje úlohy a smie meniť iba ich stav. Nesmie meniť názov, termín ani riešiteľa a nesmie
  úlohu zrušiť.
- Úloha po termíne je zvýraznená textom „Po termíne“, nie iba farbou.
- Dátum dokončenia nastavuje databáza. Pri opätovnom otvorení úlohy sa vymaže.

### Web

- Na stavbe pribudli dve záložky:
  - **Denník:** zoznam záznamov, nový záznam, detail s úpravou návrhu, podpis, zmazanie návrhu a doplnky;
  - **Úlohy:** otvorené úlohy, voliteľne aj hotové a zrušené, rýchle zmeny stavu a zadanie novej úlohy.
- Na dashboarde pribudla časť **Moje úlohy** s otvorenými úlohami prihláseného používateľa naprieč stavbami.

## Oprávnenia a roly

Nové oprávnenia:

- `diary.read|write|sign` v rozsahoch `.assigned` a `.all`;
- `tasks.read|manage` v rozsahoch `.assigned` a `.all`;
- `tasks.own`.

| Rola | Denník | Úlohy |
|---|---|---|
| Vlastník | všetko | všetko |
| Projektový manažér, stavbyvedúci | číta, zapisuje, podpisuje (pridelené stavby) | zadáva a spravuje (pridelené stavby) |
| Majster | číta a zapisuje, nepodpisuje | zadáva a spravuje (pridelené stavby) |
| Zamestnanec, skladník, subdodávateľ | nevidí | iba vlastné úlohy a ich stav |

Mená kolegov (podpis, autor, riešiteľ) sa zobrazujú cez funkciu `core.colleague_name`. Funkcia vráti iba meno,
nie e-mail, a iba ak sú volajúci aj dotyčný aktívni členovia tej istej firmy. Stavbyvedúci tak nepotrebuje právo
na zoznam používateľov.

## Databáza

- **Schéma `diary`:**
  - `entries`: unikátne (stavba, dátum); stav návrh alebo podpísané; kontrola teplôt;
  - `addenda`: iba vkladanie cez funkciu; trigger blokuje UPDATE aj DELETE.
- **Schéma `tasks`:** tabuľka `tasks`.
- **Funkcie:**
  - `diary.sign_entry(id, verzia)` a `diary.add_addendum(záznam, text)`;
  - `tasks.assignable_users(stavba)`;
  - `core.colleague_name(firma, používateľ)`.
- **Triggery:**
  - `guard_entry`: podpísané je nemenné, nič dopredu, stav sa mení iba podpisom;
  - `guard_addendum`;
  - `guard_task`: riešiteľ mení iba stav, riešiteľ musí byť člen firmy, dátum dokončenia nastavuje databáza;
  - štandardné triggery `stamp_creator`, `touch_row` a `audit_row`.
- Stĺpcové práva: stav a podpis denníka nie sú v grante na zápis.
- Migrácia: `supabase/migrations/20261219000800_site_diary_tasks.sql`.

## API

| Metóda a cesta | Účel |
|---|---|
| `GET/POST /projects/{id}/diary` | zoznam a nový denný záznam |
| `GET/PATCH/DELETE /diary/{id}` | detail s doplnkami, úprava a zmazanie návrhu |
| `POST /diary/{id}/sign` | podpis (s verziou) |
| `POST /diary/{id}/addenda` | doplnok k podpísanému záznamu |
| `GET/POST /projects/{id}/tasks`, `GET …/tasks/assignable` | úlohy stavby, zadanie úlohy, možní riešitelia |
| `PATCH/DELETE /tasks/{id}` | úprava a zmena stavu, zmazanie |
| `GET /organizations/{id}/my-tasks` | moje otvorené úlohy |

## Testy

Testy bežia proti skutočnému PostgreSQL (`apps/api/tests/test_diary_tasks.py`). **V tejto vetve prechádza
24 z 24 testov.** Je to 22 testov z MVP 1 a 2 nové. Ruff je čistý. Web prešiel kontrolou typov, ESLint aj
produkčným buildom.

1. **Denník:**
   - jeden záznam na deň, nič dopredu, kontrola teplôt;
   - bez pridelenia a bez práva na denník sa záznam nedá zapísať ani čítať;
   - optimistický zámok pri úprave;
   - majster nepodpisuje; podpis staršej verzie je odmietnutý; druhý podpis je odmietnutý;
   - podpísaný záznam nemôže zmeniť ani zmazať ani vlastník;
   - doplnok sa dá pridať iba k podpísanému záznamu;
   - doplnok nejde zmeniť ani zmazať ani priamo v databáze;
   - podvrhnutie podpisu priamym SQL zlyhá na právach;
   - audit zachytil vznik, úpravu aj podpis;
   - iná firma nič nevidí.
2. **Úlohy:**
   - zoznam možných riešiteľov vidí iba vedenie;
   - zamestnanec nezadáva úlohy, nedá sa zadať úloha na cudziu stavbu ani pre človeka mimo firmy;
   - riešiteľ vidí iba svoje úlohy, mení iba stav a nemôže úlohu zrušiť ani zmazať;
   - dátum dokončenia sa nastaví pri dokončení a vymaže pri opätovnom otvorení;
   - po preradení úlohy ju pôvodný riešiteľ už nevidí;
   - zmenu názvu riešiteľom priamym SQL zablokuje trigger.

Zoznam úloh a formulár denného záznamu som overila v prehliadači na ukážkových dátach.

## Chyby nájdené a opravené počas etapy

- Príznak „po termíne“ vracal pri úlohe bez termínu prázdnu hodnotu namiesto „nie“. Opravené.
- Stavbyvedúci bez práva na zoznam používateľov by nevidel mená podpisujúcich a riešiteľov. Pribudla bezpečná
  funkcia, ktorá vráti iba meno kolegu z tej istej firmy.

## Čo nie je implementované

- Fotografie a prílohy k dennému záznamu. Modul dokumentov existuje, prepojenie so záznamom zatiaľ chýba.
- Automatické predvyplnenie počtu pracovníkov z dochádzky. Modul dochádzky je v samostatnej, zatiaľ
  nezlúčenej vetve.
- Export denníka do PDF na tlač a podpis investora alebo technického dozoru.
- Komentáre k úlohám, opakované úlohy a upozornenia e-mailom.
- Overenie so skutočným Supabase a nasadením.
