# Etapa 23 – BIM / IFC model

## Čo vzniklo
- **Spracovanie IFC modelu**: IFC súbor (.ifc, IFC2X3 / IFC4 / IFC4X3) sa nahrá do dokumentácie stavby ako bežný dokument. V detaile dokumentu je tlačidlo „Spracovať BIM model“. Aplikácia (ifcopenshell) prečíta:
  - prvky (bez otvorov a priestorových celkov), ich GlobalId, triedu IFC, názov, typ, podlažie a materiál;
  - množstvá **iba z modelu** (Qto: dĺžka, plocha, objem) prepočítané na m / m² / m³ podľa jednotiek projektu. Nič sa nedopočítava – prvky bez množstiev sú výslovne označené.
  - Limit je 100 MB a 50 000 prvkov (pri prekročení je model označený ako neúplný).
- **Záložka „BIM model“** v stavbe: zoznam spracovaných modelov a verzií.
- **Prehľad modelu**: súhrny podľa podlaží a typov prvkov (počet, m², m³, prepojené), filter prvkov (podlažie, typ, prepojenie, text alebo GlobalId) a stránkovanie.
- **Prepojenia (5D a 4D)**:
  - Vybrané prvky sa dajú prepojiť s položkou rozpočtu, a to so schváleným rozpočtom, inak s najnovším návrhom.
  - Základ množstva sa odvodí z jednotky položky: m → dĺžka, m2 → plocha, m3 → objem, ks → kusy. Pri inej jednotke ho treba zvoliť.
  - Prvky sa dajú prepojiť aj s činnosťou harmonogramu.
  - **Prepojenie nikdy nemení rozpočet ani harmonogram.**
- **5D výkaz**:
  - Porovnáva množstvá z modelu s množstvom v rozpočte podľa položiek: rozdiel a percento.
  - Stavy sú: v tolerancii (predvolene ±5 %), model má viac, model má menej, chýbajú množstvá, rôzne základy.
  - Výkaz je iba informatívny.
- **4D**: zoznam činností s prepojenými prvkami a 4D režim v 3D.
- **Prenos prepojení do novej verzie modelu**: nová verzia IFC toho istého dokumentu prevezme prepojenia podľa GlobalId tlačidlom. Hlásenie uvedie, koľko prepojení sa prenieslo, koľko už existovalo a pri koľkých prvok v novej verzii chýba.
- **3D prehliadač** (web-ifc + three.js) beží priamo v prehliadači:
  - otáčanie, posun, priblíženie a výber prvku kliknutím;
  - filter podlažia;
  - režimy: farby z modelu, 5D (prepojené / neprepojené) a 4D s posuvníkom dátumu (hotové / prebieha / nezačaté podľa plánovaných termínov);
  - IFC súbor ide cez server aplikácie, takže úložisko nemusí povoliť CORS.

## Databáza (migrácia `20261219002200_bim.sql`)
- `bim.models`
  - Väzba na verziu dokumentu (unikátna) a na dokument.
  - Spúšťač overí stavbu a stav „nahratá“.
  - Autor a čas sa nastavujú v DB.
  - Audit.
- `bim.elements`
  - Nemenné: používateľ nemá právo UPDATE ani DELETE.
  - Vkladať ich smie iba ten, kto model spracoval, a to do 10 minút.
- `bim.element_links`
  - Buď položka rozpočtu, alebo činnosť.
  - Spúšťač overí, že cieľ patrí k tej istej stavbe a že ho používateľ smie vidieť (budget.read, resp. schedule.read). Kontrola cudzieho kľúča totiž RLS obchádza.
  - Audit.
- RLS:
  - čítanie vyžaduje `document.read`;
  - spracovanie, prepájanie a mazanie vyžaduje `document.write`;
  - 5D výkaz vyžaduje navyše `budget.read`, 4D vyžaduje `schedule.read`.

