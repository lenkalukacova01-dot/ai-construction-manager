# Etapa 39: Dochádzkový panel na tablete

Spoločný Android tablet na stavbe, na ktorom si pracovníci zapíšu príchod, odchod, prestávku a presun. Je súčasťou aplikácie, používa
tých istých zamestnancov, stavby a schvaľovanie hodín. Tablet nemá žiadny používateľský účet, takže sa z neho nedá dostať do ostatných častí.

## Ako to funguje

1. Pracovník ťukne na svoje meno a zadá PIN.
2. Vyberie **Príchod**, **Odchod**, **Prestávka** alebo **Idem na inú stavbu**. Ak je zapnuté fotenie, tablet ho pri príchode a odchode odfotí.
3. Zo smeny sa vypočítajú hodiny a zapíšu sa do **Dochádzky** na schválenie. Náklady stavby, podklady pre mzdy a uzávierka fungujú ako doteraz.
4. Na tablete si pracovník pozrie iba svoju dochádzku, požiada o voľno alebo preloženie, odpovie na otázku vedúceho a zmení si PIN.
5. Po 45 sekundách bez dotyku sa tablet vráti na zoznam mien.

**Bez signálu** sa dá zapisovať dochádzka. Záznam čaká v tablete a po pripojení sa odošle raz, bez duplicít. PIN sa overí až vtedy; ak nesedí,
záznam čaká v časti **Na kontrolu**. Žiadosti a osobné údaje sú dostupné iba s pripojením.

## Kancelária

| Dochádzka → | Na čo je |
|---|---|
| Dnes na stavbách | kto je v práci, na prestávke, kto z pridelených neprišiel |
| Smeny z tabletov | smeny, chýbajúce odchody, opravy, mesačná evidencia v PDF a Exceli |
| Na kontrolu | nepotvrdený PIN, záznamy staršie ako 7 dní, nezaradené záznamy |
| Preloženia | pridelenie na stavby a žiadosti; schvaľuje vedúci cieľovej stavby |
| Fotky | uložené fotky, ich veľkosť a mazanie po jednej aj hromadne |
| PIN kódy | zoznam zamestnancov, vydanie a zobrazenie PIN kódov, poslanie cez SMS alebo e-mail, export |
| Tablety | párovanie a odpojenie tabletov, pravidlá smien, fotografovanie |

Oprava vždy žiada dôvod. Pôvodný záznam sa neprepíše ani nezmaže, iba prestane platiť a ostane v histórii.

## Poslanie PIN kódu zamestnancovi

Robí iba vlastník v časti **Dochádzka → PIN kódy**. Aplikácia správu predvyplní, odosiela sa z vášho zariadenia, takže nie je potrebná platená SMS brána.

- **SMS z mobilu:** otvorte aplikáciu na firemnom mobile, pri zamestnancovi ťuknite na SMS a potom na „Otvoriť SMS“. Správu odošlite.
- **SMS z počítača:** na obrazovke sa ukáže QR kód. Naskenujte ho fotoaparátom firemného mobilu, otvorí sa pripravená SMS.
- **E-mail:** otvorí sa nová správa vo vašom poštovom programe.
- Aplikácia nevie, či ste správu naozaj odoslali, preto ukazuje „pripravené“. Nový PIN túto značku zruší.
- Telefón alebo e-mail, ktorý pri posielaní zadáte, sa uloží do karty zamestnanca.
- Export v PDF a Exceli obsahuje čitateľné PIN kódy. Po odovzdaní ho zmažte alebo skartujte. Každé zobrazenie, poslanie aj export je v audite.

## Nastavenie Android tabletu

