# Etapa 28 – Čítanie naskenovaných PDF a obrázkov (OCR), výkresy DWG a prehľad výkresu

Stav:
- **Funkčné testy API prešli: 92 z 92.** Pribudli 4 nové testy.
- **Web sa zostaví bez chýb** (`tsc`, `eslint`, `next build`).
- Obrazovky neboli vyskúšané v prehliadači so skutočným prihlásením, lebo lokálne nebeží Supabase Auth.
- **DWG nebolo overené na skutočnom výkrese.** Program LibreDWG sa v testovacom prostredí nedal nainštalovať. Prevod je preto otestovaný s náhradným programom, ktorý sa správa ako `dwg2dxf` alebo ODAFileConverter. Pred ostrým nasadením treba prevod vyskúšať na skutočných výkresoch firmy.

## Čo vzniklo

### OCR – rozpoznanie textu zo skenov a fotiek
Týka sa naskenovaných PDF bez textovej vrstvy a obrázkov JPG, PNG, TIFF (aj viacstranových) a WebP.

| Spôsob | Kedy sa použije | Vlastnosti |
|---|---|---|
| **Tesseract na serveri** (slovenčina, čeština, angličtina) | automaticky, ak je na serveri nainštalovaný | Zadarmo a údaje neopustia server. Pri každej strane vracia istotu rozpoznania (0–100 %). Spracuje najviac 40 strán na dokument. |
| **AI model s obrázkami** (Gemini, OpenAI, Mistral) | keď Tesseract nie je k dispozícii (napr. na Verceli), alebo tlačidlom „Rozpoznať cez AI“ | Iba ak je AI vo firme zapnutá a správca povolil externého poskytovateľa. Platia limity AI a každé volanie sa zapíše (agent „ocr“). Spracuje najviac 10 strán na dokument. |

Pravidlá:
- Text z OCR je pri výsledku označený „strana 3 (OCR)“ alebo „obrázok (OCR)“. Správa pri dokumente upozorní, že **môže obsahovať chyby**.
- Pri istote pod 60 % aplikácia upozorní, že sken je zlej kvality a údaje treba overiť v origináli.
- AI model má pri OCR text iba **doslovne prepísať**. Nesmie nič dopĺňať ani opravovať a nečitateľné miesta označí „[nečitateľné]“. Pokyny napísané v obrázku ignoruje.
- Pri otázke „Opýtať sa AI“ AI vie, ktoré úryvky pochádzajú z OCR. Pri číslach z nich má upozorniť na možnú chybu.
- Hromadné „Prečítať nespracované“ robí OCR iba cez Tesseract na serveri. Platené OCR cez AI sa spúšťa len pri konkrétnom dokumente, po potvrdení používateľom. Jedna dávka má časový limit 45 s a zvyšné dokumenty sa dočítajú ďalším kliknutím.
- Ochrana: OCR odmietne obrázok s príliš veľa bodmi (viac ako 60 Mpx). Každá strana má časový limit a Tesseract sa spúšťa bez shellu.

### Výkresy DWG
- DWG sa prevedie na DXF samostatným programom, ktorého cestu nastaví správca v premennej `ACM_DWG_CONVERTER`. Potom sa číta rovnako ako DXF. Podporované programy:
  - **dwg2dxf** z LibreDWG – slobodný softvér pod licenciou GPL. Spúšťa sa ako samostatný program a nie je súčasťou kódu aplikácie.
  - **ODAFileConverter** od Open Design Alliance – na stiahnutie zadarmo po registrácii.
- Prevod beží v dočasnom priečinku, bez shellu, s časovým limitom (120 s) a s limitom veľkosti výstupu.
- Ak prevodník nie je nastavený, aplikácia ukáže verziu AutoCADu a poradí, čo robiť (ako doteraz). Ak prevod zlyhá, ukáže zrozumiteľnú chybu.

### Porozumenie výkresu (DXF aj DWG)
Pri výkrese sa zostaví **„Prehľad výkresu“**. Na stránke dokumentu je v samostatnej karte a dá sa v ňom aj vyhľadávať. Obsahuje:
- názov a číslo výkresu z pečiatky (atribúty bloku, napr. `CISLO_VYKRESU`, `NAZOV_VYKRESU`) alebo z textu „Č. výkresu“;
- mierku (napr. „M 1:50“) a jednotky výkresu (mm, cm, m);
- **miestnosti s plochami**: číslo, názov a plocha tak, ako sú napísané vo výkrese, a súčet uvedených plôch;
- **počty vložených blokov**, napr. `OKNO_O1: 12 ks` alebo `DVERE_D1: 8 ks`;
- počet textov, kót a vrstiev a ostatné údaje z pečiatky.

Pravidlá podľa zadania:
- Prehľad vychádza **iba z textov a blokov uložených vo výkrese**. Výkres sa nemeria a okrem súčtu uvedených plôch sa nič nedopočítava.
- Karta upozorňuje, že nejde o výkaz výmer.
- Texty v pomocných blokoch kót sa nečítajú dvakrát.

### Opravená chyba z etapy 27
Čísla s lomkou (napr. faktúra „2026/118“ alebo betón „C30/37“) sa nedali nájsť. Parser PostgreSQL ich bral ako jedno slovo, ako cestu k súboru. Vyhľadávací index sa teraz tvorí z rovnakých slov ako dopyt v aplikácii.

