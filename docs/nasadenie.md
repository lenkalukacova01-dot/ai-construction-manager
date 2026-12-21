# Nasadenie – teraz Vercel + Supabase, neskôr vlastný server (napr. Oracle Cloud Always Free)

Aplikácia nie je viazaná na jedného poskytovateľa. Každá jej časť má štandardné rozhranie a nastavuje sa iba premennými prostredia:

| Časť | Teraz | Neskôr (príklady) | Čo sa pri presune mení |
|---|---|---|---|
| Web (Next.js) | Vercel | kontajner `apps/web/Dockerfile` na ľubovoľnom serveri | iba kde beží |
| API (FastAPI) | Vercel (súkromná služba) | kontajner `apps/api/Dockerfile` (s Tesseractom, voliteľne LibreDWG) | iba kde beží |
| Databáza | Supabase (PostgreSQL 16) | Supabase vo vlastnej réžii, iný PostgreSQL so Supabase Auth | `ACM_DATABASE_URL` |
| Prihlásenie | Supabase Auth | Supabase Auth vo vlastnej réžii | adresy Supabase (`NEXT_PUBLIC_SUPABASE_*`, `ACM_SUPABASE_JWKS_URL`, `ACM_JWT_ISSUER`) |
| Dokumenty | Supabase Storage (rozhranie S3) | Oracle Object Storage, Cloudflare R2, MinIO … | `ACM_S3_*` |
| Plánované úlohy | Vercel Cron → `/api/cron/...` | kontajner `scheduler` v `deploy/docker-compose.yml` alebo cron | nič v kóde |
| E-mail, AI | SMTP a AI kľúče | rovnaké | nič |

Kód sa pri presune nemení. Databáza aj prihlásenie závisia od Supabase: oprávnenia (RLS) používajú `auth.uid()` a prihlásenie beží cez Supabase Auth. Supabase je však open source a dá sa prevádzkovať aj na vlastnom serveri, takže viazanosť na jeho cloud nevzniká.

## Variant A – teraz: Vercel + Supabase (zadarmo na začiatok)

Postup je v `README.md` (časť „Nasadenie na Vercel“). Nové od etapy 30:

- **Plánované úlohy:** `vercel.json` obsahuje Vercel Cron, ktorý volá `/api/cron/notifications` a `/api/cron/text-index`. Webu treba nastaviť `CRON_SECRET` a API `ACM_CRON_SECRET`, obe s **rovnakou** náhodnou hodnotou. Vercel ju posiela v hlavičke sám.
- Na bezplatnom pláne Vercelu beží cron najviac raz denne. Častejšie spúšťanie zabezpečí externý plánovač, ktorý volá tú istú adresu s hlavičkou `Authorization: Bearer <CRON_SECRET>`, napr. GitHub Actions alebo cron-job.org.
- **Na Verceli nebeží Tesseract ani prevod DWG.** Skeny sa dajú rozpoznať iba cez AI s obrázkami, ak to firma povolí. DWG sa nečíta, prečíta sa iba verzia.
- Či sú `crons` vo `vercel.json` podporované spolu so službami (Vercel Services, Beta), treba overiť pri prvom nasadení v prehľade Vercel → Cron Jobs.

## Variant B – vlastný server, Supabase ostáva v cloude (odporúčaný prvý krok presunu)

Na server sa presunú iba web, API a plánovač. Databáza, prihlásenie a dokumenty zostávajú v Supabase, takže **netreba presúvať žiadne údaje**.

### Server Oracle Cloud Always Free
Podľa aktuálnej dokumentácie Oracle (overené 21. 12. 2026):
- Ampere A1 (ARM) zadarmo: **2 OCPU a 12 GB RAM** spolu. V júli 2026 Oracle limit znížil zo 4 OCPU a 24 GB.
- 200 GB diskov, 10 TB odchádzajúcich dát mesačne.
- Object Storage iba 20 GB, preto dokumenty odporúčam nechať v Supabase alebo R2.
- **Pozor:** Oracle môže nečinný Always Free server odobrať. Za nečinný považuje server, ktorý má 7 dní využitie CPU, siete aj pamäte pod 20 %. Pri malej firme sa to môže stať. Pred ostrou prevádzkou si overte aktuálne pravidlá; jednou z možností je prechod účtu na Pay As You Go, pri ktorom Always Free zdroje ostávajú zadarmo.
- Na web, API, plánovač a Caddy 2 OCPU a 12 GB stačia. Obrazy kontajnerov fungujú na ARM64 aj x86.

