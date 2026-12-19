# Etapa 4 – firemný dashboard (krok 6 MVP 1)

Dátum: 19. 12. 2026

## Čo bolo vytvorené

- Databázová funkcia `controlling.company_overview(org, stavy[], mesiac_do)` vracia súhrnnú ekonomiku projektov firmy:
  - riadok za každý projekt: zmluvná cena, plánované a skutočné náklady, prognóza nákladov (EAC), náklady mimo
    rozpočtu, čerpanie, prognóza marže;
  - súčty **po menách** (EUR a CZK sa nikdy nesčítavajú bez kurzu), počet projektov nad rozpočtom a so zápornou
    prognózou marže;
  - skutočné náklady po mesiacoch za 12 mesiacov vrátane mesiacov bez nákladov.
- API `GET /organizations/{id}/dashboard/economics?status=…&month_to=…`.
- Dashboard na webe má sekciu „Ekonomika projektov“:
  - prepínač rozsahu (Rozpracované, V realizácii, Všetky);
  - KPI, upozornenie na rizikové projekty (ikona a text, nie iba farba);
  - stĺpcový graf mesačných nákladov s tooltipom a tabuľkovým zobrazením;
  - tabuľka projektov s preklikom na ekonomiku projektu.
- Zmluvná hodnota v hornej dlaždici sa už sčítava presne v centoch a iba v EUR. Predtým sa sčítavala ako
  float naprieč menami.

## Pravidlá prístupu

- Zahrnuté sú iba projekty, ktorých ekonomiku smie používateľ vidieť: `controlling.read.all`, alebo
  `.assigned` s pridelením na stavbu.
- Súčet marže za firmu sa vráti iba s oprávnením `controlling.margin.read`. Inak sa namiesto marže zobrazí
  prognóza nákladov.
- Kto nemá prístup k ekonomike, sekciu nevidí. API mu vráti prázdne zoznamy, nečlen firmy dostane 403.

## Testy

API: 22 testov, všetky prechádzajú (2 nové).

- Každý riadok dashboardu sa **presne zhoduje** s detailom ukazovateľov projektu. Overených je 8 polí na
  4 projektoch: s rozpočtom, bez rozpočtu, bez zmluvnej ceny a v CZK.
- Súčty po menách a marža firmy sú overené ručným výpočtom: 85 750,00 + (−234,56) = 85 515,44, čo je 84,67 %.
- Mesačné náklady: 12 mesiacov, storno a náklady mimo okna sa nepočítajú, súčet mesiacov sedí so skutočnými
  nákladmi.
- Overený je filter podľa stavu (jeden aj viac stavov) a neplatný stav vráti 422.
- Oprávnenia: stavbyvedúci vidí iba pridelený projekt a bez marže firmy, účtovník všetky projekty bez marže
  firmy, zamestnanec nič, cudzia firma dostane 403.

Web: `tsc`, `eslint` a `next build` prechádzajú. Graf bol vykreslený v prehliadači a vizuálne skontrolovaný.
Počas kontroly sa odstránil popisok maxima, ktorý zasahoval do hlavičky karty.

## Čo ešte nie je implementované alebo overené

- Dashboard so skutočným prihlásením (chýba Supabase projekt).
- Cash flow, faktúry, dochádzka a sklad na dashboarde pribudnú s modulmi MVP 2.
- Výber obdobia grafu na webe (API ho podporuje cez `month_to`).
