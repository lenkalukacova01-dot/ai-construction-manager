# Etapa 37 – simulácia „Čo ak?“

Záložka stavby **Čo ak?**: tri posuvníky (termín, ľudia, cena materiálu) a hneď vedľa vplyv na dokončenie, zisk a hotovosť.
Simulácia iba číta. Harmonogram, rozpočet, náklady ani faktúry nemení. Scenár sa neukladá, dá sa však poslať odkazom
(nastavenie je v adrese stránky). Migrácia nie je potrebná.

## Čo sa dá meniť
- **Termín:** posun všetkých nezačatých prác alebo jednej činnosti (−60 až +120 dní). Pri prebiehajúcej činnosti je kladný
  posun prerušenie prác.
- **Ľudia:** z koľkých na koľkých. „Teraz“ sa predvyplní z dochádzky (priemer ľudí za deň, posledné 4 týždne).
- **Cena materiálu:** −30 až +50 %, iba materiál, ktorý ešte nie je kúpený ani objednaný.
- **Spresnenie:** réžia stavby za deň, pokuta za deň omeškania, výkon pridaných ľudí, splatnosť odberateľa a dodávateľov.
  Réžia a pokuta sú predvolene 0, splatnosť je priemer z faktúr stavby (bez faktúr 30 dní).

## Ako sa to počíta (`app/what_if_calc.py`)
- **Východisko** je Predikcia (etapa 19), navyše so schválenými zmenovými listami, rovnako ako Ekonomika stavby.
- **Dokončenie:** zostávajúce trvanie × (ľudia teraz ÷ účinní ľudia po zmene), zaokrúhlené na celé dni nahor. Oneskorenie predchodcu
  najprv pohltí voľno medzi činnosťami. Pri zrýchlení sa nasledujúca činnosť pritiahne o rovnaký počet dní, nikdy pred dnešok.
- **Zisk:** zmluvná cena so zmenami − náklady − pokuta. Zmena nákladov = materiál + mzdy + réžia × zmena dní.
  Mzdy sa pri 100 % výkone nemenia (rovnaká práca, viac ľudí kratšie).
- **Hotovosť:** úhrady a náklady bez faktúry k dnešku, neuhradené faktúry v deň splatnosti, zvyšné náklady rozložené podľa činností
  s rovnakým kódom rozpočtu (mzdy hneď, ostatné po splatnosti) a zvyšok ceny diela fakturovaný mesačne podľa postupu prác.
  Najnižšia hotovosť sa hľadá po dňoch, graf ukazuje konce mesiacov.

## Oprávnenia
`GET /projects/{id}/what-if` vyžaduje čítanie harmonogramu. Zisk vidí iba používateľ s `controlling.read`, hotovosť navyše
s `invoice.read` a `cost.read`. Subdodávateľ tak vidí iba termín, cudzia firma dostane 404.

## Oprava v Predikcii
Predikcia doteraz zahadzovala nadväznosti vedené cez míľnik (A → míľnik → B), takže oneskorenie sa cez míľnik neprenieslo.
Teraz sa prenesie a termín súhlasí s výpočtom harmonogramu.

## Obmedzenia
- Počíta sa v kalendárnych dňoch, bez sviatkov, počasia a limitu, koľko ľudí sa na stavbu zmestí.
- Budúce sumy sú bez DPH a bez zádržného. Hotovosť je bilancia stavby, nie stav na účte firmy.
- Scenáre sa neukladajú ani neporovnávajú medzi sebou, dá sa iba odložiť odkaz.