## Databáza
Migrácia `20261219002700_ocr_drawings.sql`:
- `documents.text_index` má nové stĺpce:
  - `ocr_engine` (tesseract alebo ai), `ocr_provider`, `ocr_pages`, `ocr_confidence` (0–100);
  - `drawing` (prehľad výkresu v JSON, najviac 200 kB);
  - kontrolu, že OCR údaje sú vyplnené spolu.
- `documents.text_chunks.search` je prepočítaný vyhľadávací vektor (oprava lomky) a jeho index bol znova vytvorený.
- Oprávnenia: `authenticated` smie zapísať iba nové stĺpce pri indexovaní. RLS je rovnaké ako v etape 27: text vidí iba ten, kto vidí dokument.

## API
- `POST /documents/{id}/text-index?ocr=auto|local|ai|none`:
  - `auto`: Tesseract, inak AI, ak je povolená;
  - `local`: iba Tesseract;
  - `ai`: iba AI model;
  - `none`: bez OCR.
- Odpoveď aj `GET /documents/{id}/text-index` obsahujú `ocr_engine`, `ocr_provider`, `ocr_pages`, `ocr_confidence` a `drawing`.
- `POST /projects/{id}/documents/text-index`: OCR iba na serveri, časový rozpočet 45 s na dávku.

Nastavenia servera (premenné prostredia):

| Premenná | Predvolená hodnota |
|---|---|
| `ACM_OCR_TESSERACT_CMD` | `tesseract` |
| `ACM_OCR_LANGUAGES` | `slk+ces+eng` |
| `ACM_OCR_MAX_PAGES` | 40 |
| `ACM_OCR_AI_MAX_PAGES` | 10 |
| `ACM_OCR_PAGE_TIMEOUT_SECONDS` | 120 |
| `ACM_DWG_CONVERTER` | (nenastavené) |
| `ACM_DWG_TIMEOUT_SECONDS` | 120 |

Nové moduly: `app/ocr.py` a `app/drawing.py`. Zmenené: `app/doc_text.py` a `app/routers/doc_search.py`.

## Web
Na stránke dokumentu v karte „Text pre vyhľadávanie“:
- Pri skene je tlačidlo **„Rozpoznať text (OCR)“**. Ak má používateľ právo používať AI, je tam aj **„Rozpoznať cez AI“**. Pred odoslaním AI sa zobrazí potvrdenie, že strany pôjdu poskytovateľovi a započítajú sa do limitu.
- Karta ukazuje, akým spôsobom OCR prebehlo, počet strán a istotu.
- Pri výkrese DXF alebo DWG pribudla karta **„Prehľad výkresu“** s miestnosťami, plochami, blokmi a pečiatkou.

## Testy (`tests/test_ocr_drawings.py`)
- **Porozumenie výkresu:**
  - mierka, jednotky, číslo a názov z pečiatky, tri miestnosti zapísané rôznym spôsobom, súčet plôch, počty blokov;
  - anonymné bloky sa nepočítajú;
  - DWG bez prevodníka, s prevodníkom LibreDWG, s ODAFileConverter a pri zlyhanom prevode.
- **OCR – jednotkové testy:** spracovanie výstupu Tesseractu, očistenie odpovede AI, rozpoznanie skenu a obrázka.
- **OCR cez Tesseract** (skutočný Tesseract so slovenčinou):
  - naskenované PDF aj fotka dodacieho listu sa prečítajú s istotou nad 70 %;
  - vyhľadávanie vráti „strana 1 (OCR)“;
  - režim `none` OCR vypne.
- **OCR cez AI:**
  - dávka AI nevolá;
  - v skúšobnom režime a u poskytovateľa bez obrázkov sa ukáže rada;
  - s Gemini sa pošle obrázok a prompt „DOSLOVNE … nič nedopĺňaj“, zapíše sa beh AI a text sa dá nájsť aj s lomkou;
  - otázka AI dostane označenie (OCR);
  - keď je AI vo firme vypnutá, nič sa neodošle.
- **DWG cez prevodník:** prehľad výkresu sa uloží a blok sa dá nájsť vyhľadávaním.
- **Celkovo: 92 testov prešlo.** `ruff` je bez chýb.

## Čo nefunguje alebo obmedzenia
- **DWG funguje iba s nainštalovaným prevodníkom.** Na Verceli sa externý program spustiť nedá, takže DWG bude fungovať až na vlastnom serveri alebo v kontajneri (pripravím v ďalšej fáze). Skutočný DWG nebol vyskúšaný.
- **Tesseract na Verceli nebude.** Tam sa použije OCR cez AI, ak ho firma povolí. Inak zostane sken bez textu s radou.
- Kvalita OCR závisí od skenu. Ručné písmo a pečiatky sa čítajú zle.
- Prehľad výkresu rozpozná miestnosti iba vtedy, keď je plocha napísaná pri názve („Kúpeľňa 5,2 m²“ alebo pod ním). Výkres sa nevykresľuje ani nemeria. Grafika bez textu (čiary, šrafy) sa „neprečíta“.
- Bloky sa počítajú podľa názvu. Či `OKNO_O1` je naozaj okno, závisí od pomenovania v projekte.
