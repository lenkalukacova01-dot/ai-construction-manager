# Etapa 18 – AI kontrola súladu dokumentácie a cenové podklady pre rozpočet

Stav: **funkčné a otestované lokálne** (API 66/66 testov, web tsc + eslint + produkčný build). Iba lokálne, nič nebolo
odoslané na GitHub.

## Čo vzniklo

**Kontrola súladu dokumentácie** (Dokumentácia stavby → „AI kontrola súladu“)
- Porovná parametre, ktoré AI vyťažila z PDF (etapa 17), medzi aktuálnymi verziami všetkých dokumentov stavby.
- **Rozpor**: parametre, ktoré má stavba iba jednu hodnotu (zastavaná a úžitková plocha, obostavaný priestor, výšková
  úroveň ±0,000, počet podlaží, snehová oblasť), majú v dokumentoch rôzne hodnoty. Ak sú rozporné aj potvrdené údaje,
  je to „rozpor“, inak „overiť“.
- **Iba v jednom dokumente**: trieda betónu, oceľ, stupeň vplyvu prostredia, požiarna odolnosť a U-hodnota, ktoré
  uvádza iba jeden dokument. Je to informácia na kontrolu, lebo rôzne konštrukcie môžu mať rôzne hodnoty.
- **Zmena v revízii**: čo sa zrušilo a čo pribudlo medzi poslednými dvoma revíziami jedného dokumentu, s výzvou overiť
  rozpočet a harmonogram.
- Pri každom náleze je dokument, verzia, strana, hodnota a to, či je potvrdená. Zamietnuté údaje sa nepočítajú.

**Cenové podklady pre rozpočet** (Rozpočet → „Cenové podklady z histórie“)
- Ku každej položke nájde porovnateľné ceny iba z vlastných údajov firmy: schválené objednávky, schválené prijaté
  faktúry a schválené rozpočty iných stavieb.
- Párovanie: rovnaká merná jednotka (m3 = m³, h = hod…) a podobný názov (zhoda slov vrátane označení ako C25/30).
- Ukáže medián, rozpätie, poslednú cenu, počet cien a zdroje (doklad, stavba, dátum). Náklad, ktorý sa od mediánu
  líši o viac ako 25 %, je označený ako vyšší alebo nižší ako obvykle. Položka bez ceny je označená tiež.
- Keď podklady chýbajú, zobrazí „bez podkladov“. Cena sa nikdy nedopočítava ani neodhaduje.

## Databáza a API
Bez novej migrácie: obe funkcie iba čítajú existujúce údaje pod RLS používateľa.
- `GET /projects/{id}/ai-consistency`
- `GET /budgets/{id}/ai-price-hints`

## Bezpečnosť
- Kto nevidí stavbu alebo rozpočet, dostane 404.
- Cenové podklady rešpektujú oprávnenia. Projektový manažér vidí iba ceny zo svojich stavieb, cudzie objednávky
  a faktúry sa mu nezobrazia.
- Výsledky sú podklad na kontrolu. Nie sú cenovou ponukou, potvrdením súladu s normou ani statickej bezpečnosti.
  Upozornenie je na oboch stránkach.

## Testy (`tests/test_ai_insights.py`, 2 nové; spolu 66 passed)
- Súlad: rozdielna zastavaná plocha v statike a architektúre (overiť, po potvrdení oboch rozpor), zamietnutá hodnota
  rozpor zruší, trieda betónu iba v jednom dokumente, nová revízia zmení C30/37 na C35/45, cudzia firma.
- Ceny: medián a rozpätie z dvoch riadkov objednávky a faktúry, výpočet odchýlky +39,1 %, neschválená objednávka sa
  nepočíta, iná jednotka, položka bez podkladov aj bez ceny, oprávnenia projektových manažérov.

## Čo nie je hotové
- Kontrola porovnáva iba parametre, ktoré etapa 17 vie vyťažiť. Kontrola výkresov (DWG, IFC/BIM) a výpočtov zatiaľ
  nie je.
- Párovanie cien je podľa slov v názve, nie podľa kódov cenníka (ÚRS/Cenkros). Cudzie cenníky sa nepoužívajú.
- Ďalšie časti MVP 4 sú AI predikcie (oneskorenie, prekročenie nákladov), analýza fotiek a BIM.