## API (`app/routers/bim.py`, `app/bim.py`)
- `POST /document-versions/{id}/bim` – spracovať IFC (422 pri inom ako IFC súbore alebo pri poškodenom IFC, 409 pri opakovanom spracovaní)
- `GET /projects/{id}/bim-models`, `GET /documents/{id}/bim-models`, `GET /bim-models/{id}`, `DELETE /bim-models/{id}`
- `GET /bim-models/{id}/elements` (filter), `GET /bim-models/{id}/element-index` (pre 3D)
- `GET /bim-models/{id}/link-targets`, `POST /bim-models/{id}/links`, `DELETE /bim-links/{id}`, `POST /bim-models/{id}/carry-links`
- `GET /bim-models/{id}/budget-report` (5D), `GET /bim-models/{id}/schedule` (4D), `GET /bim-models/{id}/file` (krátkodobá podpísaná adresa)

## Web
- Stránky:
  - `projects/[id]/bim` (zoznam modelov);
  - `projects/[id]/bim/[modelId]` (prehľad, prvky, prepojenia, 5D, 4D);
  - `projects/[id]/bim/[modelId]/3d` (3D prehliadač);
  - `.../file` (prúdové odovzdanie IFC súboru).
- Komponenty: `bim-panels.tsx`, `bim-viewer.tsx`, akcie `bim-actions.ts`, typy `types-bim.ts`.
- Súbor `public/web-ifc/web-ifc.wasm` (verzia 0.0.81 – pri aktualizácii balíka web-ifc ho treba skopírovať znova).
- Middleware (proxy) už nespúšťa kontrolu prihlásenia pri súboroch `.wasm`.

## Testy
- API: **78/78 prešlo** (2 nové v `tests/test_bim.py`). IFC modely sa generujú priamo v teste (`tests/ifc_samples.py`), žiadne cudzie súbory.
  - **Čítanie IFC**:
    - presné množstvá z Qto;
    - vynechanie otvorov;
    - podlažia, typ, materiál;
    - prvok bez množstiev ostane prázdny;
    - IFC2X3;
    - odmietnutie PDF a poškodeného IFC.
  - **Tok cez API**:
    - oprávnenia: majster číta, ale nespracuje ani neprepojí; cudzia firma dostane 404;
    - 5D výkaz s presnými rozdielmi (−0,5 m³ = −6,2 %), tolerancia, neúplné množstvá, jednotka bez základu;
    - rozpočet sa nezmenil (rovnaká verzia aj stav);
    - 4D dáta;
    - prenos prepojení podľa GlobalId (aj opakovaný);
    - zrušenie prepojenia, odstránenie modelu.
  - **RLS priamo v DB**:
    - cudzí nevidí prvky;
    - prvky nemožno meniť;
    - prepojenie na položku inej stavby neprejde;
    - majster nevloží prepojenie;
    - prvky nevloží ani konateľ, ak model nespracoval.
- Web: `tsc`, `eslint` a `next build` sú bez chýb.
- 3D prehliadač bol overený v prehliadači (Chromium) na dvojpodlažnom modeli s geometriou: načítanie, výber prvku kliknutím a 4D farbenie podľa dátumu. Snímka: `etapa-23-bim-3d-4d.png`.

## Čo zatiaľ nie je / obmedzenia
- IFC XML (.ifcxml) ani IFC ZIP (.ifczip) zatiaľ nepodporujeme.
- Spracovanie beží priamo v požiadavke. Veľmi veľké modely (desiatky MB) môžu trvať dlho a pri hostingu s časovým limitom funkcie ich treba spracovať na samostatnom serveri API (FastAPI), nie vo Vercel Functions.
- Prvky bez tvaru v IFC sa v 3D nezobrazia (prehliadač to uvedie).
- Kolízie (clash detection), rezy a meranie v 3D nie sú súčasťou tejto etapy.
- AI nad modelom nie je. Model slúži ako zdroj údajov; AI z neho nič nepotvrdzuje (statiku ani súlad s predpismi).
