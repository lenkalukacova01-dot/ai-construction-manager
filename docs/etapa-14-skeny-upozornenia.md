# Etapa 14 – Skeny personálnych dokladov a e-mailové upozornenia

Dátum: 20. 12. 2026 · vetva `feat/hr-skeny` (z `feat/dodavatelia`). Všetko je iba lokálne, nič nebolo nahraté na GitHub.

## Čo bolo vytvorené

- **Skeny k personálnym dokladom:**
  - k dokladu (zmluva, školenie BOZP, preukaz, lekárska prehliadka…) možno pripojiť PDF alebo fotku, aj priamo z mobilu;
  - povolené sú PDF, JPG, PNG, WEBP a HEIC, najviac 25 MB na súbor a 20 súborov na doklad;
  - súbor ide z prehliadača priamo do úložiska cez krátkodobý podpísaný odkaz, server potom overí, že súbor existuje a má ohlásenú veľkosť;
  - sken vidí HR a samotný zamestnanec (rovnako ako doklad), pridávať a odstraňovať ho smie iba ten, kto spravuje doklady;
  - **každé otvorenie skenu sa zapíše do auditu** (kto, kedy, ktorý súbor), pretože ide o osobné údaje;
  - odstránenie skenu súbor archivuje, nemaže ho natrvalo.
- **E-mailové upozornenia:**
  - nová žiadosť o neprítomnosť → tým, ktorí ju smú schváliť (stavbyvedúci/PM stavby, HR, vedenie), nie žiadateľovi;
  - rozhodnutie o žiadosti → žiadateľovi (pri zamietnutí aj dôvod);
  - objednávka odoslaná na schválenie → oprávneným schvaľovateľom (rešpektuje limit aj zákaz vlastného schválenia);
  - schválenie alebo vrátenie objednávky → autorovi;
  - končiaca platnosť dokladov → správcom dokladov a samotnému zamestnancovi, jeden súhrnný e-mail na beh;
    každý doklad sa pripomenie iba trikrát: pri nastavenej lehote (predvolene 30 dní), 7 dní pred koncom a v deň skončenia;
  - **dôvod neprítomnosti (môže byť zdravotný) sa do e-mailu nikdy nedostane**;
  - každý používateľ si v menu vpravo hore → **Moje upozornenia** vypne alebo zapne tri druhy upozornení.
- **Odosielanie:** e-maily sa zapisujú do fronty v databáze. Plánovaná úloha (napr. každých 15 minút) ich odošle cez SMTP vášho poskytovateľa. Pri zlyhaní sa odoslanie zopakuje s rastúcim odstupom, najviac 5-krát. Ak úloha spadne uprostred, e-maily sa po 15 minútach skúsia znova.

## Databáza

Migrácia `20261219001500_hr_scans_notifications.sql`:

- `workforce.employee_document_files` – sken (úložný kľúč, názov, typ, veľkosť, stav nahrávania), RLS rovnaké ako pri doklade, stav mení iba dokončenie nahrávania (trigger + stĺpcové práva);
- funkcie `begin_hr_upload`, `finish_hr_upload`, `log_hr_download`;
- `core.notification_prefs` – nastavenia upozornení, každý vidí a mení iba svoje;
- `core.email_outbox` – fronta e-mailov, bežný používateľ k nej nemá žiadny prístup;
- `workforce.expiry_notices` – ktoré pripomenutie dokladu už bolo zaradené;
- triggre `notify_leave` (žiadosti) a `notify_order` (objednávky), funkcie `queue_expiry_emails`, `claim_emails`, `finish_email`;
- príjemcovia sa určujú **tými istými funkciami oprávnení ako v aplikácii** (napr. `can_approve_leave`, `procurement.can_approve`), takže e-mail nedostane nikto, kto by žiadosť nesmel vidieť alebo schváliť.

## API

- `POST /employee-documents/{id}/files` – začať nahrávanie skenu
- `POST /employee-document-files/{id}/complete` – dokončiť (overí súbor v úložisku)
- `GET /employee-document-files/{id}/download` – krátkodobý odkaz (zapíše sa do auditu)
- `POST /employee-document-files/{id}/archive` – odstrániť sken
- `GET/PUT /organizations/{org}/notification-prefs` – moje upozornenia
- `GET /internal/notifications/run` – plánovaná úloha, vyžaduje `Authorization: Bearer <ACM_CRON_SECRET>`
- zoznam dokladov vracia aj pripojené skeny

