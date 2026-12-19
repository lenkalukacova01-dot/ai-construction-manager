# Etapa 5 – zamestnanci a dochádzka (MVP 2, modul 1)

Dátum: 19. 12. 2026

## Čo bolo vytvorené

- **Zamestnanci:**
  - evidencia pracovníkov: meno, osobné číslo, pozícia, pracovný vzťah (zamestnanec, živnostník, agentúrny);
  - voliteľné prepojenie s používateľským účtom, aby si pracovník mohol zapisovať vlastné hodiny;
  - deaktivácia namiesto mazania;
  - interná hodinová sadzba, ktorú vidí iba HR, účtovník a vlastník.
- **Dochádzka**, teda hodiny na stavbách. Tok je zápis (návrh), odoslanie, schválenie alebo zamietnutie a
  mesačná uzávierka.
  - Druhy práce: bežná, nadčas, nočná, víkend, sviatok, cesta.
  - Voliteľne sa dá priradiť položka rozpočtu.
  - Hromadné odoslanie, schválenie aj zamietnutie označených záznamov. Zamietnutie vyžaduje dôvod.
  - Schválené hodiny sa **automaticky premietnu do skutočných nákladov stavby**: typ „Práca“, zdroj „dochádzka“,
    suma = hodiny × sadzba platná v okamihu schválenia, zaokrúhlená na centy. Ekonomika projektu, prognóza aj
    firemný dashboard ich počítajú bez ďalšej práce.
  - Vrátenie schválených hodín na opravu stornuje ich náklad. Po opätovnom schválení vznikne nový náklad.
  - Mesačný prehľad pre mzdy: hodiny po druhoch práce, neschválené zvlášť a náklad iba s oprávnením na sadzby.
    Dá sa exportovať do CSV pre Excel (UTF-8 s BOM, desatinná čiarka, ochrana pred vložením vzorca).
  - Uzávierka mesiaca: povolená iba pre ukončený mesiac, v ktorom nezostal žiadny návrh ani záznam čakajúci na
    schválenie. Uzavretý mesiac je nemenný.
- **Web:**
  - nová položka menu „Dochádzka“ s časťami Na schválenie, Moje hodiny (so zápisom), Mesačný prehľad, Export
    CSV a Uzávierka;
  - nová položka menu „Zamestnanci“ so zoznamom, pridaním, sadzbou a deaktiváciou;
  - nová záložka „Dochádzka“ na stavbe s filtrom mesiaca a stavu, zápisom za tím a hromadnými akciami;
  - náklady z dochádzky sa v záložke Náklady nedajú ručne stornovať a sú označené „z dochádzky“.

## Pravidlá, ktoré vynucuje databáza

Tieto pravidlá platia aj pri priamom prístupe cez Supabase, nielen cez API:

| Pravidlo | Ako |
|---|---|
| Najviac 24 h za deň na pracovníka naprieč všetkými stavbami | trigger + zámok na pracovníka a deň proti súbežným zápisom |
| Hodiny nie do budúcnosti, iba aktívnemu pracovníkovi | trigger |
| Schválené hodiny nemožno upraviť ani zmazať | trigger |
| Stav (schválené, odoslané…) sa nedá zapísať priamo, iba cez schvaľovací tok | trigger + stĺpcové práva |
| Úprava zamietnutého alebo odoslaného záznamu ho vráti do návrhu | trigger |
| Nikto nemôže schváliť ani zamietnuť vlastné hodiny | funkcia `decide_entries` |
| Schválenie bez hodinovej sadzby nie je možné; dávka sa schváli celá alebo vôbec | funkcia + transakcia |
| Sadzba v mene firmy sa nepoužije na stavbu v inej mene (bez kurzu) | funkcia `decide_entries` |
| Náklad z dochádzky vzniká a mení sa iba schválením alebo vrátením | trigger na `cost_entries` |
| Uzavretý mesiac je nemenný (zápis, úprava, zmazanie, vrátenie) | trigger |
| Hodinovú sadzbu nevidí, kto nemá `employees.rates.read`, ani priamym SQL | stĺpcové práva (`hourly_cost`, `cost_rate`, `cost_amount` nie sú v SELECT grante) |
| Prepojiť možno iba používateľa, ktorý je členom firmy | trigger |

## Oprávnenia a roly

Nové oprávnenia:

- `employees.read`, `employees.manage`, `employees.rates.read`;
- `attendance.read.own|assigned|all`, `attendance.write.own|assigned|all`, `attendance.approve.assigned|all`;
- `attendance.close`.

| Rola | Čo môže |
|---|---|
| Vlastník | všetko |
| Projektový manažér, stavbyvedúci | vidí zamestnancov; zapisuje a schvaľuje hodiny na pridelených stavbách |
| Majster | zapisuje hodiny tímu na pridelených stavbách, neschvaľuje |
| Zamestnanec, skladník | vidí a zapisuje iba vlastné hodiny, iba na pridelené stavby |
| Účtovník | vidí všetku dochádzku, mesačný prehľad a sadzby, nemení ich |
| HR | spravuje zamestnancov a sadzby, schvaľuje na všetkých stavbách, uzatvára mesiac |

## Databáza

- **Nová schéma `workforce`:**
  - `employees`, `time_entries`, `closed_periods`;
  - enumy `employment_type`, `work_type`, `entry_status`.
- **`controlling.cost_entries`:** nový stĺpec `time_entry_id` (unikátny), ktorý prepája náklad so záznamom
  dochádzky.
