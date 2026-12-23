# Etapa 47: prepojenia medzi časťami aplikácie

Migrácia `20261219004600_links.sql` musí byť v databáze **pred** nasadením kódu.

| Prepojenie | Kde | Ako funguje |
|---|---|---|
| Návrh nákupu → objednávka | Sklad, Upozornenia a nákup | Označené položky jedného dodávateľa sa stanú návrhom objednávky. Názvy a ceny berie server, schvaľovanie sa nemení. |
| Objednávka, dodávka, faktúra | Detail objednávky a prijatej faktúry | Porovná sumy bez DPH vrátane návrhov faktúr. Upozorní, ak je vyfakturované viac ako objednané alebo prijaté. Schválenie neblokuje. |
| Zmenový list → harmonogram, faktúra | Detail schváleného zmenového listu | Činnosť dostane kód ZL-xx, riadky faktúry predponu `ZL-xx: `. Podľa toho sa bráni duplicite. Odberateľ a režim DPH sa preberú z poslednej vydanej faktúry stavby. |
| Neprítomnosti → harmonogram | Harmonogram stavby | Plánovač vidí, kedy zodpovedná osoba chýba. Druh neprítomnosti nevidí. |
| Neprítomnosti → mzdy | Balík pre účtovníčku | Pribudol počet pracovných dní v danom mesiaci, nielen za celú žiadosť. |
| Bankový výpis → úhrady | Faktúry, Úhrady z banky | SEPA XML (CAMT.053). Vopred sa označí iba zhoda podľa variabilného symbolu, zapíše sa až po potvrdení. |
| Harmonogram → kalendár | Harmonogram, Odber v kalendári | Osobný odkaz, ktorý si kalendár sám obnovuje. |

## Bankový výpis

- Súbor sa neukladá. Úhrada nesie odtlačok pohybu (`finance.payments.bank_ref`), preto sa ten istý pohyb nezapíše dvakrát.
- Vynechajú sa nezaúčtované a stornované pohyby. Hromadný pohyb sa rozdelí, iba ak banka uviedla sumy a súčet sedí.
- Úhrada nad zostatok faktúry sa nezapíše, treba ju vyriešiť ručne. Chyba jedného riadku nezruší ostatné.
- Potrebné oprávnenia: `invoice.pay` a `invoice.read.all`.
- Overené na výpisoch vytvorených podľa normy, zatiaľ nie na skutočnom súbore z banky.

## Odber kalendára

- V databáze je iba odtlačok odkazu. Nový odkaz zruší starý.
- Pri každom načítaní sa overí, či autor odkazu má k harmonogramu stále prístup.
