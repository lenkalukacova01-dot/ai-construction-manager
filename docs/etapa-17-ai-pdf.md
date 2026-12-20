# Etapa 17 – AI čítanie PDF dokumentácie a faktúr

Stav: **funkčné a otestované lokálne** (API 63/63 testov, web tsc + eslint + produkčný build). Kód je iba lokálne
(vetva `feat/ai-dokumenty`), nič nebolo odoslané na GitHub.

## Čo vzniklo

**Projektová dokumentácia (bod 7 zadania)**
- Tlačidlo „Prečítať technické údaje“ v detaile PDF dokumentu.
- Text sa číta po stranách (najviac 80 strán). Profesia sa určí podľa odborných slov (statika, ARCH, ZTI, ÚK, VZT, ELI,
  PBS, plyn, energetika, komunikácie, geológia) aj so spoľahlivosťou a poradím kandidátov.
- Technické parametre: trieda betónu, betonárska oceľ, stupeň vplyvu prostredia, požiarna odolnosť, U-hodnota, zaťaženie,
  hrúbky, zastavaná a úžitková plocha, obostavaný priestor, výšková úroveň ±0,000, počet podlaží, snehová oblasť.
- Každý údaj má **stranu, doslovný úryvok, spoľahlivosť, revíziu (verziu dokumentu)** a stav návrh / potvrdené / zamietnuté.

**Faktúry (bod 16)**
- Tlačidlo „Prečítať faktúru“: dodávateľ, IČO, DIČ, IČ DPH, IBAN, číslo, VS, dátumy vystavenia, dodania a splatnosti,
  základ, DPH, celkom, číslo objednávky. Vlastná firma sa nepomýli s dodávateľom (porovnanie s IČO/DIČ/IBAN firmy).
- Kontroly: faktúra adresovaná vašej firme, kontrolná číslica IČO a IBAN, základ + DPH = celkom, zodpovedajúca sadzba DPH,
  splatnosť, dodávateľ v registri, **IBAN iný ako v registri (varovanie pred podvodnou faktúrou)**, duplicita,
  **porovnanie s objednávkou** (rovnaký dodávateľ a stavba, rozdiel základu, zhoda čísla objednávky).
- „Vytvoriť návrh faktúry z PDF“: iba z **potvrdených** údajov, ako návrh (draft) s jedným riadkom za základ dane,
  voliteľne priradený k objednávke. Sadzba DPH sa určí zo súm, inak ju treba zvoliť. Rozporné sumy alebo duplicitu odmietne.

**Jazykový model a OCR**
- V skúšobnom režime pracujú iba pravidlá (zadarmo, bez kľúča).
- So skutočným poskytovateľom model doplní ďalšie údaje. Každý úryvok z modelu sa **overí v texte uvedenej strany**.
  Keď sa nenájde, údaj sa označí „zdroj neoverený“ a spoľahlivosť klesne najviac na 30 %. Keď model a pravidlá
  nájdu tú istú hodnotu, spoľahlivosť stúpne.
- Naskenované PDF: prvé 3 strany sa vykreslia ako obrázky a pošlú poskytovateľovi s podporou obrázkov (Gemini, OpenAI,
  Mistral). Údaje z OCR nie sú nikdy „overené“ (spoľahlivosť najviac 50 %). Iní poskytovatelia a skúšobný režim
  povedia, že ide o sken, a nič nevymýšľajú.
- Výpadok alebo nečitateľná odpoveď modelu: použijú sa pravidlá a používateľ je upozornený.

## Databáza
Migrácia `20261219001800_ai_documents.sql`:
- `ai.document_analyses`: výsledok čítania jednej verzie dokumentu. Je nemenný (iba SELECT a INSERT). Vidí ho ten, kto
  vidí dokument (RLS dokumentov). Vložiť ho smie iba autor s `ai.use` a verzia musí patriť k dokumentu, stavbe a firme.
- `ai.findings`: návrhy. Trigger vynúti stav „navrhnuté“ pri vložení a pri rozhodnutí doplní, kto a kedy rozhodol.
  Meniť sa dá iba stav a iba s právom `document.write` na stavbe. Každé rozhodnutie ide do auditu.

## API
- `POST /documents/{id}/ai-analysis` `{kind: technical|invoice}`
- `GET /documents/{id}/ai-analyses`, `GET /document-analyses/{id}`
- `PATCH /ai-findings/{id}` `{status}`
- `POST /document-analyses/{id}/invoice`

Platia limity a vypnutie AI z Nastavenia AI. Každý beh sa zapíše do auditu AI (agent `document_analyst`).

## Bezpečnosť
- Kto nevidí dokument, nevidí ani analýzu (404). Subdodávateľ AI nepoužíva.
- Kontroly faktúry používajú oprávnenia používateľa: bez práva na register, faktúry alebo objednávky je kontrola
  „neoverené“, nie cudzie údaje.
- Návrh potvrdí iba človek s právom upravovať dokumentáciu. Faktúru vytvorí iba človek s právom zadávať faktúry.
- Kľúče poskytovateľov sa nikdy nedostanú do odpovede ani do auditu. Externý poskytovateľ dostane text PDF iba
  po súhlase správcu (ako v etape 16).
- AI nepotvrdzuje statickú bezpečnosť ani zákonnú zhodu. Upozornenie je pri každom čítaní.

## Testy (`tests/test_ai_documents.py`, 3 nové; spolu 63 passed)
- Technická správa: profesia, parametre so stranou a úryvkom, potvrdenie / zamietnutie / vrátenie, majster nesmie
  potvrdiť, cudzia firma nič nevidí, trigger a nemennosť v databáze, audit, sken v skúšobnom režime, iný typ súboru
  než PDF, poškodené PDF, subdodávateľ.
- Faktúra: všetky údaje a kontroly, zhoda s objednávkou, vytvorenie návrhu faktúry z potvrdených údajov, právo majstra,
  duplicita, podvodná faktúra (iný IBAN, vyššia suma, iný odberateľ), zamietnutý údaj sa nepočíta.
- Model (cez simulovaného poskytovateľa): overené aj vymyslené úryvky, OCR skenu s obrázkami, výpadok a nečitateľná
  odpoveď, poskytovateľ bez obrázkov, vypnutá AI.

**Chyby nájdené pri testoch a opravené:** súbor iného typu s príponou .pdf prešiel kontrolou typu (teraz rozhoduje typ
súboru); číslo faktúry sa dalo zameniť so slovom za „FAKTÚRA“ (číslo teraz musí obsahovať číslicu); profesia z OCR mala
príliš vysokú spoľahlivosť.

## Čo nie je hotové
- Nič sa netestovalo so skutočným poskytovateľom, lebo na serveri nie sú kľúče. Overené je to so simulovanou odpoveďou
  v tvare OpenAI API.
- Riadky faktúry sa nevyťažujú po položkách. Návrh faktúry má jeden riadok za základ dane, ktorý treba v návrhu
  rozpísať, keď je to potrebné.
- OCR číta najviac 3 strany skenu. Výkresy (DWG/IFC) a porovnávanie revízií medzi sebou prídu v ďalších etapách.
