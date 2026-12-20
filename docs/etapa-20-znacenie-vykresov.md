# Etapa 20 – Značenie vo výkresoch a zdieľanie

## Čo vzniklo
- **Editor značiek** pri každej verzii výkresu (PDF, JPEG, PNG): šípka, oblak (revízny mrak), obdĺžnik, text, špendlík s poznámkou, voľná čiara; 6 farieb, priblíženie 50–400 %, listovanie stranami, číslovanie značiek, zoznam značiek na strane, skrytie vyriešených.
- **Fotka z miesta** pri značke (na mobile priamo fotoaparát), overenie veľkosti aj obsahu súboru.
- **Nedostatok alebo úloha zo značky** – vznikne s odkazom na výkres, verziu a stranu; značka ukazuje stav prepojeného záznamu.
- **Prenos do novej revízie** – otvorené (voliteľne aj vyriešené) značky sa skopírujú do novej verzie; značky zo strán, ktoré v novej revízii nie sú, sa preskočia; opakovaný prenos nič nezdvojí.
- **Zdieľanie**: odkaz s platnosťou 1–30 dní (celý výkres alebo jedna strana), e-mail na ľubovoľné adresy, upozornenie kolegom v aplikácii, kopírovanie odkazu, systémové „Zdieľať…“ (na mobile Messenger, WhatsApp, Viber…), tlačidlá WhatsApp / Facebook / LinkedIn / vlastný e-mail. Zoznam odkazov s počtom otvorení a zrušením.
- **Verejná stránka** `/share/markup/<token>` – výkres so značkami iba na čítanie, bez prihlásenia, neindexuje sa.

## Databáza
- `documents.markups` (pomerné súradnice 0–1, farba, text, stav, fotka, prepojenie na nedostatok/úlohu, `carried_from`), audit, optimistické zamykanie.
- `documents.markup_shares` (iba odtlačok tokenu SHA-256, platnosť ≤ 30 dní, zrušenie, počítadlo otvorení), audit.
- `core.email_outbox`: e-mail aj na adresu mimo aplikácie (`to_email`), druhy `markup_share` a `chat_message` (pripravené na etapu 21).
- Funkcie `documents.create_markup_share`, `revoke_markup_share`, `shared_markups`; anonymný prístup iba cez samostatnú schému `sharing` s jedinou funkciou.
- Nové oprávnenie `document.share` (majiteľ všetky stavby; projektový manažér a stavbyvedúci pridelené).

## API
`GET /document-versions/{id}/pages`, `GET /document-versions/{id}/pages/{n}` (PNG), `GET|POST /document-versions/{id}/markups`, `PATCH|DELETE /markups/{id}`, `POST /markups/{id}/photo` + `/photo/complete`, `POST /document-versions/{id}/markups/carry`, `POST /markups/{id}/issue`, `POST /markups/{id}/task`, `POST /document-versions/{id}/markup-shares`, `GET /documents/{id}/markup-shares`, `POST /markup-shares/{id}/revoke`, verejné `GET /public/markup-shares/{token}` a `/pages/{n}`.

## Bezpečnosť
- Značiť smie každý, kto výkres vidí (aj majster); upraviť a zmazať autor alebo ten, kto spravuje dokumentáciu (RLS + stĺpcové oprávnenia).
- Databáza bráni presunu značky do iného výkresu/strany, fotke mimo priečinka značky a prepojeniu so záznamom inej stavby.
- Zdieľať mimo firmy smie iba rola s `document.share`; kolega dostane upozornenie, len ak výkres smie vidieť (overené jeho oprávneniami).
- Limity: najviac 20 príjemcov naraz, 100 e-mailov mimo aplikácie denne na firmu (HTTP 429).
- Verejný pohľad nikdy nevracia úložiskové kľúče; fotky iba cez krátkodobé podpísané odkazy; zrušený alebo vypršaný odkaz okamžite prestane fungovať.
- Externý e-mail má vlastnú pätičku a obsahuje iba odkaz.
- Upozornenie v aplikácii: zdieľaním na sociálnych sieťach sa výkres sprístupní každému, kto odkaz uvidí.

## Testy
`tests/test_markups.py` (3 testy): strany a vykreslenie, CRUD a oprávnenia, validácia, ochrany v databáze, audit, obrázok ako výkres; fotka (aj neplatná), nedostatok a úloha, prenos do revízie; zdieľanie (e-maily, kolegovia, limity, verejný odkaz, jedna strana, zrušenie, vypršanie, limit 100/deň, odoslanie e-mailu externému adresátovi).
**Celkovo 72/72 testov prešlo**, ruff čistý; web: tsc, eslint a `next build` bez chýb; vzhľad editora a značiek skontrolovaný na snímke.

## Čo zatiaľ nie je
- Presúvanie už nakreslenej značky ťahaním (dá sa zmazať a nakresliť znova, upraviť text, farbu a stav).
- Automatické zarovnanie značiek pri prenose, ak sa výkres v novej revízii posunul (treba skontrolovať ručne).
- Zdieľanie do chatu – príde s etapou 21.
