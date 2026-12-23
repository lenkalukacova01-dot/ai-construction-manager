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

### AI asistent

Poskytovateľa AI si vyberá správca firmy v **Nastavenie AI** a môže ho kedykoľvek prepnúť. Bez kľúča beží skúšobný režim
(odpoveď zostaví aplikácia z údajov, bez jazykového modelu). Kľúče sa vkladajú iba ako premenné prostredia API:
`ACM_AI_MISTRAL_API_KEY`, `ACM_AI_GEMINI_API_KEY`, `ACM_AI_GROQ_API_KEY`, `ACM_AI_OPENROUTER_API_KEY`, `ACM_AI_OPENAI_API_KEY`,
pre lokálny model `ACM_AI_OLLAMA_URL`. Externý poskytovateľ sa dá zapnúť iba s potvrdeným súhlasom správcu.

### Denník hlasom

Denný záznam sa dá nadiktovať alebo napísať. Bez AI kľúča prepisuje reč prehliadač (iba slovenčina) a text delia pravidlá; s OpenAI,
Mistral, Groq alebo Gemini prepisuje a delí AI, aj z ukrajinčiny. Podrobnosti: [docs/etapa-35-dennik-hlasom.md](docs/etapa-35-dennik-hlasom.md).

### QR pas budovy

QR kód na zariadení ukáže po odovzdaní stavby výrobcu, záruku, revízie a fotky zakrytých rozvodov bez prihlásenia.
Podrobnosti: [docs/etapa-38-qr-pas-budovy.md](docs/etapa-38-qr-pas-budovy.md).

### Dochádzkový panel

Spoločný Android tablet na stavbe: príchod, odchod, prestávka a presun cez PIN, aj bez signálu. Adresa `/panel`, správa v Dochádzka → Tablety.
Podrobnosti a návod na zamknutie tabletu: [docs/etapa-39-dochadzkovy-panel.md](docs/etapa-39-dochadzkovy-panel.md).

### Spojenie von

Posielanie faktúr, objednávok, pozvánok a denníka (e-mail, SMS, WhatsApp, odkaz), kontakty, „Čaká na mňa“, upozornenia a balík pre účtovníčku.
Podrobnosti a zapnutie firemnej pošty: [docs/etapa-43-spojenie-von.md](docs/etapa-43-spojenie-von.md).

### Exporty

Zoznamy v Exceli, protokoly, zmenový list a harmonogram v PDF, súbor do kalendára, XML pre MRP a záloha údajov firmy.
Podrobnosti: [docs/etapa-44-exporty.md](docs/etapa-44-exporty.md).

### Včasné upozornenia

Meškajúce dodávky, nedostatky a harmonogram, nová verzia výkresu, čerpanie rozpočtu, dlho čakajúce schválenia a ranný súhrn e-mailom.
Podrobnosti: [docs/etapa-45-upozornenia.md](docs/etapa-45-upozornenia.md).

### Posielanie ďalších dokladov

Zmenový list na podpis objednávateľovi, nedostatok subdodávateľovi, report stavby investorovi bez cien, výkaz hodín a oznámenie
o preložení pracovníkovi. Podrobnosti: [docs/etapa-46-posielanie.md](docs/etapa-46-posielanie.md).

### Prepojenia medzi časťami aplikácie

Návrh nákupu na objednávku, kontrola objednávky, dodávky a faktúry, zmenový list do harmonogramu
a fakturácie, úhrady z bankového výpisu, neprítomnosti v harmonograme a odber kalendára.
Podrobnosti: [docs/etapa-47-prepojenia.md](docs/etapa-47-prepojenia.md).

### Odovzdanie stavby

Pas budovy, dokumenty a protokoly v jednom ZIP s kontrolou, čo pred odovzdaním chýba.
Podrobnosti: [docs/etapa-48-odovzdanie.md](docs/etapa-48-odovzdanie.md).

### AI čítanie PDF

V detaile dokumentu (PDF) tlačidlá „Prečítať technické údaje“ a „Prečítať faktúru“. Text sa číta po stranách (pypdf),
pravidlá vyťažia profesiu, technické parametre a hlavičku faktúry; pri skutočnom poskytovateľovi ich doplní jazykový model.
Naskenované PDF bez textu prečíta iba poskytovateľ s podporou obrázkov (Gemini, OpenAI, Mistral). Každý údaj je návrh
so stranou, úryvkom a spoľahlivosťou; faktúra v systéme vznikne iba z potvrdených údajov, ako návrh.

### E-mailové upozornenia

Upozornenia (žiadosti o neprítomnosť a rozhodnutia, objednávky na schválenie, končiace doklady) sa zapisujú
do fronty v databáze. Odosiela ich plánovaná úloha cez SMTP:

1. U poskytovateľa e-mailov (napr. Brevo, Mailgun, Amazon SES) overiť doménu odosielateľa a získať SMTP údaje.
2. Do API nastaviť `ACM_SMTP_HOST`, `ACM_SMTP_PORT`, `ACM_SMTP_USERNAME`, `ACM_SMTP_PASSWORD`, `ACM_SMTP_FROM`
   a náhodný `ACM_CRON_SECRET` (pozri `apps/api/.env.example`).
