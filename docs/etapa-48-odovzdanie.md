# Etapa 48: odovzdávacia dokumentácia

Bez migrácie. Obrazovka: stavba, Pas budovy, **Pripraviť dokumentáciu**. Potrebné oprávnenie `passport.publish`.

- **Kontrola:** neuzavreté nedostatky, rozpracované kontroly, prázdne kategórie dokumentov a zariadenia bez návodu, záručného listu alebo revízie.
- **Balík ZIP:** zoznam zariadení a revízií v Exceli, súbory pasu, vybrané dokumenty (aktuálna verzia), protokoly a zmenové listy v PDF, `OBSAH.txt`.
- **Vopred vypnuté:** zmluvy, kategória Ostatné, zmenové listy a súbory pasu, ktoré nie sú viditeľné cez QR kód.
- **Nikdy v balíku:** interné poznámky zariadení, faktúry, korešpondencia.
- Balík sa posiela priebežne, najviac 400 MB príloh. Súbor, ktorý sa nedá načítať z úložiska, je uvedený v `CHYBAJUCE SUBORY.txt`.
- Každé stiahnutie sa zapíše do auditu.

Po nasadení treba overiť jeden balík väčší ako 4,5 MB: priebežné posielanie cez Vercel sa v testovacej kópii overiť nedá.
Pripomienky blížiacich sa revízií a konca záruky posiela aplikácia už od etapy 38.
