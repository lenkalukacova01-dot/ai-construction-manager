# Etapa 22 – AI analýza fotiek zo stavby

## Čo vzniklo
- Pri každej fotke v stavebnom denníku je odkaz **„AI kontrola fotky“**.
- AI fotku popíše a navrhne:
  - možné nedostatky **BOZP**: chýbajúca prilba alebo vesta, nezabezpečený okraj alebo otvor, zábradlie, lešenie, výkop, uloženie materiálu;
  - možné nedostatky **kvality**: trhliny, vlhkosť, korózia, krytie výstuže, poškodenie;
  - **postup prác** a **materiál** na fotke.
- Každý návrh má kategóriu, závažnosť, popis, mieru istoty a ak sa dá, aj **vyznačenú oblasť na fotke**. Navrhnutá je čiarkovaná, potvrdená plná.
- Návrh sa dá **potvrdiť, zamietnuť alebo vrátiť**. Z návrhu BOZP alebo kvality sa jedným krokom **zapíše nedostatok**: s názvom, zodpovedným, termínom a odkazom na fotku a dátum denníka.
- Analýzu možno zopakovať. Ukladá sa história a pri každej analýze poskytovateľ a model.

## Pravidlá a bezpečnosť
- **Rozhoduje vždy človek.** AI nič nevytvorí sama; nedostatok vznikne iba na pokyn používateľa s právom zapisovať nedostatky na stavbe.
- **Istota najviac 60 %.** Fotka je podnet na kontrolu, nie dôkaz. Ak AI nič nenájde, aplikácia upozorní, že to neznamená, že je všetko v poriadku.
- **AI nepotvrdzuje statickú bezpečnosť ani súlad s normami.** Takéto tvrdenia sa automaticky vyradia a používateľ dostane upozornenie. Pod výsledkom je vždy výhrada.
- **Súkromie:**
  - Fotka sa pred odoslaním zmenší (najviac 1600 px) a **odstránia sa z nej metadáta vrátane GPS**.
  - Model má zakázané identifikovať osoby; o ľuďoch píše iba vo vzťahu k ochranným pomôckam.
- **Poskytovateľ** musí vedieť čítať obrázky (Gemini, OpenAI, Mistral). Platí zapnutie AI vo firme, súhlas s externým poskytovateľom, hodinový a mesačný limit a záznam každého behu (agent `quality_inspector`).
- **Prístup:** analýzu spustí iba ten, kto vidí stavebný denník stavby a smie používať AI. Výsledky vidí, kto vidí denník.
- **Databáza:**
  - Analýza je nemenná. Pri návrhu sa dá zmeniť iba rozhodnutie a prepojenie na nedostatok.
  - Nedostatok musí byť z tej istej stavby. Návrh, z ktorého vznikol nedostatok, už nemožno zamietnuť.
  - Rozhodnutia sa auditujú.

## Databáza
`ai.photo_analyses`, `ai.photo_findings` (RLS, stĺpcové oprávnenia, kontrolné triggery, audit).

## API
`GET /diary-photos/{id}/ai`, `POST /diary-photos/{id}/ai-analysis`, `PATCH /ai-photo-findings/{id}`, `POST /ai-photo-findings/{id}/issue`.

## Testy
`tests/test_ai_photos.py` (2 testy) pokrýva:
- zrozumiteľnú chybu pri poskytovateľovi bez obrázkov;
- odoslanú fotku: zmenšená, bez EXIF a GPS, s pokynmi;
- spracovanie odpovede: istota, neplatné oblasti, vyradenie tvrdenia o statike, poradie;
- oprávnenia (robotník, cudzia firma) a rozhodnutia;
- nedostatok iba z BOZP alebo kvality a zákaz opakovania;
- nemennosť v databáze, záznam behu, chybu poskytovateľa a vypnutú AI.

Celkovo prešlo **76/76 testov** a ruff je čistý. Na webe prešli tsc, eslint aj `next build` bez chýb. Vzhľad panela som skontroloval na snímke.

## Čo zatiaľ nie je
- Analýza fotiek pri značkách výkresov a v chate (teraz iba fotky zo stavebného denníka).
- Hromadná analýza všetkých fotiek dňa.
- Kvalitu rozpoznávania nemožno overiť bez skutočného modelu a skutočných fotiek. Testy overujú spracovanie a pravidlá, nie presnosť modelu.
