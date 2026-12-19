# Etapa 2 – webové rozhranie MVP 1

Dátum: 19. 12. 2026

## Čo bolo vytvorené

Next.js 16 aplikácia v `apps/web` (App Router, TypeScript, Tailwind CSS 4, Supabase Auth cez `@supabase/ssr`).

| Obrazovka | Cesta | Funkcia |
| --- | --- | --- |
| Prihlásenie | `/login` | Google (OAuth 2.0 / OIDC s PKCE), e-mail a heslo |
| Nový účet | `/signup` | registrácia e-mailom s overením adresy, heslo min. 12 znakov |
| Obnova hesla | `/reset-password`, `/update-password` | odkaz e-mailom, po zmene sa zrušia ostatné relácie |
| Návrat z prihlásenia | `/auth/callback` | výmena kódu za reláciu, ochrana pred open redirect |
| Registrácia firmy | `/onboarding` | údaje spoločnosti, prvý používateľ = vlastník |
| Pozvánka | `/invite/{token}` | prijatie pozvánky prihláseným účtom so zhodným e-mailom |
| Dashboard | `/dashboard` | aktívne stavby, rozpracované zákazky, zmluvná hodnota (iba s prístupom k cenám), používatelia, projekty podľa stavu |
| Projekty | `/projects`, `/projects/new`, `/projects/{id}` | register s filtrom a hľadaním, vytvorenie, úprava, tím stavby |
| Používatelia | `/settings/users` | členovia, zmena roly, zablokovanie s dôvodom, pozvánky, zrušenie pozvánky |
| Nastavenia firmy | `/settings/organization` | úprava údajov firmy (IČO je nemenné) |
| Audit | `/audit` | auditný záznam so starou a novou hodnotou |

Rozloženie: ľavé menu (na mobile spodná lišta), horná lišta s prepínačom firmy a profilom,
odhlásenie aj odhlásenie zo všetkých zariadení. PWA manifest a ikona.

## Čo je plne funkčné

- Build, typová kontrola a lint prechádzajú; produkčný server overený: neprihlásený používateľ je presmerovaný na prihlásenie, bezpečnostné hlavičky sú nastavené.
- Všetky formuláre volajú skutočné API endpointy z etapy 1; chyby z API sa zobrazujú pri poliach v slovenčine.
- Menu zobrazuje iba implementované moduly, na ktoré má používateľ oprávnenie.

## Čo ešte nie je implementované / overené

- Celý tok s reálnym Supabase projektom a Google OAuth nebol spustený – čaká na prístupové údaje. Do tej doby nie je modul označený ako dokončený.
- Odosielanie e-mailov s pozvánkou (zatiaľ sa zobrazí odkaz na skopírovanie).
- Notifikačné centrum, MFA nastavenie v profile, správa aktívnych relácií so zoznamom zariadení.
- Offline režim PWA (service worker) – príde s modulom dochádzky.
- Moduly dokumentácia, rozpočet, controlling (MVP 1, kroky 4–6).

## Zmeny v API a databáze

- Zmluvná cena projektu sa v API vracia iba používateľom s oprávnením čítať rozpočet stavby (zamestnanec, majster ani subdodávateľ ju nevidia). Pokryté testom.

## Bezpečnostné opatrenia

- Prístupový token sa posiela do API iba zo servera Next.js; prehliadač nevolá API priamo.
- Proxy obnovuje reláciu pri každej navigácii a chráni všetky neverejné stránky.
- Presmerovania po prihlásení povolené iba na relatívne cesty v aplikácii.
- Obnova hesla neprezrádza, či účet existuje.
- Hlavičky: X-Frame-Options DENY, HSTS, nosniff, Referrer-Policy, Permissions-Policy.
- Aktívna firma v HttpOnly cookie, na serveri vždy overená proti členstvám používateľa.

## Vykonané testy

- API: 13/13 testov prešlo (vrátane nového overenia skrytia zmluvnej ceny).
- Web: `tsc --noEmit`, `eslint`, `next build` bez chýb; smoke test produkčného servera (presmerovanie, prihlasovacia stránka, manifest, hlavičky).

## Identifikované chyby

- Pri prvom builde chýbalo napojenie Tailwind loadera (štýly by sa nenačítali); opravené v `next.config.ts`.
- Zamestnanec dostával z API zmluvnú cenu projektu; opravené v API a pokryté testom.
