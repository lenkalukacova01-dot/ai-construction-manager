# Etapa 3 – položkový rozpočet, náklady, ekonomické ukazovatele a dokumentácia

Dátum: 19. 12. 2026

## Čo bolo vytvorené

| Oblasť | Databáza | API | Web |
| --- | --- | --- | --- |
| Položkový rozpočet | `budgets.budgets`, `budgets.budget_items` | verzie, položky, schválenie, import/export | `/projects/{id}/budget`, detail verzie |
| Skutočné náklady | `controlling.cost_entries` | zápis, úprava, storno, filter | `/projects/{id}/costs` |
| Ekonomické ukazovatele | funkcia `controlling.project_indicators` | `GET /projects/{id}/indicators` | `/projects/{id}/economics` |
| Dokumentácia | `documents.documents`, `documents.document_versions` | nahrávanie cez podpísané URL, verzie, sťahovanie, archivácia | `/projects/{id}/documents`, detail dokumentu |

Projekt má nové záložky (Prehľad, Rozpočet, Náklady, Ekonomika, Dokumentácia). Záložka sa zobrazí iba
tomu, kto má príslušné oprávnenie. Rozhodnutie však vždy robí API a databáza.

Tlačidlo „Prihlásiť sa cez Google“ sa zobrazí až po nastavení `AUTH_GOOGLE_ENABLED=true`. Aplikácia sa tak dá
spustiť iba s prihlasovaním e-mailom.

## Definície ukazovateľov

Všetky sumy sú bez DPH v mene projektu (NUMERIC, nikdy float). Súčty položiek sú generované stĺpce
`round(množstvo × jednotková suma, 2)`.

| Ukazovateľ | Výpočet |
| --- | --- |
| Plánované náklady (PN) | súčet `total_cost` položiek **schváleného** rozpočtu |
| Rozpočtová cena | súčet `total_price` položiek schváleného rozpočtu |
| Skutočné náklady (SN) | súčet aktívnych (nestornovaných) nákladov |
| Plánovaná marža | zmluvná cena − PN; % = / zmluvná cena |
| Čerpanie rozpočtu | SN / PN × 100 |
| Odchýlka nákladov | SN − PN (kladná = prekročenie) |
| Prognóza nákladov (EAC) | Σ po kódoch položiek max(plán, skutočnosť) + náklady bez kódu + náklady s kódom mimo rozpočtu |
| Prognóza marže | zmluvná cena − EAC; % = / zmluvná cena |

Percentá sú zaokrúhlené na 2 desatinné miesta. Pri nulovom menovateli je výsledok prázdny (nie nula ani chyba).
Náklady sa s rozpočtom párujú podľa kódu položky, takže fungujú aj po schválení novej verzie rozpočtu.

## Čo je plne funkčné (overené testami)

- Rozpočet má verzie číslované v databáze a kópiu položiek z predchádzajúcej verzie. Schválenie vyžaduje
  `budget.approve`, prázdny rozpočet schváliť nejde. Schválený rozpočet je nemenný (položky, názov, zmazanie),
  na projekte je najviac jeden platný rozpočet a predchádzajúci sa označí ako nahradený. Overené aj priamymi
  SQL príkazmi pod identitou vlastníka.
- Zaokrúhlenie je overené na hraničných prípadoch: 3,3333 × 1,5 = 5,00 a 0,3333 × 0,15 = 0,05.
- Ukazovatele sú overené na ručne vypočítanom príklade: prekročená položka, dobropis, náklad bez kódu,
  kód mimo rozpočtu a stornovaný náklad. Všetkých 13 súm a percent sedí na cent.
- Import CSV/XLSX: slovenské hlavičky aj typy, desatinná čiarka, oddeľovač `;` alebo `,`, UTF-8 aj Windows-1250.
  Platí zásada všetko alebo nič: pri chybe sa vrátia čísla riadkov a nič sa neuloží. Export CSV/XLSX sa dá znova
  naimportovať so zhodnými súčtami. Bunky začínajúce `= + - @` sú chránené pred vložením vzorca.
