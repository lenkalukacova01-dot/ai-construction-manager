# Etapa 7 – stavebný denník: fotky, export do PDF a zdieľanie

Dátum: 19. 12. 2026

## Čo bolo vytvorené

### Fotky k denným záznamom

- K zápisu sa dá nahrať naraz aj viac fotiek s popisom, aj z mobilu. Povolené sú JPEG a PNG do 15 MB,
  najviac 30 fotiek na záznam.
- Fotky sa nahrávajú priamo do úložiska cez krátkodobý podpísaný odkaz, ktorý je viazaný na typ aj veľkosť
  súboru.
- Server po nahratí overí veľkosť aj skutočný obsah súboru podľa jeho prvých bajtov. Súbor, ktorý len predstiera
  obrázok, sa odmietne a označí ako neúspešný.
- Nahratá fotka sa už nedá upraviť. Zmazať sa dá iba fotka pri nepodpísanom zázname.
- K podpísanému záznamu sa dajú fotky ešte doplniť. V aplikácii aj v PDF sú označené „pridané po podpise“ a
  nedajú sa zmazať.
- Náhľady sa zobrazujú cez odkazy platné 5 minút. Fotky nie sú nikde verejne prístupné.

### Export do PDF

- Na záložke Denník sa dá stiahnuť PDF za zvolené obdobie, voliteľne iba s podpísanými záznamami.
- PDF obsahuje:
  - hlavičku stavby: zhotoviteľ s IČO, objednávateľ, miesto, obdobie;
  - celé denné záznamy;
  - kto záznam zapísal a kto a kedy ho podpísal;
  - doplnky s autorom a časom;
  - fotky v mriežke (najviac 12 na záznam, ostatné sú uvedené počtom);
  - číslovanie strán a dátum vygenerovania.
- Nepodpísané záznamy sú v PDF výrazne označené ako „NEPODPÍSANÝ NÁVRH“.
- Písmo DejaVu je súčasťou aplikácie, takže slovenská diakritika funguje aj na serveri bez systémových písiem.
  Licencia písma je priložená.

### Zdieľanie

- Stavbyvedúci, projektový manažér alebo vlastník vytvorí odkaz pre konkrétneho príjemcu, napríklad technický
  dozor investora alebo objednávateľa.
- Pri vytváraní sa nastaví obdobie, fotky áno alebo nie a platnosť 7, 30 alebo 90 dní.
- Kto má odkaz, stiahne si PDF bez prihlásenia. Odkaz sprístupní **iba podpísané záznamy** a v PDF je uvedené,
  pre koho bol zdieľaný.
- Odkaz sa zobrazí iba raz pri vytvorení. V databáze je uložený len jeho odtlačok SHA-256, takže ani správca
  databázy ho nevie spätne zistiť.
- Každé otvorenie sa počíta, s časom posledného otvorenia. Odkaz sa dá kedykoľvek zrušiť a prestane fungovať
  okamžite.
- Zrušený, expirovaný aj neexistujúci odkaz vracia rovnakú správu, takže sa nedá rozlíšiť, ktorý odkaz
  existoval.
- Verejná stránka posiela hlavičky `noindex`, `no-referrer` a `no-store`.

## Bezpečnosť a dátová integrita

- Fotky a zdieľanie majú vlastné tabuľky so zapnutým RLS: `diary.photos` a `diary.share_links`.
- Stĺpec `token_hash` nie je čitateľný pre nikoho z aplikácie.
- Verejný prístup ide cez rolu `anon`. Tá nemá prístup k žiadnej tabuľke, iba k funkcii
  `diary.shared_export(token)`, ktorá overí platnosť a vráti iba podpísané záznamy.
- Interná funkcia na podklady pre PDF nie je spustiteľná pre `anon` ani pre `authenticated`. Volajú ju iba
  funkcie, ktoré overia oprávnenie alebo token.
