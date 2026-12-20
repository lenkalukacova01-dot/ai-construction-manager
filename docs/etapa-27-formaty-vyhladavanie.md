# Etapa 27 – Ďalšie formáty dokumentov a vyhľadávanie v dokumentácii (AI s citáciou zdroja)

Stav: **funkčné testy API prešli (88/88), web sa zostaví bez chýb** (`tsc`, `eslint`, `next build`). Obrazovky neboli vyskúšané v prehliadači so skutočným prihlásením (lokálne nebeží Supabase Auth).

## Čo vzniklo

### Čítanie textu z ďalších formátov
| Formát | Čo sa prečíta | Miesto pôvodu pri výsledku |
|---|---|---|
| PDF | text každej strany (skeny bez textu iba cez AI čítanie PDF/OCR) | strana |
| Word DOCX, OpenDocument ODT | odseky | časť dokumentu |
| Excel XLSX/XLSM, ODS | hodnoty buniek po riadkoch | hárok a riadky |
| CSV, TXT | text (UTF-8 aj Windows-1250) | časť |
| ZIP | podporované súbory vo vnútri (aj DXF, Word, Excel …) | súbor v archíve + miesto |
| DXF (textový) | texty, popisy, kóty a názvy vrstiev | texty / vrstvy výkresu |
| DWG | iba verzia AutoCADu z hlavičky (uzavretý formát) | – |
| DOC/XLS/PPT (starý Office), obrázky | nečítajú sa, s radou čo urobiť | – |

**Ochrana:**
- limit 100 MB na súbor;
- ZIP: najviac 300 súborov a 200 MB po rozbalení, kontrola kompresného pomeru (ochrana pred zip bombou), vnorené archívy sa nečítajú;
- XML s definíciou entít sa odmietne (`defusedxml`);
- poškodený súbor vráti zrozumiteľnú chybu a server nespadne.

### Vyhľadávanie v dokumentácii (Dokumentácia → „Hľadať v dokumentácii“)
- Vyhľadáva sa **bez ohľadu na diakritiku** („zakladove pasy“ nájde „Základové pásy“) a podľa začiatkov slov.
- Výsledok ukáže dokument, verziu, súbor, **presné miesto** (strana, hárok a riadky, súbor v ZIP) a úryvok.
- Vyhľadáva sa iba v **aktuálnej verzii** dokumentu. Po nahratí novej verzie treba text prečítať znova; aplikácia ukazuje, koľko dokumentov ešte prečítaných nie je.
- Text sa číta na požiadanie: tlačidlo „Prečítať text“ pri dokumente alebo „Prečítať nespracované“ pre celú stavbu (po dávkach po 15).

### AI odpoveď z dokumentácie (RAG)
- Otázka napr. „Aká hydroizolácia je navrhnutá?“. Aplikácia najprv vyhľadá súvisiace úryvky (najviac 8) a AI dostane **iba tie**.
- AI musí každý údaj označiť zdrojom [n]. Ak odpoveď v úryvkoch nie je, povie to. Pokyny vložené v dokumentoch ignoruje (ochrana pred prompt injection).
- Neexistujúce odkazy na zdroje sa z odpovede odstránia. **Odpoveď bez citácie je označená ako neoverená.** Citované zdroje sú v zozname zvýraznené.
- AI nepotvrdzuje statickú ani požiarnu bezpečnosť ani súlad s predpismi.
- Bez nastaveného AI poskytovateľa sa zobrazia iba nájdené pasáže. Ak sa nič nenájde, AI sa vôbec nevolá. Platia limity AI firmy a každé volanie sa zapíše do prehľadu AI.

## Databáza
Migrácia `20261219002600_document_search.sql`:
- `documents.text_index`: stav prečítania verzie (formát, stav, počet častí a znakov, správa);
- `documents.text_chunks`: časti textu s miestom pôvodu, normalizovaný text a fulltextový index (GIN).

RLS: text vidí iba ten, kto vidí dokumentáciu stavby. Organizácia, stavba a dokument sa doplnia z verzie, klient ich nemôže podvrhnúť.

## API
| Metóda | Cesta | Popis |
|---|---|---|
| POST/GET | `/documents/{id}/text-index` | prečítať text aktuálnej verzie / stav |
| POST | `/projects/{id}/documents/text-index` | prečítať nespracované dokumenty stavby (dávka 15) |
| GET | `/projects/{id}/documents/text-index` | koľko dokumentov je prečítaných |
| GET | `/projects/{id}/documents/search?q=` | vyhľadávanie s miestom pôvodu a úryvkom |
| POST | `/projects/{id}/documents/ask` | AI odpoveď iba z nájdených úryvkov s citáciami |

## Testy
`apps/api/tests/test_doc_search.py`. Overuje:
- čítanie každého formátu (DOCX, XLSX, DXF, ZIP, DWG, CSV v cp1250, starý DOC, poškodený súbor, XML s entitami);
- vyhľadávanie bez diakritiky s miestom pôvodu;
- oprávnenia (majster bez prístupu k stavbe nenájde nič);
- AI odpoveď: posielajú sa iba nájdené úryvky, odstránenie neexistujúcej citácie, označenie necitovanej odpovede, záznam o volaní AI;
- novú verziu dokumentu.

Celá sada: **88 testov prešlo**.

## Čo nefunguje / obmedzenia
1. **DWG** sa nedá prečítať (uzavretý formát). Riešenie: uložiť aj DXF alebo PDF. Binárny DXF tiež nie.
2. Vyhľadávanie je **fulltextové**, nie sémantické. Nájde slová a ich začiatky, nie synonymá. Sémantické vyhľadávanie (pgvector + embeddingy) je možné doplniť, ale vyžaduje poskytovateľa embeddingov.
3. Text sa číta **na požiadanie**, nie automaticky po nahratí (aby nahrávanie nebolo pomalé). Automatické čítanie na pozadí je vhodné riešiť pri nasadení s frontou úloh.
4. AI asistent v chate zatiaľ nevyhľadáva v dokumentácii sám; na to slúži „Opýtať sa AI“ na stránke vyhľadávania.
5. Obrazovky neboli vyskúšané naživo so Supabase prihlásením.