- Dokumenty: povolené typy súborov, najviac 100 MB. Podpísaná URL zahŕňa typ aj veľkosť a platí 5 minút.
  Po nahratí API overí veľkosť objektu v úložisku. Verzie sú nemenné, stiahnutie ide cez krátkodobý odkaz a
  voliteľne sa zapíše do auditu. Dokončiť nahrávanie môže iba ten, kto ho začal.
- Oprávnenia: stavbyvedúci pripraví rozpočet a zapisuje náklady, schváliť nesmie. Projektový manažér
  pridelenej stavby schvaľuje. Účtovník číta všetko a zapisuje náklady, rozpočet nemení. Majster a zamestnanec
  nevidia rozpočet, náklady ani ekonomiku, majster číta dokumentáciu. Iná firma nevidí nič, overené aj priamym
  SQL dotazom.
- Všetky zmeny idú do auditného záznamu.

## Databázové tabuľky a funkcie (nové)

- `budgets.budgets`, `budgets.budget_items`, `controlling.cost_entries`, `documents.documents`, `documents.document_versions`
- `budgets.create_budget`, `budgets.approve_budget`, `controlling.project_indicators`,
  `documents.begin_upload`, `documents.finish_upload`, `documents.log_download`
- Integritné triggery: `guard_budget`, `guard_budget_item`, `guard_cost_entry` (mena nákladu = mena projektu),
  `guard_document`, `guard_version`
- Nové oprávnenia: `cost.read.all|assigned`, `cost.write.all|assigned`. Projektový manažér dostal `budget.approve.assigned`.

## API endpointy (nové)

```
GET/POST   /projects/{id}/budgets
GET/PATCH/DELETE /budgets/{id}
POST       /budgets/{id}/approve
POST       /budgets/{id}/items
PATCH/DELETE /budget-items/{id}
POST       /budgets/{id}/import?mode=append|replace
GET        /budgets/{id}/export?format=csv|xlsx
GET/POST   /projects/{id}/costs
PATCH      /costs/{id}
GET        /projects/{id}/indicators
GET        /projects/{id}/documents
POST       /projects/{id}/documents/uploads
POST       /document-versions/{id}/complete
GET        /document-versions/{id}/download
GET/PATCH  /documents/{id}
```

## Testy

- API: 20 testov (13 z etapy 1 a 7 nových), všetky prechádzajú. Ruff bez chýb.
- Web: `tsc`, `eslint` a `next build` prechádzajú. Produkčný server overený: chránené stránky presmerujú na
  prihlásenie a tlačidlo Google sa zobrazí iba pri `AUTH_GOOGLE_ENABLED=true`.

## Čo ešte nie je implementované alebo overené

- Webové obrazovky neboli preklikané s reálnym prihlásením, chýba Supabase projekt. Moduly preto zatiaľ
  nie sú označené ako dokončené, hoci API a databáza sú otestované.
- Nahrávanie dokumentov s reálnym úložiskom (CORS, Supabase S3) neprešlo, v testoch úložisko emuluje moto.
- Úprava položky rozpočtu priamo v tabuľke (API to vie, web zatiaľ ponúka pridanie a odstránenie).
- Limit sumy pri schvaľovaní projektovým manažérom (`budget.approve.assigned` zatiaľ bez limitu).
- Kontrola obsahu súborov (antivírus, overenie typu podľa obsahu) a náhľady dokumentov.
- Napojenie nákladov na faktúry, dochádzku a sklad (moduly MVP 2). Firemný dashboard s maržou.

## Nájdené chyby počas vývoja

- Chýbalo právo `INSERT` na stĺpec `id` pri položkách a nákladoch (API posiela vlastné UUID). Opravené v migrácii.
- Starý server z predchádzajúceho overovania obsadzoval port a zobrazoval starú verziu prihlásenia. Proces bol
  ukončený a overenie zopakované.
