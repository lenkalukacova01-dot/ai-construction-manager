# Etapa 45: včasné upozornenia a ranný súhrn

| Čo sa stane | Kto sa to dozvie | Kedy |
|---|---|---|
| Dodávka neprišla alebo jej časť chýba | kto smie na stavbe objednávať | deň po termíne, potom raz za týždeň, najviac 30 dní |
| Nedostatok je po termíne | zodpovedný a kto nedostatky overuje | deň po termíne, potom raz za týždeň, najviac 30 dní |
| Nedostatok je odstránený | kto ho smie overiť | hneď |
| Nová verzia výkresu | kto má na stavbe prístup k dokumentom | hneď |
| Harmonogram mešká | kto plánuje (všetky činnosti), zodpovedný (svoje) | raz za týždeň jeden prehľad za stavbu |
| Rozpočet vyčerpaný na 80 a 100 % | kto smie vidieť ekonomiku stavby | raz pre každú hranicu a verziu rozpočtu |
| Schválenie čaká viac ako 2 dni | každý, kto ho smie schváliť, teda aj majiteľ | jeden súhrn, najviac raz za 3 dni |

- Upozornenie je vždy v aplikácii (zvonček). E-mail sa riadi nastavením každého človeka v **Nastavenia → Upozornenia**.
- **Ranný súhrn**: denné pripomienky prídu v jednom e-maile (od dvoch správ). Dá sa vypnúť. Udalosti počas dňa chodia hneď.
- Denná úloha beží o 6:00 UTC, teda o 7:00 v zime a o 8:00 v lete.

## Technicky

Migrácia `20261219004400_alerts_digest.sql`: `outbound.run_alerts`, `outbound.make_digest`, triggre na nedostatkoch a dokumentoch.
Migráciu treba na ostrú databázu použiť **pred** nasadením aplikácie. E-maily spojené do súhrnu majú vo fronte stav `skipped`.
