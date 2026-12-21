# Etapa 30 – Prenositeľné nasadenie (Vercel + Supabase teraz, vlastný server neskôr)

Stav: **funkčné testy API prešli (95/95), web sa zostaví bez chýb** (`tsc`, `eslint`, `next build`). Oba kontajnery boli lokálne **zostavené a spustené** a celá zostava `deploy/docker-compose.yml` bežala.

Návod pre používateľa: [nasadenie.md](nasadenie.md).

## Čo vzniklo
- **`apps/api/Dockerfile`** – API (Ubuntu 24.04, Python 3.12). Obsahuje:
  - Tesseract so slovenčinou a češtinou;
  - voliteľne LibreDWG (`--build-arg WITH_LIBREDWG=1`);
  - beh pod neprivilegovaným používateľom a kontrolu zdravia;
  - podporu ARM64 (Oracle Ampere) aj x86.
- **`apps/web/Dockerfile`** – Next.js ako samostatný Node.js server (`output: "standalone"` sa zapne iba pri `NEXT_OUTPUT=standalone`, takže Vercel sa nemení).
- **`/api/cron/[job]`** vo webe – plánované úlohy (`notifications`, `text-index`) pre Vercel Cron. Na Verceli je API súkromné, takže pôvodná adresa z README zvonku nefungovala, čo je teraz opravené.
  - Kľúč `CRON_SECRET` sa porovnáva v konštantnom čase.
  - Povolené sú iba dve úlohy.
  - Prihlasovací proxy túto adresu nepresmeruje na prihlásenie.
- **`vercel.json` → `crons`** – raz denne, čo zodpovedá limitu bezplatného plánu.
- **`deploy/`** – spustenie na jednom serveri:
  - `docker-compose.yml`: Caddy s automatickým HTTPS, web, API (iba interná sieť, súborový systém iba na čítanie, `no-new-privileges`) a plánovač;
  - `Caddyfile` blokuje zvonku interné úlohy a kontrolu nastavenia;
  - `scheduler.sh` je plánovač bez cronu a bez Vercelu;
  - `.env.example` obsahuje všetky premenné.
- **`GET /api/health/ready`** (vyžaduje kľúč plánovaných úloh) – kontrola nastavenia po nasadení alebo presune. Overí:
  - databázu a **verziu schémy**;
  - úložisko S3 (vedro je dostupné);
  - nastavenie overovania prihlásenia a adresu aplikácie (HTTPS v produkcii);
  - SMTP, Tesseract, prevod DWG a AI kľúče.

  Vracia iba áno/nie a správy, žiadne tajné hodnoty.
- **Migrácia `20261219002900_schema_version.sql`** – tabuľka `core.schema_version`, aby sa po presune dalo overiť, že sú použité všetky migrácie.
- **`docs/nasadenie.md`** – tri varianty:
  - A: Vercel + Supabase;
  - B: vlastný server + Supabase cloud (bez presunu údajov);
  - C: všetko vrátane Supabase na vlastnom serveri.

  Obsahuje aj aktuálne limity Oracle Always Free a riziko odobratia nečinného servera.

## Overenie
- `docker build` API aj webu prebehol úspešne. V kontajneri API: Tesseract je dostupný, beží ako používateľ `app` (uid 10001) a `/api/health` vracia `ok`.
- Celá zostava `docker compose up` (s lokálnou databázou) bežala:
  - API a web boli „healthy“, plánovač volal čítanie dokumentov (`{"indexed":0,...}`);
  - cez Caddy: `/login` 200, `/` presmeruje na prihlásenie, `/api/v1/internal/...` a `/api/health/ready` vracajú 404;
  - `/api/cron/text-index`: bez kľúča 401, s kľúčom 200, neznáma úloha 404.
- Kontrola nastavenia správne odhalila chýbajúcu migráciu a nenastavené úložisko. Po doplnení migrácie ukázala „verzia schémy OK“.
- Test `tests/test_deploy.py`: kľúč je povinný, v odpovedi nie sú tajné hodnoty a chýbajúce úložisko znamená „nepripravené“.

## Čo nie je overené / obmedzenia
- **Skutočné nasadenie na Vercel ani na Oracle Cloud neprebehlo.** Treba účty a vaše rozhodnutie. Či Vercel podporuje `crons` spolu so službami (Beta), sa overí pri prvom nasadení.
- Obraz s LibreDWG (`WITH_LIBREDWG=1`) som tu nezostavil, takže čítanie skutočného DWG stále nie je overené.
- HTTPS certifikát (Let's Encrypt) sa dá overiť až na serveri s verejnou doménou. Lokálne bežal Caddy cez HTTP.
- Variant C (Supabase vo vlastnej réžii a prenos údajov) je opísaný podľa postupov Supabase. Treba ho vyskúšať na kópii údajov pred ostrým presunom.
- Oracle Always Free má od júla 2026 iba 2 OCPU a 12 GB RAM a môže odobrať nečinný server (pravidlo 20 % za 7 dní).
