# Etapa 44: exporty zo všetkých hlavných zoznamov

Všetko, čo firma v aplikácii eviduje, sa dá stiahnuť. Oprávnenia sú rovnaké ako na obrazovke a každý export sa zapíše do auditu.

## Čo pribudlo

- **Zoznamy v Exceli**: zamestnanci, dodávatelia, objednávky, úlohy, nedostatky, sklad, vozový park (vozidlá, tankovania, náklady, servis)
  a inventúrny súpis. Úlohy a nedostatky na stavbe sa vyberú iba pre túto stavbu.
- **PDF s miestom na podpis**: protokol z kontroly a zmenový list pre investora. Interné náklady sa v zmenovom liste neuvádzajú.
- **Harmonogram**: PDF na šírku s Ganttovým diagramom a súbor iCal do kalendára. Kalendár je kópia v čase stiahnutia, sám sa neaktualizuje.
- **MRP**: balík pre účtovníčku obsahuje priečinok `mrp` so súbormi XML pre vydané a prijaté faktúry.
- **Záloha údajov firmy** (Nastavenia firmy, iba vlastník): ZIP s tabuľkami CSV. Nahrané súbory, chat, rozhovory s AI a prístupové údaje v nej nie sú.
  Najväčšia veľkosť je 4 MB, aplikácia pri väčšej zálohe vypíše chybu.

## Účtovné programy

- **MRP-K/S**: XML vo formáte MRPKSData 2.0. Štruktúra je overená schémou, skutočný import treba prvýkrát vyskúšať na kópii údajov.
  Číslo vydanej faktúry sa skráti na 10 znakov bez pomlčky (`FA2026-0001` → `FA20260001`), pôvodné číslo ostáva vo vlastnom poli.
- **KROS Omega**: zatiaľ Excel z balíka. Na priamy import treba vzorový súbor od účtovníčky (Omega: Firma → Export → Export do textového súboru),
  lebo presné poradie stĺpcov výrobca verejne neuvádza v overiteľnej podobe.

## Technicky

Bez zmeny databázy. API: `routers/exports_lists.py`, `protocol_pdf.py`, `mrp_xml.py`; web: `app/(app)/exports/`.