1. V aplikácii otvorte na **svojom počítači** Dochádzka → Tablety, pridajte tablet a nechajte si zobraziť kód (platí 15 minút).
2. Na tablete otvorte v **Chrome** adresu aplikácie s koncovkou `/panel` a prepíšte kód. **Na tablete sa neprihlasujte svojím účtom.**
3. V ponuke Chrome vyberte **Pridať na plochu** a panel otvárajte cez túto ikonu.
4. Ak budete fotiť, povoľte pri prvom príchode kameru natrvalo.
5. Zamknite tablet na panel, aby sa z neho nedalo odísť:
   - **Pripnutie aplikácie** (zadarmo): v nastaveniach Androidu, časť Zabezpečenie, zapnite pripnutie aplikácie aj možnosť pýtať si pred
     odopnutím PIN zariadenia. Názvy sa líšia podľa výrobcu. Po reštarte tabletu treba panel pripnúť znova.
   - **Kioskový režim** (na trvalé používanie lepší): kiosková aplikácia alebo správa firemných zariadení (MDM), ktorá panel spustí aj po reštarte.
6. PIN zariadenia dajte iba vedúcemu. Tablet nechajte v nabíjačke a s automatickými aktualizáciami Chrome.
7. V paneli dole v časti **Ochrana údajov a tablet** skontrolujte, že práca bez signálu je „pripravená“.

Stratený tablet odpojte v časti Tablety. Prestane fungovať hneď, ako sa pripojí na internet. Neodoslané záznamy treba potom doplniť ručne.
Údaje prehliadača na tablete nemažte, kým panel ukazuje neodoslané záznamy.

## Fotografie a ochrana údajov

- Fotenie je **vypnuté**. Zapne ho iba oprávnená osoba po vyplnení účelu, právneho základu a potvrdení, že bolo právne posúdené.
- Fotí sa iba naživo prednou kamerou, výber súboru nie je možný. Keď kamera nefunguje, záznam sa uloží s označením „Bez fotky“.
- Tvár sa nerozpoznáva a neporovnáva. Fotka sa po nastavenej lehote (predvolene 90 dní) sama zmaže a každé zobrazenie sa zapíše.
- Vlastník a HR môžu fotky v časti **Fotky** zmazať aj skôr. Zmazanie sa nedá vrátiť, zapíše sa do auditu a záznam dochádzky ostáva.

## Oprávnenia

| Rola | Prehľad a smeny | Opravy, fotky, tablety, PIN | Pravidlá a fotenie |
|---|---|---|---|
| Vlastník, HR | všetky stavby | áno | áno |
| Projektový manažér, stavbyvedúci | pridelené stavby | na pridelených | nie |

Vlastné záznamy si nikto neopraví sám. Nový PIN môže vydať každý, kto spravuje PIN kódy, kedykoľvek. **Zobraziť platný PIN môže iba vlastník**, aj ten,
ktorý si pracovník zvolil sám; zobrazenie sa zapíše do auditu a pracovník je o tom na tablete informovaný. PIN vydaný pred etapou 40 sa zobraziť nedá.

## Technicky

- Migrácia `20261219003900_attendance_panel.sql`: schéma `attendance` s RLS. **Treba ju spustiť v Supabase pred nasadením kódu.**
- Tablet volá iba `POST /api/panel/{pair,state,events,photos,my,actions}`; token je v httpOnly cookie, v databáze je iba jeho odtlačok.
- PIN je v databáze ako odtlačok na overenie a zašifrovaný na zobrazenie vlastníkovi (migrácia `20261219004000_attendance_pin_reveal.sql`). Kľúč je
  v tej istej databáze, takže kto má správcovský prístup do Supabase, vie PIN zistiť. Po 5 chybách sa zamkne na 5 minút, po 15 na deň. Bez signálu ho tablet zašifruje kľúčom, ktorý otvorí iba server.
- Fotky používajú rovnaké úložisko `ACM_S3_*` ako dokumenty. Mazanie a upozornenia na chýbajúci odchod robí existujúca denná úloha.

## Čo nie je súčasťou

- Samostatná aplikácia v Google Play a diaľková správa tabletu.
- Rozpoznávanie tváre, odtlačky, čipové karty a sledovanie polohy.
- Výpočet mzdy. Zaokrúhľovanie, prestávky a nadčas nastavte podľa svojich pravidiel, zákonné limity aplikácia nekontroluje.
