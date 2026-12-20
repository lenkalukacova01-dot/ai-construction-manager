# Etapa 10 – prevádzkový prehľad na dashboarde (MVP 2)

Dátum: 20. 12. 2026 · vetva `feat/dashboard-mvp2`. Vychádza zo spoločnej vetvy `integ/mvp2`, ktorá zlučuje Vercel, dochádzku, denník, faktúry a sklad. Všetko je iba lokálne.

## Čo bolo vytvorené

- API `GET /organizations/{org}/dashboard/operations` vracia 4 sekcie. Každá sa vráti iba s oprávnením k modulu, inak `null`. Všetky dotazy bežia s právami prihláseného používateľa, takže čísla vždy obmedzí RLS.
  - **Faktúry:** po menách otvorené pohľadávky a záväzky, z toho po splatnosti, a prijaté a zaplatené úhrady v aktuálnom mesiaci.
    - Ďalej počet návrhov s riadkami, ktoré smie používateľ schváliť, a 5 faktúr najdlhšie po splatnosti.
    - Príznak `company_wide` rozlíši firemný pohľad od pohľadu „vaše stavby“.
  - **Sklad:** hodnota zásob podľa meny skladu a materiál pod minimálnou zásobou.
  - **Dochádzka:** počet odoslaných záznamov a hodín, ktoré smie používateľ schváliť.
  - **Denník:** nepodpísané záznamy z minulých dní na stavbách, kde smie podpisovať, a dátum najstaršieho.
- Dashboard má nové karty „Faktúry a peniaze“, „Sklad“ a „Čaká na vás“ s preklikmi do modulov. Upozornenia majú ikonu aj text, nie iba farbu.

## Testy

- API na spoločnej vetve: **42 testov, všetky prechádzajú** (1 nový, `tests/test_dashboard_ops.py`).
- Nový test overuje presné sumy na scenári s viacerými faktúrami, úhradami, skladom, dochádzkou a denníkom:
  - pohľadávky 1 000,00 €, z toho po splatnosti 1 000,00 €;
  - záväzky 100,00 €;
  - tento mesiac prijaté 230,00 € a zaplatené 23,00 €;
  - hodnota skladu 20,00 €;
  - 2 záznamy dochádzky (10,5 h) na schválenie, 2 nepodpísané denníky.
- Oprávnenia:
  - stavbyvedúci vidí iba svoju stavbu a nemá firemný pohľad;
  - zamestnanec nedostane žiadnu sekciu;
  - cudzia firma dostane 403.
- Web: `tsc`, `eslint` a `next build` prechádzajú. Karty boli vykreslené so vzorovými dátami a vizuálne skontrolované.

## Čo ešte nie je implementované

- Preklik „Podpísať denník“ vedie na zoznam stavieb, nie priamo na konkrétny záznam.
- Upozornenia e-mailom alebo push (splatnosti, nízka zásoba).
- Prepočet mien: sumy sa zobrazujú po menách.
