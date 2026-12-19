# Etapa 1 – základ projektu a jadro databázy (MVP 1, kroky 1–2)

Dátum: 19. 12. 2026

## Čo bolo vytvorené

- Monorepo: `supabase/migrations`, `apps/api`, CI (GitHub Actions), `docker-compose.yml` pre lokálnu databázu.
- Jadro databázy: organizácie, používatelia, roly, oprávnenia, výnimky z oprávnení, priradenia k projektom, pozvánky, audit, bezpečnostné udalosti, základ registra projektov.
- FastAPI backend s overením JWT zo Supabase Auth (JWKS alebo HS256), RLS kontextom pre každú požiadavku a zrozumiteľnými chybovými hláseniami v slovenčine.

## Čo je plne funkčné (overené testami)

- Registrácia stavebnej spoločnosti s validáciou IČO (kontrolná číslica), DIČ, IČ DPH, IBAN (modulo 97); prvý používateľ sa stáva vlastníkom.
- Pozvánky e-mailom s jednorazovým tokenom (v DB iba hash), kontrola zhody e-mailu, platnosť 7 dní.
- Roly a oprávnenia podľa schválenej matice (9 systémových rolí, 31 oprávnení), individuálne výnimky grant/deny.
- Register projektov s 11 stavmi, históriou stavov, automatickým priradením autora a vedúcich osôb.
- Zablokovanie používateľa s povinným dôvodom, okamžitá strata prístupu.
- Ochrana pred súbežnou úpravou (verzia záznamu).

## Čo ešte nie je implementované

- Frontend (Next.js) – ďalší krok.
- Odosielanie e-mailov s pozvánkou (API zatiaľ vracia odkaz na prijatie).
- Napojenie na reálny Supabase projekt a Google OAuth (čaká na prístupové údaje).
- MFA vynútenie podľa roly (kontrola `aal` v JWT), správa relácií v UI.
- Dokumentácia, rozpočet, controlling, dashboard (MVP 1, kroky 4–6).

## Databázové tabuľky

`core.users`, `core.user_profiles`, `core.organizations`, `core.organization_settings`, `core.permissions`, `core.roles`,
`core.role_permissions`, `core.user_roles`, `core.user_permission_overrides`, `core.user_project_assignments`,
`core.invitations`, `core.audit_logs`, `core.security_events`, `projects.projects`, `projects.project_status_history`.

## API endpointy (`/api/v1`)

| Metóda | Cesta | Účel |
| --- | --- | --- |
| GET | `/me` | prihlásený používateľ, firmy, roly, oprávnenia |
| POST | `/me/security-events/logout-all` | záznam odhlásenia zo všetkých zariadení |
| POST | `/organizations` | registrácia firmy |
| GET, PATCH | `/organizations/{id}` | údaje firmy |
| GET | `/organizations/{id}/roles` | dostupné roly |
| GET | `/organizations/{id}/members` | používatelia firmy |
| PATCH | `/organizations/{id}/members/{membership_id}` | zmena roly, zablokovanie, odobratie |
| POST, GET | `/organizations/{id}/invitations` | pozvánky |
| POST | `/organizations/{id}/invitations/{id}/revoke` | zrušenie pozvánky |
| POST | `/invitations/accept` | prijatie pozvánky |
| GET, POST | `/organizations/{id}/projects` | register projektov |
| GET, PATCH | `/projects/{id}` | detail a úprava projektu |
| GET, POST | `/projects/{id}/members` | tím stavby |
| GET | `/organizations/{id}/audit-logs` | auditný záznam |
| GET | `/api/health` | stav služby |

## Bezpečnostné opatrenia

- RLS na všetkých tabuľkách jadra; API sa prepína na rolu `authenticated` s JWT nárokmi, takže chyba v API neobíde izoláciu.
- Oprávnenia sa vyhodnocujú v databáze (`core.has_permission`, `core.has_project_permission`) aj v API.
- Rolu vlastníka môže prideliť iba vlastník; firma nemôže prísť o posledného vlastníka.
- Zmluvnú cenu projektu mení iba osoba s oprávnením schvaľovať rozpočet.
- Audit so starou a novou hodnotou v tej istej transakcii, nemenný aj pre vlastníka databázy (trigger).
- Záznam nemožno presunúť do inej organizácie; kompozitné cudzie kľúče `(organization_id, project_id)`.
- Bezpečnostné HTTP hlavičky, `Cache-Control: no-store`, ID požiadavky v audite.

## Vykonané testy

13 automatických testov (`apps/api/tests/test_core_flows.py`), všetky prešli proti PostgreSQL 16:
registrácia a validácia, duplicitné IČO, neplatný a expirovaný token, pozvánky a cudzí e-mail, jednorazovosť tokenu,
pridelenie vlastníka iba vlastníkom, izolácia dvoch firiem (API aj priamy SQL pod identitou inej firmy),
matica rolí na stavbách (stavbyvedúci, zamestnanec, účtovník, projektový manažér), zablokovanie používateľa,
posledný vlastník, konflikt súbežnej úpravy, validácia dátumov a duplicitné číslo projektu, audit a jeho nemennosť.
Ruff lint bez chýb.

## Identifikované chyby

- Počas testov sa našla jedna chyba v samotnom teste (príliš krátky názov projektu spôsobil validačnú chybu namiesto kontroly oprávnení); opravené.
- Známe obmedzenie: `audit_logs` zatiaľ nie je rozdelená na mesačné partície, doplní sa pred produkciou.
