# Etapa 49: portál investora

Migrácia `20261219004700_investor_portal.sql` (treba ju použiť pred nasadením kódu, po migráciách 4400 až 4600).
Obrazovka: stavba, **Portál investora**. Portál spravuje ten, kto má oprávnenie `diary.share`.

- **Investor vidí:** postup a termíny z harmonogramu (všetky činnosti alebo iba etapy a míľniky), vybrané fotky z denníka, vybrané dokumenty, správu a kontakt.
- **Nevidí:** náklady, rozpočet, faktúry, korešpondenciu, mená pracovníkov, partie, popisy činností ani text denníka.
- **Zmenové listy:** iba tie, ktoré sú schválené vo firme a niekto ich dal do portálu. Vidí ich a podpisuje iba odkaz s právom podpisovať. Podpis sa doplní do PDF a firma dostane upozornenie rovnako ako v etape 46.
- **Odkazy:** každý príjemca má vlastný, najviac na 2 roky, dá sa hneď zrušiť. V databáze je iba odtlačok, preto sa celý odkaz zobrazí len po vytvorení.
- **Dokument** ostáva vo vybranej verzii. Novšia verzia sa zverejní až po kliknutí.
- **Fotka** odchádza zmenšená a bez údajov o polohe. Dokument sa otvára krátkodobým odkazom do úložiska.
- Po zamietnutí sa dá ten istý list ponúknuť znova. Podpísaný súhlas ostáva aj po odobratí z portálu.

Investor nedostáva automatickú správu o novom zmenovom liste, treba mu dať vedieť.