## Nastavenie (premenné prostredia API)

`ACM_SMTP_HOST`, `ACM_SMTP_PORT`, `ACM_SMTP_SECURITY`, `ACM_SMTP_USERNAME`, `ACM_SMTP_PASSWORD`, `ACM_SMTP_FROM`, `ACM_CRON_SECRET` (podrobnosti v `README.md` a `apps/api/.env.example`). Heslá sú iba v premenných prostredia, nikdy v kóde.

Bez nastavenia SMTP e-maily čakajú vo fronte a úloha vráti 503; bez `ACM_CRON_SECRET` sa úloha nedá spustiť vôbec.

## Bezpečnosť

- Sken je v súkromnom úložisku pod kľúčom `org/<firma>/hr/<zamestnanec>/<doklad>/<súbor>`; odkaz platí 5 minút a vydá sa až po overení oprávnenia v databáze.
- Dokončiť nahrávanie môže iba ten, kto ho začal; stav súboru nemožno zmeniť priamym zápisom.
- Frontu e-mailov aj funkcie odosielania smie volať iba rola `service_role` plánovanej úlohy; kľúč úlohy sa porovnáva v konštantnom čase.
- Upozornenie dostane iba aktívny člen firmy; e-mail obsahuje len základné údaje a odkaz do aplikácie.

## Testy

`apps/api/tests/test_notifications.py` – 3 testy, všetky prešli:

1. **Skeny:** nepovolený typ a veľkosť (422), kto smie nahrávať (stavbyvedúci 404, zamestnanec 403, HR áno), dokončenie pred nahratím (409) a cudzím používateľom (403), nesúhlasná veľkosť (422, sken sa nezobrazí), zamestnanec otvorí vlastný sken a v audite je práve jeden záznam, zákaz priamej zmeny stavu, izolácia firiem, odstránenie skenu.
2. **Príjemcovia a nastavenia:** žiadosť o dovolenku dostanú presne HR, vlastník, PM a stavbyvedúci stavby (nie žiadateľ, nie stavbyvedúci inej stavby), dôvod „operácia kolena“ sa v e-maili nenachádza, vypnuté upozornenie sa rešpektuje, rozhodnutie dostane žiadateľ, objednávku dostanú vlastník a PM (nie autor), rozhodnutie autor s číslom OBJ, končiace doklady dostanú HR, vlastník a zamestnanec, opakovaný beh nič nezdvojí, nová hranica (deň skončenia) pridá pripomenutie, bežný používateľ nevidí frontu ani nespustí zaradenie.
3. **Odosielanie a plánovaná úloha:** bez kľúča 503, zlý kľúč 401, bez SMTP 503, výpadok spojenia vráti e-maily do fronty s odkladom a chybou, po odklade sa odošlú (odosielateľ, odkaz do aplikácie) a druhý beh nič neodošle znova.

Celá sada: **53 testov prešlo**. Ruff bez chýb. Web: TypeScript, ESLint a `next build` bez chýb.

## Nájdené a opravené chyby

- Nová funkcia v HR routeri volala `get_settings()`, ale v tom istom súbore sa tak volá aj endpoint nastavení HR – volalo by sa nesprávne. Zachytil to linter, import je premenovaný.
- Počet dní a suma v e-mailoch boli v anglickom formáte („2.0“, „50.00“). Opravené na slovenský („2“, „50,00“).

## Čo ešte nie je implementované

- HTML šablóny e-mailov a logo firmy (zatiaľ čistý text).
- Upozornenia pre ďalšie moduly (úlohy po termíne, denník, faktúry po splatnosti).
- Náhľad skenu priamo v aplikácii (otvára sa v novej karte prehliadača).
- Plánovanie úlohy vo `vercel.json` – na bezplatnom pláne Vercel beží cron najviac raz denne, preto je odporúčaný externý plánovač alebo platený plán.
