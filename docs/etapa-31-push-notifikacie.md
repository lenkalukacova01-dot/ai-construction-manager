# Etapa 31: Push notifikácie (Web Push, zadarmo)

## Čo pribudlo

Každé upozornenie, ktoré sa objaví v zvončeku aplikácie, môže prísť aj ako notifikácia na telefón alebo počítač.
Notifikácia príde aj vtedy, keď je aplikácia zatvorená. Používa sa otvorený štandard Web Push (RFC 8030, 8291 a 8292).
Netreba žiadnu platenú službu, Firebase účet ani aplikáciu v obchode.

- Push sa zapína v **Nastavenia → Moje upozornenia → Push notifikácie na tomto zariadení**.
  - Tlačidlo „Zapnúť na tomto zariadení“ si vypýta povolenie prehliadača a zaregistruje odber.
  - Na stránke je aj „Poslať skúšobnú“ a zoznam mojich zariadení s možnosťou „Odobrať“.
- Prepínač „Push notifikácie“ vo formulári upozornení vypne push pre danú firmu na všetkých zariadeniach.
- Po kliknutí na notifikáciu sa otvorí príslušná stránka aplikácie, napríklad chat, objednávka alebo nedostatok.
- **iPhone/iPad:** push funguje iba v aplikácii pridanej na plochu (Safari → Zdieľať → Pridať na plochu, iOS 16.4+). Stránka to používateľovi vysvetlí.

## Ako to funguje

1. Trigger `core.queue_push` po vložení do `core.inbox` zaradí správu do `core.push_outbox`. Urobí to iba vtedy, ak má používateľ aspoň jedno zariadenie a push nemá vypnutý.
2. Správy sa odošlú **hneď po úspešnej zmene**: middleware `PushAfterWrite` sa spustí po POST/PUT/PATCH/DELETE, až keď je transakcia potvrdená. Prečo nestačí cron: na pláne Vercel Hobby smie cron bežať iba raz denne.
3. Denný cron `/internal/notifications/run` odošle aj to, čo zostalo vo fronte. Vráti počty `push_sent` a `push_failed`.
4. Obsah sa šifruje (aes128gcm) zvlášť pre každé zariadenie a požiadavka sa podpisuje kľúčom VAPID. Push služba prehliadača obsah neprečíta.
5. Ak push služba odpovie 404 alebo 410, zariadenie je odhlásené a odber sa zmaže. Pri chybe 5xx sa správa skúsi znova (najviac 3 pokusy s rastúcim odstupom). Správy staršie ako 2 dni sa zahodia.

## Databáza (migrácia `20261219003000_web_push.sql`)

| Objekt | Účel |
|---|---|
| `notification_prefs.push_enabled` | vypnutie push pre firmu |
| `core.push_subscriptions` | zariadenia. RLS: vidí a maže iba vlastník. Kľúče `p256dh` a `auth_secret` nie sú čitateľné ani pre vlastníka (práva na stĺpce). |
| `core.push_endpoint_ok()` | povolené sú iba adresy známych push služieb: Google FCM, Mozilla, Apple, Microsoft (CHECK aj v API) |
| `core.save_push_subscription()` | uloží odber. Rovnaké zariadenie po prihlásení inej osoby prejde na ňu. |
| `core.push_outbox` | fronta. RLS bez politík, takže ju bežný používateľ nevidí. |
| `core.queue_test_push()` + `core.push_test_requests` | skúšobná notifikácia, najviac raz za 30 sekúnd |
| `core.claim_push()`, `core.finish_push()` | odosielač; volať ich smie iba `service_role` |

## API

| Endpoint | Popis |
|---|---|
| `GET /api/v1/push/config` | či je push zapnutý na serveri a verejný kľúč VAPID |
| `GET /api/v1/me/push-subscriptions` | moje zariadenia, bez kľúčov |
| `POST /api/v1/me/push-subscriptions` | uložiť odber tohto zariadenia (adresa sa overí) |
| `POST /api/v1/me/push-subscriptions/remove` | odhlásiť podľa adresy, pri vypnutí v prehliadači |
| `DELETE /api/v1/me/push-subscriptions/{id}` | odobrať zariadenie |
| `POST /api/v1/me/push-subscriptions/test` | skúšobná notifikácia na moje zariadenia (202, pri opakovaní do 30 s vráti 429) |
| `GET/PUT …/notification-prefs` | nové pole `push_enabled` |
| `GET /api/health/ready` | nová kontrola „push notifikácie (VAPID)“ (voliteľná). Očakávaná verzia schémy je 20261219003000. |

## Nastavenie (zadarmo)

```bash
cd apps/api && uv run python -m app.push    # vypíše ACM_VAPID_PUBLIC_KEY a ACM_VAPID_PRIVATE_KEY
```

Hodnoty `ACM_VAPID_PUBLIC_KEY`, `ACM_VAPID_PRIVATE_KEY` a `ACM_VAPID_SUBJECT=mailto:…` nastavte iba ako premenné prostredia API (Vercel, prípadne `deploy/.env`). Súkromný kľúč nepatrí do repozitára ani do chatu. Ak kľúče chýbajú, aplikácia funguje ďalej a push je skrytý s vysvetlením.

## Bezpečnosť

- Ochrana proti SSRF: server posiela iba na adresy push služieb podľa regexu v API a CHECK v databáze. Neposiela na interné adresy a nesleduje presmerovania.
- Kľúče odberu číta iba odosielač (`service_role` cez SECURITY DEFINER), nikdy API odpoveď.
- Notifikácia obsahuje iba nadpis a skrátený text upozornenia (najviac 180 znakov), rovnaký ako v zvončeku. Citlivé údaje, ktoré nie sú v zvončeku, sa neposielajú.
- Chyba push nikdy nepokazí odpoveď používateľovi: middleware má časový limit 8 s a chyby len zapíše do logu.
- Service worker `/sw.js` nič neukladá do vyrovnávacej pamäte a otvára iba relatívne adresy aplikácie.

## Testy

- `tests/test_push.py` (3 testy). Simulované zariadenie má skutočný kľúč P-256, takže test **dešifruje** odoslaný obsah a overí:
  - odber a zoznam zariadení;
  - SSRF: API vráti 422 a databáza CHECK;
  - RLS: cudzie zariadenie nevidno a nedá sa zmazať;
  - podpis VAPID a šifrovanie aes128gcm;
  - zaradenie z `core.inbox` a odoslanie hneď po zmene;
  - zmazanie odberu pri 410 cez cron;
  - vypnutie v nastaveniach;
  - ďalší pokus pri chybe 500;
  - limit skúšobnej notifikácie (429);
  - server bez kľúčov (503).
- Celé API: **98 testov prešlo**, ruff je čistý.
- Web: `tsc`, `eslint` a `next build` prešli.

## Čo nie je overené

- **Skutočné doručenie cez Google, Mozilla a Apple** sa netestovalo. V tomto prostredí nie je skutočný prehliadač s push službou. Odosielanie je testované proti simulovanej push službe so skutočným šifrovaním. Over to po nasadení tlačidlom „Poslať skúšobnú“.
- Klientská časť (povolenie, registrácia service workera, odber) prešla kontrolou typov a buildom, ale v prehliadači sa neklikala.
- `pushsubscriptionchange` (prehliadač sám vymení odber) sa nerieši automaticky. Nový odber sa uloží pri ďalšom zapnutí a starý server zmaže po odpovedi 410.
- Pri dennom crone na Verceli vráti `/internal/notifications/run` kód 503, ak nie je nastavený SMTP. Push sa však odošle ešte predtým.
