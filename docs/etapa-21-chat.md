# Etapa 21 – Chat medzi používateľmi

## Čo vzniklo
- **Chat v menu** (aj v spodnom menu na mobile) s počtom neprečítaných správ.
- **Súkromné konverzácie 1:1** s kolegom z firmy a **skupiny** (voliteľne pripojené k stavbe).
- **Správy** sa dajú upraviť do 24 hodín a zmazať; ostatní potom vidia „správa bola odstránená“. Enter odošle, Shift+Enter dá nový riadok. Staršie správy sa dajú načítať.
- **Prílohy**: fotky (JPEG, PNG) a PDF do 25 MB. Súbor sa nahrá priamo do úložiska, server overí veľkosť aj obsah a až potom ho ostatní uvidia.
- **Výkres so značkami v chate**: na stránke značenia je panel „Poslať do chatu“. Príjemca, ktorý k dokumentácii stavby nemá prístup, vidí iba informáciu „nemáte k nemu prístup“.
- **Videné**: pri 1:1 „Videné“, v skupine „Videli: …“. Neprečítané sú v zozname konverzácií aj v menu.
- **Skupiny**: správca pridáva členov. Odchod zo skupiny je možný; ak odíde posledný správca, správa prejde na najstaršieho člena. Systémové správy (vytvorenie, pridanie, odchod).
- **E-mailové upozornenie** na novú správu: najviac jedno za hodinu na konverzáciu a príjemcu. Dá sa stlmiť pre konverzáciu alebo vypnúť v „Moje upozornenia → Chat“.
- **Obnovovanie** každé 4 sekundy, keď je okno otvorené (bez WebSocketov). Pri návrate do okna sa obnoví hneď.

## Databáza
- Schéma `chat`: tabuľky `conversations`, `members` (prečítanie, stlmenie, odchod, rola) a `messages` (text, príloha, odkaz na výkres, úprava, zmazanie).
- Všetky zápisy idú iba cez funkcie: `start_direct`, `create_group`, `add_members`, `leave`, `mark_read`, `set_muted`, `send_message`, `finish_attachment`, `edit_message`, `delete_message`, `colleagues`.
- `core.notification_prefs.email_chat`; `core.enqueue_email` pozná druh `chat_message`.

## API
- Konverzácie a kolegovia:
  - `GET /organizations/{org}/chat/colleagues`
  - `GET /organizations/{org}/chat/conversations`
  - `GET /organizations/{org}/chat/unread`
  - `POST /organizations/{org}/chat/direct`
  - `POST /organizations/{org}/chat/groups`
  - `GET /chat/conversations/{id}`
- Správa konverzácie: `POST /chat/conversations/{id}/members`, `/leave`, `/mute`, `/read`.
- Správy:
  - `GET|POST /chat/conversations/{id}/messages` (`before` / `after` na stránkovanie a obnovovanie)
  - `POST /chat/conversations/{id}/attachments`
  - `POST /chat/messages/{id}/attachment/complete`
  - `PATCH|DELETE /chat/messages/{id}`

## Bezpečnosť
- Písať si môžu iba aktívni členovia tej istej firmy. Človeka z inej firmy nemožno pridať ani osloviť.
- Správy, členov a konverzácie vidia iba členovia konverzácie (RLS). Kto konverzáciu opustí alebo ho z firmy vyradia, stratí prístup okamžite.
- Priamy zápis do tabuliek chatu je zakázaný. Konverzácie a členstvo sa auditujú.
- Zoznam kolegov obsahuje iba meno, nie e-mail.
- Rozpracovanú prílohu vidí iba odosielateľ. Neplatný súbor sa zahodí. Kľúč prílohy musí ležať v priečinku konverzácie a správy.
- Výkres do chatu pošle iba ten, kto ho vidí. Príjemcovi sa názov a odkaz zobrazia iba vtedy, ak má k výkresu prístup (overí RLS).
- Ochrana pred zahltením: najviac 30 správ za minútu od jedného používateľa (HTTP 429).
- E-mail obsahuje iba prvých 160 znakov správy a odkaz do aplikácie.

## Testy
`tests/test_chat.py` (2 testy) pokrýva:
- kolegov a izoláciu firiem, opakované otvorenie 1:1 a zákaz chatu so sebou alebo s cudzími;
- neprečítané a prečítanie, úpravu a zmazanie iba vlastnej správy;
- skupinu k stavbe (len ak ju zakladateľ vidí), pridávanie iba správcom, odchod a odovzdanie správy, systémové správy, zákaz priameho zápisu;
- prílohy (rozpracovaná, neplatná, platná, nepovolený typ);
- výkres podľa oprávnení príjemcu;
- e-maily (raz za hodinu, stlmenie, vypnutie v nastaveniach, súkromná správa) a limit 30 správ za minútu.

Celkovo prešlo **74/74 testov** a ruff je čistý. Na webe prešli tsc, eslint aj `next build` bez chýb. Vzhľad okna chatu som skontroloval na snímke.

## Čo zatiaľ nie je
- Okamžité doručovanie cez WebSocket / Supabase Realtime (teraz obnovovanie každé 4 s) a push notifikácie na mobil.
- Reakcie (👍), odpovede na konkrétnu správu, hlasové správy, vyhľadávanie v správach.
- Súbory zmazaných správ a príloh ostávajú v úložisku (prístup k nim už nemá nikto). Upratovanie úložiska pribudne neskôr.
