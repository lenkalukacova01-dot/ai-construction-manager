# Etapa 24 – reporty stavby (XLSX/PDF) a centrum upozornení v aplikácii

## Čo vzniklo
### Centrum upozornení (zvonček)
- **Zvonček v hlavičke aplikácie** zobrazuje počet neprečítaných upozornení. Stránka **Upozornenia** ponúka:
  - filter všetky / neprečítané;
  - otvorenie upozornenia, ktoré ho označí ako prečítané a prejde na súvisiaci záznam;
  - označenie všetkých ako prečítaných;
  - označenie jedného ako neprečítaného;
  - odstránenie.
- Upozornenie v aplikácii vznikne **pri každej udalosti, pri ktorej sa doteraz posielal e-mail**:
  - dovolenky (žiadosť a rozhodnutie);
  - nákup (žiadosť a rozhodnutie);
  - nedostatok kvality;
  - hlásenie BOZP;
  - končiaca platnosť dokladov;
  - výkres, ktorý vám poslal kolega.
- Upozornenie v aplikácii vznikne **aj vtedy, keď má používateľ e-maily vypnuté**. E-mail sa naďalej riadi „Nastavením upozornení“.
- Chatové správy sem nejdú, pretože chat má vlastné počítadlo neprečítaných.
- Udalosť vytvorí iba jedno upozornenie, bez duplicít.
- Upratovanie: prečítané upozornenia sa mažú po 90 dňoch, všetky po 180 dňoch. Robí to plánovaná úloha rozosielania e-mailov. Tá teraz pripravuje pripomenutia končiacich dokladov do aplikácie aj vtedy, keď SMTP ešte nie je nastavené.

### Report stavby
- V prehľade stavby sú tlačidlá **Stiahnuť PDF** a **Stiahnuť Excel (XLSX)**.
- Report obsahuje tieto časti:
  - prehľad;
  - ekonomiku: plán, skutočnosť, čerpanie, marža a orientačná prognóza po položkách rozpočtu;
  - harmonogram: postup, termíny, činnosti po termíne, kritická cesta;
  - nedostatky: otvorené a po termíne;
  - faktúry: vystavené a prijaté, neuhradené, po splatnosti;
  - denník za posledných 30 dní.
- **Každá časť sa zaradí iba vtedy, ak ju autor reportu smie vidieť.** Napríklad majster nedostane ekonomiku, faktúry ani zmluvnú cenu. Na prvej strane je uvedené, ktoré časti boli vynechané.
- Report je iba výpis údajov z aplikácie. Nič sa v ňom nedopočítava a nemení. Obsahuje upozornenie, že nie je účtovným dokladom ani posudkom.
- XLSX má jeden hárok na každú časť. Sumy sú čísla s formátom, takže sa s nimi dá v Exceli ďalej počítať.
- PDF je na šírku a používa písmo s diakritikou. Tabuľky majú najviac 400 riadkov, úplný zoznam je v XLSX. Ukážka je v súbore `etapa-24-ukazka-reportu.pdf` (vymyslené údaje).

## Databáza (migrácia `20261219002300_inbox.sql`)
- `core.inbox`
  - RLS: používateľ vidí, číta a maže iba svoje upozornenia.
  - Meniť smie iba stĺpec `read_at`. Vkladanie nie je povolené nikomu z aplikácie.
- `core.inbox_add`
  - Interná funkcia, ktorú používatelia nemôžu volať.
  - Volá ju `core.enqueue_email` (pred kontrolou e-mailových nastavení) a spúšťač na `core.email_outbox` (e-maily vkladané priamo).
  - Deduplikácia prebieha podľa `dedup_key`.
- `core.purge_inbox()` smie volať iba služba (service_role).

## API
- `GET /organizations/{id}/inbox`, `GET /organizations/{id}/inbox/unread`, `POST /organizations/{id}/inbox/read` (ids / all / unread), `DELETE /inbox/{id}`
- `GET /projects/{id}/report?format=pdf|xlsx`
  - Pri stavbe, ku ktorej používateľ nemá prístup, vráti 404. Pri neznámom formáte vráti 422.
  - Údaje berie z existujúcich modulov, preto platia rovnaké kontroly ako pri ich zobrazení.

## Testy
- API: **80/80 prešlo** (2 nové v `tests/test_inbox_reports.py`).
  - Upozornenia:
    - upozornenie vznikne aj pri vypnutom e-maile;
    - bez duplicít;
    - cudzie upozornenia nie sú vidieť;
    - prečítané, neprečítané aj všetky;
    - DB nedovolí zmeniť obsah, vložiť záznam ani volať internú funkciu;
    - upratovanie starých upozornení.
  - Report:
    - XLSX: hárky, presné sumy, DPH, nedostatky, harmonogram, denník;
    - PDF: text s diakritikou;
    - majster nedostane ekonomiku, faktúry ani zmluvnú cenu;
    - cudzia firma dostane 404.
- Web: `tsc`, `eslint` a `next build` sú bez chýb.

## Čo zatiaľ nie je
- Push notifikácie do mobilu (vyžadujú HTTPS doménu a kľúče VAPID, preto patria do prípravy nasadenia).
- Report za ľubovoľné obdobie a firemný report za všetky stavby. Dá sa doplniť, keď bude jasné, čo v ňom chcete mať.