- Nové oprávnenie `diary.share.assigned|all`. Majster ani robotník zdieľať nemôžu.
- Všetky zmeny (nahratie a zmazanie fotiek, vytvorenie a zrušenie odkazu, každé otvorenie) sú v audit logu.

## Databáza a API

- Migrácia: `supabase/migrations/20261219000900_diary_photos_sharing.sql`.
- Funkcie:
  - fotky: `diary.begin_photo`, `diary.finish_photo`;
  - zdieľanie: `diary.create_share`, `diary.revoke_share`, `diary.shared_export`;
  - export: `diary.export_data`.

| Metóda a cesta | Účel |
|---|---|
| `POST /diary/{id}/photos/uploads`, `POST /diary-photos/{id}/complete`, `DELETE /diary-photos/{id}` | nahratie, overenie a zmazanie fotky |
| `GET /projects/{id}/diary/export.pdf` | export do PDF |
| `GET/POST /projects/{id}/diary/shares`, `POST /diary-shares/{id}/revoke` | zdieľacie odkazy |
| `GET /public/diary-shares/{token}/pdf` | verejné PDF cez odkaz (bez prihlásenia) |

- Web:
  - `/projects/{id}/diary/export` preposiela PDF a token používateľa zostáva na serveri;
  - verejný odkaz `/share/diary/{token}` je jediná nová cesta, ktorá nevyžaduje prihlásenie.

## Testy

Nový test je v `apps/api/tests/test_diary_media.py`, úložisko emuluje moto. **V tejto vetve prechádza 25 z 25
testov** a ruff je čistý. Web prešiel kontrolou typov, ESLint aj produkčným buildom.

- **Fotky:**
  - platná fotka sa prijme;
  - odmietne sa HTML vydávané za JPEG, nesprávna ohlásená veľkosť, GIF aj súbor nad 15 MB;
  - robotník bez práva na denník fotku nenahrá.
- **Mazanie a nemennosť fotiek:**
  - fotka nepodpísaného záznamu sa dá zmazať;
  - po podpise fotku nezmaže ani vlastník;
  - fotka pridaná po podpise je označená;
  - zmena fotky priamo v databáze zlyhá.
- **Interné PDF:**
  - obsahuje diakritiku, hlavičku stavby, dátum, kontroly, počasie, označenie návrhu aj označenie fotky
    pridanej po podpise;
  - voľba „iba podpísané“ vynechá návrh;
  - robotník PDF nestiahne.
- **Vytvorenie odkazu:**
  - majster odkaz nevytvorí;
  - platnosť nad 90 dní sa odmietne;
  - token má 64 znakov, v zozname odkazov sa neobjaví a v databáze je iba odtlačok;
  - stĺpec s odtlačkom nie je čitateľný.
- **Verejný odkaz:**
  - PDF obsahuje príjemcu a iba podpísané záznamy;
  - otvorenie sa započíta;
  - zlý token vráti 410, nesprávny formát 422;
  - rola `anon` nevidí tabuľky.
- **Zrušenie a izolácia:**
  - zrušený aj expirovaný odkaz vráti 410;
  - iná firma odkaz nezruší ani nevytvorí.

PDF som vizuálne skontrolovala na ukážkovom denníku: hlavička, podpis, doplnok, mriežka fotiek, päta so
stránkovaním a príjemcom.

## Čo nie je implementované

- Elektronický podpis PDF (kvalifikovaný alebo aspoň s pečaťou). Podpis v aplikácii je auditovaný, ale PDF
  samotné nie je kryptograficky podpísané.
- Odoslanie odkazu e-mailom priamo z aplikácie. Odkaz sa zatiaľ skopíruje a pošle ručne.
- Formát HEIC z iPhonu. Prehliadač ho pri výbere obvykle prevedie na JPEG; ak nie, súbor sa odmietne.
- Kontrola súborov antivírusom.
- Pri veľmi dlhom období s veľa fotkami môže generovanie PDF trvať dlhšie (fotky sa sťahujú zo úložiska).
