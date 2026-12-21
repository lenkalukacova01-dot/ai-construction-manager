# Etapa 25 – Dvojfaktorové prihlásenie, prihlásené zariadenia, GDPR

Stav: **funkčné testy API prešli (84/84), web sa zostaví bez chýb.** Webové obrazovky 2FA neboli vyskúšané naživo, lebo lokálne nebeží skutočné Supabase Auth (pozri „Čo nefunguje / neoverené“).

## Čo vzniklo

### Dvojfaktorové prihlásenie (2FA, TOTP)
- **Zabezpečenie účtu** (`/settings/security`, v menu pod menom používateľa): pridanie autentifikačnej aplikácie cez QR kód alebo ručný kľúč, overenie prvým kódom, záložné zariadenie, odstránenie zariadenia.
- **Druhý krok prihlásenia** (`/mfa`): po zadaní hesla si aplikácia vypýta 6-miestny kód. Ak firma 2FA vyžaduje a používateľ ho ešte nemá, nastaví si ho priamo tu.
- **Povinné 2FA pre celú firmu** (Nastavenia firmy → Zabezpečenie a uchovávanie údajov): prepínač, prehľad, kto 2FA má a kto nie.
- **Vynútenie v databáze, nie iba v aplikácii:** funkcia `core.auth_org_ids()`, na ktorej stojí RLS všetkých tabuliek, pustí k údajom firmy iba reláciu overenú druhým faktorom (`aal2`), ak
  - firma 2FA vyžaduje, alebo
  - používateľ má 2FA sám zapnuté (inak by sa dalo so samotným heslom obísť cez priame volanie API).
- Správca nemôže zapnúť povinné 2FA, kým sa sám neoverí 2FA (ochrana pred zamknutím sa). Zapnutie aj vypnutie sa zapíše do bezpečnostných udalostí.

### Prihlásené zariadenia
- Zoznam relácií (prehliadač, systém, IP, posledná aktivita, či ide o toto zariadenie a či je overené 2FA).
- Odhlásenie iného zariadenia; aktuálne zariadenie a cudzie relácie zrušiť nejde. Zapisuje sa do bezpečnostných udalostí.

### GDPR
- **Export mojich údajov** (JSON): účet, profil, členstvá, nastavenia upozornení, upozornenia, zamestnanecké záznamy, dochádzka, dovolenky, odoslané správy, konverzácie s AI, bezpečnostné udalosti, moje zmeny v audite. Stiahnutie sa zaznamená.
- **Lehoty uchovávania** (nastaviteľné správcom): audit 24–120 mesiacov (predvolene 60), konverzácie s AI 1–60 mesiacov (predvolene 12).
- **Automatické mazanie** `core.run_retention()` (spúšťa ho existujúci nočný beh upozornení): odoslané e-maily a neplatné zdieľané odkazy po 90 dňoch, staré upozornenia, AI konverzácie podľa lehoty, bezpečnostné udalosti po 24 mesiacoch, audit podľa lehoty.
- Audit a bezpečnostné udalosti zostávajú nemenné. Zmazať ich môže iba údržbová funkcia, a aj tá iba záznamy staršie ako 24 mesiacov.

## Databáza
- Migrácia `20261219002400_security_gdpr.sql`.
- Nové stĺpce `core.organization_settings`: `audit_retention_months`, `ai_history_months`. Využíva sa existujúci `mfa_required_for_all`.
- Funkcie:
  - `core.auth_aal2()`, `core.auth_mfa_needed()`, upravená `core.auth_org_ids()`, `core.my_mfa_blocked_orgs()`;
  - `core.guard_org_security()` (trigger);
  - `core.my_sessions()`, `core.revoke_session()`, `core.members_mfa()`;
  - upravená `core.forbid_change()`;
  - `core.run_retention()` (iba service_role), `core.export_my_data()`.

## API
| Metóda | Cesta | Popis |
|---|---|---|
| GET | `/me/sessions` | moje prihlásené zariadenia |
| DELETE | `/me/sessions/{id}` | odhlásiť iné zariadenie |
| GET | `/me/data-export` | export mojich osobných údajov (JSON príloha) |
| GET | `/organizations/{id}/security` | 2FA a lehoty firmy, stav 2FA členov (pre `users.read`) |
| PATCH | `/organizations/{id}/security` | zmena (oprávnenie `org.settings.manage`) |

`GET /me` vracia pri každej firme `mfa_blocked`: web podľa neho presmeruje na `/mfa`.

## Bezpečnosť
- 2FA rieši Supabase Auth; aplikácia neukladá tajné kľúče ani heslá.
- Vynútenie je v RLS, takže platí pre web, API aj AI asistenta.
- Presmerovanie v `proxy.ts` slúži iba na navigáciu, ochranu zabezpečuje databáza.
- Export údajov obsahuje iba údaje prihláseného používateľa.

## Testy
`apps/api/tests/test_security_gdpr.py` (4 testy). Overujú:
- že povinné 2FA vynúti databáza;
- že správca bez 2FA ho nezapne a majster nastavenia nezmení;
- osobné 2FA;
- zariadenia;
- export;
- mazanie podľa lehôt (vrátane toho, že mladší audit sa nezmaže).

Celá sada: **84 testov prešlo**. Web: `tsc`, `eslint` aj `next build` bez chýb.

## Čo nefunguje / neoverené
1. **Neoverené na skutočnom Supabase.** Lokálne sú `auth.sessions` a `auth.mfa_factors` iba náhradné tabuľky. Na reálnom projekte treba overiť:
   - či rola `postgres` (vlastník funkcií) smie čítať a mazať `auth.sessions` a čítať `auth.mfa_factors`;
   - či JWT obsahuje `session_id` a `aal`.
2. **Obrazovky 2FA neboli vyskúšané naživo** (QR kód, overenie kódu, `/mfa`). Treba ich otestovať po pripojení Supabase projektu a zapnutí TOTP v Auth → MFA.
3. **Odhlásenie zariadenia:** zariadenie už nezíska nový token, ale aktuálny prístupový token platí do vypršania (štandardne 1 hodina).
4. **Strata telefónu:** záložné kódy sú v Supabase zatiaľ experimentálne, preto nie sú zapojené. Odporúča sa pridať záložné zariadenie. Inak 2FA zruší administrátor v Supabase.
5. Zákonné lehoty uchovávania (účtovníctvo, BOZP) aplikácia nepotvrdzuje, treba ich overiť s účtovníkom alebo právnikom.