- **Funkcie:**
  - tok schvaľovania: `submit_entries`, `decide_entries`, `reopen_entry`, `close_period`;
  - prehľady a sadzby: `monthly_summary`, `employee_rates`, `set_hourly_cost`;
  - pomocné: `my_employee_id`, `is_own_employee`, `is_closed`.
- Migrácia: `supabase/migrations/20261219000700_workforce_attendance.sql`.

## API

| Metóda a cesta | Účel |
|---|---|
| `GET/POST /organizations/{id}/employees` | zoznam (so sadzbou iba s oprávnením), pridanie |
| `GET /organizations/{id}/employees/me` | môj záznam zamestnanca |
| `PATCH /employees/{id}` | úprava, deaktivácia (optimistický zámok) |
| `PUT /employees/{id}/hourly-cost` | nastavenie sadzby |
| `GET /organizations/{id}/time-entries` | záznamy (filtre: stavba, pracovník, stav, obdobie, iba moje) |
| `POST /projects/{id}/time-entries` | zápis hodín |
| `PATCH/DELETE /time-entries/{id}` | úprava, zmazanie neschváleného |
| `POST /time-entries/submit` | odoslanie na schválenie |
| `POST /time-entries/decide` | schválenie alebo zamietnutie |
| `POST /time-entries/{id}/reopen` | vrátenie schválených na opravu |
| `GET /organizations/{id}/attendance/summary` a `summary.csv` | mesačný prehľad a export |
| `GET /organizations/{id}/attendance/closed-periods`, `POST …/attendance/close` | uzavreté mesiace a uzávierka |

## Testy

Testy bežia proti skutočnému PostgreSQL (`apps/api/tests/test_workforce.py`). Pribudli 4 nové testy so
spolu takmer 80 kontrolami. **Celkovo prechádza 26 z 26 testov** a ruff je čistý. Web prešiel
kontrolou typov, ESLint aj produkčným buildom.

1. Celý tok:
   - zápis majstrom; majster nemôže schvaľovať;
   - dávka s pracovníkom bez sadzby sa neschváli celá;
   - presné sumy: 8 × 12,35 = 98,80 a 2,5 × 12,35 = 30,875, zaokrúhlené na 30,88;
   - náklad sa objaví v ukazovateľoch a nedá sa ručne zmeniť;
   - schválené sú uzamknuté, zamietnuté sa po úprave vrátia do návrhu;
   - vrátenie na opravu stornuje náklad; nová sadzba platí až pri novom schválení;
   - mesačný prehľad a obsah riadku v CSV;
   - uzávierka: odmietnutá pri neschválených hodinách, pre aktuálny mesiac a pre majstra;
   - po uzávierke sa nedá zapisovať ani vracať.
2. Limity:
   - 24 h za deň naprieč stavbami, pri zápise aj pri úprave;
   - 0 h, 24,5 h a tri desatinné miesta sú odmietnuté;
   - budúci dátum je odmietnutý;
   - 4 súbežné zápisy po 10 h vedú presne k 2 úspešným;
   - neaktívnemu pracovníkovi sa nedá zapísať.
3. Vlastné hodiny:
   - zamestnanec zapisuje iba sebe a iba na pridelenú stavbu;
   - nevidí cudzie hodiny, zoznam zamestnancov, mesačný prehľad ani sadzby;
   - stavbyvedúci si nemôže schváliť vlastné hodiny;
   - sadzba v EUR sa nepoužije na stavbu v CZK;
   - nemožno prepojiť cudzieho používateľa.
4. Sadzby a izolácia:
   - majster nevidí `hourly_cost` ani `cost_amount`, ani priamym SQL ako rola `authenticated`;
   - účtovník sadzbu vidí, ale nemení;
   - HR schvaľuje na všetkých stavbách a uzatvára mesiac; druhá uzávierka toho istého mesiaca je odmietnutá;
   - iná firma nevidí nič a nemôže zapisovať, schvaľovať ani meniť sadzby.

Webové rozhranie tabuľky a formulára som overila v prehliadači na ukážkových dátach: označovanie, sprístupnenie
tlačidiel podľa práv a zamietnutie s dôvodom.

## Chyby nájdené a opravené počas etapy

- Stĺpce `cost_rate` a `cost_amount` v dochádzke mohol pôvodne čítať každý, kto videl dochádzku. Z nich sa dala
  dopočítať sadzba. Teraz sú vylúčené zo stĺpcového grantu.
- Limit 24 h sa dal obísť dvoma súbežnými zápismi. Pribudol transakčný zámok na pracovníka a deň.
- Hodiny deaktivovaného pracovníka sa nedali schváliť. Kontrola aktivity teraz platí iba pre nový zápis a úpravu.
- Sadzba sa uplatňovala aj na stavby v inej mene, než je mena firmy, čo by viedlo k chybnému nákladu. Teraz sa
  takéto schválenie odmietne so zrozumiteľnou správou.
- Náklady z dochádzky ponúkali na webe tlačidlo „Stornovať“, ktoré by skončilo chybou. Tlačidlo je skryté.

## Čo nie je implementované

- Prepočet sadzieb kurzom pre stavby v inej mene.
- Príplatky ku mzde (nadčas, noc, víkend). Sadzba je zatiaľ jedna interná nákladová sadzba na hodinu pre
  všetky druhy práce. Druhy práce sa evidujú a sumarizujú pre mzdovú účtovníčku.
- Plán zmien, dovolenky a PN, príchody a odchody (čas od–do), GPS a dochádzkové terminály.
- Úprava existujúceho záznamu na webe. API ju podporuje; na webe sa záznam zatiaľ zmaže a zapíše znova.
- Overenie so skutočným Supabase a nasadením (rovnako ako pri predchádzajúcich etapách).
