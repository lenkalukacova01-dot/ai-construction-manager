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
| `apps/web/` | Next.js frontend (pripravuje sa) |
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
```

## Testy

Testy vytvoria dočasnú databázu, aplikujú všetky migrácie a overia kritické procesy
(registrácia, pozvánky, roly, izolácia firiem, audit).

```bash
cd apps/api
ACM_TEST_ADMIN_DSN=postgresql://postgres:postgres@localhost:5432/postgres uv run pytest -q
```

## Bezpečnostné zásady

- Každá tabuľka s `organization_id` má Row Level Security; backend pristupuje ako rola `authenticated`, takže RLS platí aj pre API.
- Tajomstvá (Supabase, OpenAI, Google) iba v premenných prostredia, nikdy v repozitári.
- Auditný záznam je append-only a chránený triggerom.
