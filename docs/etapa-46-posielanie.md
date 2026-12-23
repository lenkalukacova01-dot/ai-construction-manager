# Etapa 46: posielanie ďalších dokladov

| Čo | Kde je tlačidlo | Čo spraví príjemca |
|---|---|---|
| Zmenový list schválený vo firme | detail zmenového listu, **Poslať na podpis** | pozrie si PDF a schváli ho podpisom, alebo zamietne s dôvodom |
| Otvorený nedostatok | detail nedostatku, **Poslať nedostatok** | nahlási odstránenie alebo termín |
| Report stavby bez cien, nákladov a faktúr | prehľad stavby, **Poslať investorovi** | pozrie si PDF |
| Mesačný výkaz hodín bez sadzieb | karta zamestnanca, **Poslať výkaz** | pozrie si PDF |
| Schválené preloženie | Dochádzka → Preloženia, **Oznámiť** | dostane správu bez odkazu |

- Odpoveď príde odosielateľovi aj autorovi záznamu do upozornení. Stav záznamu v aplikácii mení iba firma.
- Podpis objednávateľa sa doplní do PDF zmenového listu. Schválený list je uzamknutý, preto podpis vždy patrí k tomu, čo objednávateľ videl.
- Podpis je obyčajný elektronický podpis (nakreslený na obrazovke), nie kvalifikovaný.
- Telefón a e-mail pracovníka sa predvyplní iba tomu, kto smie vidieť personálne karty.

## Technicky

Migrácia `20261219004500_outbound_documents.sql`: nové druhy dokladov v `outbound._target`, `outbound.answer` (verejná odpoveď),
`outbound.change_consent`, `outbound.employee_contact`. Podpísaná odpoveď sa pri údržbe nemaže, zmaže sa iba obsah PDF po skončení odkazu.
Migráciu treba na ostrú databázu použiť **pred** nasadením aplikácie.
