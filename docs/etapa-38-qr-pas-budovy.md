# Etapa 38: QR pas budovy

Po odovzdaní stavby naskenuje majiteľ alebo správca budovy QR kód na kotolni či rozvádzači a bez prihlásenia uvidí
výrobcu, záruku, revízie, návody a fotky zakrytých rozvodov.

## Ako to funguje

1. Na stavbe v záložke **Pas budovy** sa založí pas: názov, adresa, dátum odovzdania, kontakt na servis.
2. Pridajú sa zariadenia a miesta. Každé dostane vlastný QR kód, ďalší kód má celá budova.
3. K zariadeniu sa nahrajú fotky a PDF, alebo sa **prevezmú fotky z denníka** tej istej stavby. Zapisujú sa revízie s ďalším termínom.
4. Štítky sa vytlačia do PDF (hárky A4 alebo termotlačiareň).
5. Tlačidlo **Zverejniť pas** kódy zapne. Dovtedy, a po skrytí pasu, nezobrazia nič.

Menu **Pasy budov** ukazuje všetky budovy a termíny do 60 dní. Denná úloha upozorní v aplikácii 30 dní vopred na revízie
a končiace záruky. Termíny revízií zadáva firma, aplikácia ich zo zákona neodvodzuje.

## Čo vidí ten, kto naskenuje kód

- Iba údaje zariadenia, revízie a súbory označené „Zobraziť po naskenovaní“, názov firmy a kontakt na servis.
- Nikdy nie internú poznámku, investora, ceny, mená používateľov ani ostatné časti aplikácie.
- Kód zariadenia ukáže iba to jedno zariadenie. Kód budovy ukáže zoznam všetkých.
- Fotky sa vydávajú ako zmenšené kópie bez polohy a údajov o telefóne.
- Kód otvorí každý, kto má štítok alebo jeho adresu. Pri strate sa kód dá vymeniť, starý štítok hneď prestane platiť.

## Oprávnenia

| Rola | Vidí | Dopĺňa | Zverejňuje a mení kód |
|---|---|---|---|
| Vlastník | všetky stavby | áno | áno |
| Projektový manažér, stavbyvedúci | pridelené | áno | áno |
| Majster | pridelené | áno | nie |

Súbor, ktorý majster označí ako viditeľný v už zverejnenom pase, sa po naskenovaní zobrazí hneď.

## Technicky

- Migrácia `20261219003800_building_passport.sql`: schéma `passport` (passports, assets, revisions, files, codes) s RLS.
- Verejný prístup má iba cez funkcie `passport.public_view` a `passport.public_file`; rola `anon` nevidí žiadnu tabuľku.
- Verejná adresa: `/pas/{token}`, API `GET /public/passports/{token}`.
- **Migráciu treba spustiť v Supabase pred nasadením kódu**, inak zlyhá aj denná úloha upozornení.
- `ACM_PUBLIC_APP_URL` musí byť adresa ostrej aplikácie pred prvou tlačou štítkov, lebo sa tlačí do QR kódu.

## Čo nie je súčasťou

- Platby a predplatné za službu. Pas sa dá predávať ako služba, fakturuje sa bežnou faktúrou.
- Hlásenie poruchy formulárom. Na stránke je telefón a e-mail na servis.
- Fotky HEIC; treba JPG, PNG alebo WEBP.