### Postup
1. Vytvoriť server (Ubuntu 24.04, ARM). V bezpečnostnom zozname siete (Security List) otvoriť porty 80 a 443.
2. Nainštalovať Docker: `curl -fsSL https://get.docker.com | sh`.
3. Nasmerovať doménu (záznam A) na verejnú IP servera.
4. Na serveri:
   ```bash
   git clone <repozitár> acm && cd acm/deploy
   cp .env.example .env && nano .env        # doména, Supabase, S3, ACM_CRON_SECRET …
   docker compose up -d --build             # prvé zostavenie trvá niekoľko minút
   ```
   - Caddy si sám vybaví HTTPS certifikát.
   - Do internetu je otvorený iba Caddy. API je len v internej sieti kontajnerov.
   - Interné adresy (`/api/v1/internal/*`, `/api/health/ready`) Caddy zvonku nepustí.
5. Kontrola nastavenia:
   ```bash
   docker compose exec api python3.12 -c "import urllib.request,os,json; r=urllib.request.Request('http://127.0.0.1:8000/api/health/ready', headers={'Authorization':'Bearer '+os.environ['ACM_CRON_SECRET']}); print(json.dumps(json.load(urllib.request.urlopen(r)), indent=1, ensure_ascii=False))"
   ```
   Vypíše databázu, verziu schémy, úložisko, overenie prihlásenia, e-mail, OCR, DWG a AI (bez tajných hodnôt).
6. V Supabase → Authentication → URL Configuration nastaviť novú adresu aplikácie (Site URL a Redirect URLs).
7. DNS prepnúť z Vercelu na server. Vercel sa dá ponechať ako záloha.

Čítanie DWG: v `.env` nastaviť `WITH_LIBREDWG=1` a znova spustiť `docker compose up -d --build`. LibreDWG je pod licenciou GPL a spúšťa sa ako samostatný program.

Aktualizácia: `git pull && docker compose up -d --build`.

## Variant C – všetko na vlastnom serveri (aj Supabase)

1. Na server nainštalovať Supabase vo vlastnej réžii podľa oficiálneho návodu (Docker), alebo použiť iný server s PostgreSQL 16.
2. Prenos údajov zo Supabase cloudu:
   - databáza vrátane používateľov (schéma `auth`): `pg_dump` zo Supabase a obnova do novej databázy podľa návodu Supabase na migráciu medzi projektmi;
   - dokumenty: skopírovať vedro z jedného S3 do druhého (napr. `rclone sync supabase:documents novy:documents`);
   - zmeniť premenné v `.env` (adresy Supabase, `ACM_DATABASE_URL`, `ACM_S3_*`).
3. Migrácie: `supabase db push --db-url <ACM_DATABASE_URL>`. Supabase CLI funguje s akýmkoľvek PostgreSQL.
4. Kontrola nastavenia (`/api/health/ready`) overí, že verzia schémy sedí s kódom.

Pozor: so 12 GB RAM sa Supabase spolu s aplikáciou na Oracle Always Free zmestí, ale zálohy, aktualizácie a bezpečnosť databázy sú potom vaša zodpovednosť. Zálohy treba nastaviť ešte pred ostrou prevádzkou (napr. denný `pg_dump` mimo server). Variant C odporúčam až pri väčšom počte používateľov alebo pri požiadavke mať údaje úplne vo vlastnej réžii.

## Pravidlá prenositeľnosti, ktoré kód dodržiava
- Žiadne tajné hodnoty v kóde ani v obrazoch kontajnerov. Všetko ide cez premenné prostredia (`.env` sa necommituje) a `.dockerignore` vylučuje `.env`.
- Úložisko je iba cez rozhranie S3. Prehliadač nahráva súbory priamo cez podpísané adresy, takže netreba zväčšovať limity servera.
- Plánované úlohy sú obyčajné HTTP volania s kľúčom. Funguje akýkoľvek plánovač.
- API zisťuje IP adresu klienta z hlavičky iba od proxy v súkromnej sieti, kvôli auditu a ochrane pred podvrhnutím.
- `/api/health` slúži na sledovanie behu. `/api/health/ready` (s kľúčom) slúži na kontrolu nastavenia po presune.
