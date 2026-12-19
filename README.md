# AI Construction Manager

**Intelligent Construction ERP & Project Management System** – cloudová platforma na riadenie stavebnej spoločnosti, stavieb, zamestnancov a ekonomiky.

Schválený návrh architektúry, databázy, bezpečnosti, rolí a UI je v dokumente
[AI Construction Manager – architektúra a návrh](https://claude.ai/artifact/RiKX17tAg9TMkhy2Ce82za).

## Štruktúra

| Cesta | Obsah |
| --- | --- |
| `supabase/migrations/` | SQL migrácie (PostgreSQL / Supabase): tabuľky, RLS, audit, roly |
| `supabase/tests/` | lokálna náhrada objektov Supabase (`auth.uid()`, roly) pre testy proti čistému PostgreSQL |
| `apps/api/` | FastAPI backend (Python 3.12+) |
| `apps/web/` | Next.js frontend (App Router, TypeScript, Tailwind, Supabase Auth) |
| `docs/` | správy z vývojových etáp |

## Lokálny vývoj

```bash
# databáza s migráciami
docker compose up -d db

# API
cd apps/api
cp .env.example .env        # doplňte Supabase údaje
uv sync
uv run uvicorn app.main:app --reload
# dokumentácia API: http://localhost:8000/api/docs

# web
cd apps/web
cp .env.example .env.local  # Supabase URL a publishable key, adresa API
npm install
npm run dev                  # http://localhost:3000
```

### Nastavenie Supabase Auth

Minimálne nastavenie (stačí na spustenie): Supabase projekt v regióne EU (Frankfurt) a prihlasovanie e-mailom.

1. Authentication → Providers: zapnúť **Email** (s overením e-mailu).
2. Authentication → URL Configuration: Site URL = adresa webu, Redirect URLs = `<web>/auth/callback`.
3. Migrácie zo `supabase/migrations` aplikovať cez `supabase db push`.

Google prihlásenie (voliteľné, kedykoľvek neskôr):

1. V Google Cloud Console vytvoriť OAuth klienta typu „Web application“ s Authorized redirect URI
   `https://<project-ref>.supabase.co/auth/v1/callback`.
2. V Supabase Authentication → Providers → Google vložiť Client ID a Secret.
3. Vo webe nastaviť `AUTH_GOOGLE_ENABLED=true`, inak sa tlačidlo „Prihlásiť sa cez Google“ nezobrazuje.

### Úložisko dokumentov

Dokumenty sa ukladajú do S3-kompatibilného úložiska. Najjednoduchšie je Supabase Storage:

1. Storage → nový **súkromný** bucket, napr. `documents`.
2. Storage → S3 Connection: zapnúť S3 protokol, vytvoriť prístupový kľúč a do API nastaviť
   `ACM_S3_BUCKET`, `ACM_S3_ENDPOINT_URL`, `ACM_S3_REGION`, `ACM_S3_ACCESS_KEY_ID`, `ACM_S3_SECRET_ACCESS_KEY`,
   `ACM_S3_FORCE_PATH_STYLE=true` (pozri `apps/api/.env.example`).
3. Prehliadač nahráva súbor priamo na krátkodobú podpísanú URL, preto musí úložisko povoliť CORS pre `PUT`
   z adresy webu (pri AWS S3 nastavenie CORS bucketu).

Bez nastavenia úložiska API pri dokumentoch vráti 503 a nič sa neukladá inde.

## Testy

Testy vytvoria dočasnú databázu, aplikujú všetky migrácie a overia kritické procesy
(registrácia, pozvánky, roly, izolácia firiem, audit, rozpočet, náklady, ekonomické ukazovatele, dokumenty).
Úložisko dokumentov v testoch emuluje knižnica moto, takže testy nepotrebujú sieť.

```bash
cd apps/api
ACM_TEST_ADMIN_DSN=postgresql://postgres:postgres@localhost:5432/postgres uv run pytest -q
```

## Bezpečnostné zásady

- Každá tabuľka s `organization_id` má Row Level Security; backend pristupuje ako rola `authenticated`, takže RLS platí aj pre API.
- Tajomstvá (Supabase, OpenAI, Google) iba v premenných prostredia, nikdy v repozitári.
- Auditný záznam je append-only a chránený triggerom.