3. Naplánovať volanie `GET /api/v1/internal/notifications/run` s hlavičkou `Authorization: Bearer <ACM_CRON_SECRET>`,
   napr. každých 15 minút (Vercel Cron, GitHub Actions alebo cron na serveri).

Bez nastavenia SMTP e-maily čakajú vo fronte a úloha vráti 503; nič sa neodošle inou cestou. Neúspešné odoslanie
sa skúsi znova s rastúcim odstupom (najviac 5 pokusov). Každý používateľ si upozornenia nastaví v menu
vpravo hore → Moje upozornenia.

### Čítanie textu dokumentov na pozadí, OCR a DWG

- Naplánovať aj `GET /api/v1/internal/documents/text-index/run` (rovnaká hlavička s `ACM_CRON_SECRET`), napr. každých
  5–15 minút. Prečíta text nových dokumentov vo firmách, ktoré to nevypli (Nastavenia → Organizácia).
- OCR skenov na serveri: nainštalovať Tesseract so slovenčinou (`apt install tesseract-ocr tesseract-ocr-slk tesseract-ocr-ces`).
  Bez neho (napr. na Verceli) sa skeny dajú rozpoznať iba cez AI s obrázkami, ak to firma povolí.
- DWG: nainštalovať `dwg2dxf` (LibreDWG) alebo ODAFileConverter a nastaviť cestu v `ACM_DWG_CONVERTER`.

## Nasadenie na Vercel

> Presun na vlastný server (napr. Oracle Cloud Always Free) bez zmeny kódu: pozri [docs/nasadenie.md](docs/nasadenie.md)
> a `deploy/` (docker compose s HTTPS, plánovačom a kontrolou nastavenia).

Web (Next.js) aj API (FastAPI) sa nasadzujú ako **jeden Vercel projekt** cez Vercel Services
(funkcia je zatiaľ v Beta verzii). Konfigurácia je v `vercel.json`:

- región funkcií `fra1` (Frankfurt), blízko databázy Supabase v EÚ;
- verejne je dostupný iba web. API je súkromná služba a web ho volá zo servera cez väzbu (binding), ktorá do
  premennej `API_URL` automaticky dosadí adresu API. API tak nie je vystavené do internetu;
- obe služby sa nasadzujú spolu, takže verzia webu a API je vždy zhodná (aj pri náhľadoch a návrate na
  predchádzajúcu verziu).

Postup:

1. Na vercel.com: Add New → Project → importovať GitHub repozitár `ai-construction-manager`. Root Directory
   nechať prázdny (koreň repozitára), Vercel načíta `vercel.json`.
2. Settings → Environment Variables (Production aj Preview):

   | Premenná | Služba | Hodnota |
   | --- | --- | --- |
   | `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | web | Supabase → Project Settings → API |
   | `NEXT_PUBLIC_SITE_URL` | web | adresa aplikácie, napr. `https://acm.vercel.app` |
   | `AUTH_GOOGLE_ENABLED` | web | `false`, kým nie je nastavený Google |
   | `ACM_ENV` | api | `production` |
   | `ACM_DATABASE_URL` | api | Supabase → Connect → **Transaction pooler** (port 6543) |
   | `ACM_DB_DISABLE_PREPARE` | api | `true` (nutné pre transakčný pooler) |
   | `ACM_SUPABASE_JWKS_URL`, `ACM_JWT_ISSUER` | api | pozri `apps/api/.env.example` |
   | `ACM_PUBLIC_APP_URL` | api | rovnaká adresa ako `NEXT_PUBLIC_SITE_URL` |
   | `ACM_S3_*` | api | úložisko dokumentov (pozri vyššie) |
   | `ACM_CRON_SECRET` | api | náhodný kľúč plánovaných úloh |
   | `CRON_SECRET` | web | **rovnaká** hodnota ako `ACM_CRON_SECRET` (Vercel Cron ju posiela sám) |
   | `ACM_VAPID_PUBLIC_KEY`, `ACM_VAPID_PRIVATE_KEY`, `ACM_VAPID_SUBJECT` | api | push notifikácie (voliteľné); kľúče vytvorí `uv run python -m app.push` |

   `API_URL` nenastavujte, dosadí ho Vercel. Tajné hodnoty sa nikdy nedávajú do repozitára.
3. Deploy. Každý ďalší push do `main` nasadí produkciu, každý PR dostane vlastný náhľad.

Obmedzenia Vercel Functions, s ktorými aplikácia počíta:

- telo požiadavky má najviac 4,5 MB, preto má import rozpočtu limit 4 MB;
- dokumenty (do 100 MB) idú z prehliadača priamo do úložiska cez podpísanú URL, nie cez Vercel.

Lokálne sa dá celý projekt spustiť aj príkazom `vercel dev`.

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
