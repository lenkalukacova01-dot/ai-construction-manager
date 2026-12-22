# Etapa 34 – vlastnoručný podpis denníka, pečiatka a podpis na faktúrach

Dátum: 22. 12. 2026

## Čo bolo vytvorené

- **Podpis denníka:** stavbyvedúci sa podpíše prstom, perom alebo myšou priamo v zázname. Bez nakresleného podpisu sa záznam neuzamkne. Podpis je nemenný, vidno ho pri zázname, v PDF aj v PDF cez zdieľací odkaz. Záznamy podpísané predtým zostávajú platné, iba nemajú obrázok podpisu.
- **Pečiatka firmy:** nahráva ju správca v Nastaveniach firmy (fotka alebo sken na bielom papieri). Server odstráni pozadie a oreže okraje. Vidí ju iba správca a ten, kto smie vystavovať faktúry.
- **Vydaná faktúra:** po vystavení sa dá pridať pečiatka, podpis alebo oboje. Dajú sa odstrániť a pridať znova, kým faktúra nie je stornovaná.
- **PDF vydanej faktúry** je nové (predtým neexistovalo). Návrh je označený „NÁVRH“, stornovaná faktúra „STORNOVANÁ“.
- **Adresa odberateľa** pribudla do faktúry, lebo patrí medzi jej povinné údaje. Po vystavení sa nedá zmeniť.

## Pravidlá

- Pečiatka a údaje dodávateľa sa pri podpise skopírujú k faktúre. Neskoršia zmena v nastaveniach ich nezmení. Logo sa berie aktuálne.
- Podpisovať faktúry smie ten, kto ich smie vystavovať (`invoice.approve`), denník ten, kto má `diary.sign`.
- Podpis sa neuchováva na opakované použitie, kreslí sa vždy nanovo.
- Audit zachytí, kto a kedy pridal alebo odstránil podpis či pečiatku. Obrázky sa do auditu neukladajú.
- Nakreslený podpis **nie je kvalifikovaný elektronický podpis** podľa nariadenia eIDAS.

## Databáza a API

Migrácia `20261219003600_signatures_stamp.sql` sa musí použiť **pred** nasadením aplikácie. Nové tabuľky: `diary.signatures`, `core.organization_stamps`, `finance.invoice_marks`; stĺpec `finance.invoices.partner_address`. Číslo 003500 je zámerne vynechané.

| Metóda a cesta | Účel |
|---|---|
| `POST /diary/{id}/sign` | podpis; pole `signature` (PNG v base64) je povinné |
| `GET/PUT/DELETE /organizations/{id}/stamp` | pečiatka firmy |
| `POST/DELETE /invoices/{id}/marks` | pečiatka a podpis na faktúre |
| `GET /invoices/{id}/pdf` | PDF vydanej faktúry |

## Čo nie je implementované

- Podpis druhej osoby v denníku (technický dozor, objednávateľ).
- Kvalifikovaný elektronický podpis, odoslanie faktúry e-mailom a QR platba.
