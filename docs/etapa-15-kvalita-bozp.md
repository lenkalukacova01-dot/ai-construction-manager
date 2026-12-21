# Etapa 15 – Kvalita a BOZP

Dátum: 20. 12. 2026 · vetva `feat/kvalita` (z `feat/hr-skeny`). Všetko je iba lokálne, nič nebolo nahraté na GitHub.

## Čo bolo vytvorené

- **Kontroly kvality** (záložka stavby **Kvalita**):
  - druhy: kontrolný deň, vstupná kontrola materiálu, kontrola konštrukcie, zakrývané práce, kontrola BOZP, odovzdanie/prevzatie, iná;
  - **šablóny kontrolných zoznamov** (napr. výstuž, betonáž, hydroizolácia), ktoré spravuje vedenie a projektový manažér;
  - každý bod sa vyhodnotí tromi veľkými tlačidlami (vyhovuje / nevyhovuje / netýka sa), vhodné aj na mobil, s poznámkou k zisteniu;
  - kontrolu nemožno uzavrieť, kým nie sú vyhodnotené všetky body; **z každého nevyhovujúceho bodu vznikne nedostatok** s termínom 7 dní;
  - uzavretá kontrola je uzamknutá (nedá sa meniť ani zmazať).
- **Nedostatky (závady):**
  - zapisujú sa z kontroly alebo priamo; majú závažnosť, miesto, nápravné opatrenie, zodpovednú osobu, subdodávateľa a termín;
  - **zodpovedná osoba dostane e-mail** a nedostatok vidí, aj keď inak k modulu kvality prístup nemá (napr. robotník);
  - postup: otvorený → zodpovedná osoba alebo stavbyvedenie nahlási odstránenie (s popisom) → stavbyvedenie overí;
  - **kto odstránenie nahlásil, nemôže ho sám potvrdiť**; pri vrátení je dôvod povinný, počíta sa počet vrátení a zodpovedná osoba dostane e-mail;
  - zrušenie iba s dôvodom; nedostatok sa nedá zmazať; po overení alebo zrušení je uzamknutý;
  - fotodokumentácia (fotky z mobilu aj PDF, do 25 MB, najviac 30 na záznam);
  - po termíne sa nedostatok zvýrazní.
- **BOZP** (záložka stavby **BOZP**):
  - **školenia BOZP** so zoznamom účastníkov; každému účastníkovi sa automaticky zapíše personálny doklad „Školenie BOZP“ s platnosťou, takže fungujú aj e-mailové pripomenutia končiacej platnosti z etapy 14;
  - **hlásenia**: nebezpečenstvo, skoronehoda, úraz, porušenie používania OOPP, iná udalosť; hlásiť môže každý pracovník na pridelenej stavbe;
  - nové hlásenie dostane e-mailom stavbyvedenie stavby (bez údajov o zranení);
  - **údaje o zranení (kto a aké zranenie) vidí iba nahlasovateľ, projektový manažér, personalista a vlastník**; majster ani stavbyvedúci ich nevidia;
  - hlásenie uzatvára stavbyvedenie s prijatým opatrením; potom je uzamknuté; čas udalosti nemôže byť v budúcnosti.
- **Prehľad firmy** v menu **Kvalita a BOZP**: moje nedostatky na odstránenie, neuzavreté nedostatky, po termíne, kritické, čakajúce na overenie, otvorené hlásenia BOZP.
- **Moje upozornenia** majú nový prepínač „Kvalita a BOZP“.
- Pri úraze aplikácia upozorňuje, že registráciu a hlásenie pracovného úrazu podľa zákona musí urobiť zodpovedná osoba. Aplikácia (ani budúca AI) nepotvrdzuje statickú bezpečnosť ani súlad s predpismi.

## Databáza

Migrácia `20261219001600_quality_safety.sql` (schéma `quality`):

- tabuľky `checklist_templates`, `inspections`, `inspection_items`, `issues`, `safety_trainings`, `safety_training_attendees`, `safety_incidents`, `attachments`;
- nové oprávnenia `quality.read/write/verify` (.assigned/.all), `quality.templates.manage`, `safety.report.assigned`, `safety.read/manage` (.assigned/.all), `safety.injury.read` a ich rozdelenie rolám:

| Rola | Kvalita | BOZP |
|---|---|---|
| vlastník | všetko | všetko |
| projektový manažér | čítanie, zápis, overovanie, šablóny | hlásenie, čítanie, uzatváranie, údaje o úraze |
| stavbyvedúci | čítanie, zápis, overovanie | hlásenie, čítanie, uzatváranie |
| majster | čítanie, zápis | hlásenie, čítanie |
| personalista | – | čítanie všetkého, údaje o úraze |
| zamestnanec, subdodávateľ | iba pridelené nedostatky | hlásenie, vlastné hlásenia |

- stavové prechody robia iba funkcie `complete_inspection`, `resolve_issue`, `verify_issue`, `cancel_issue`, `close_incident`, `record_training`; strážne triggre bránia priamej zmene stavu, zmazaniu a úpravám uzamknutých záznamov;
- zodpovedná osoba musí byť aktívnym členom firmy, zranený zamestnanec musí patriť do tej istej firmy;
- stĺpce `injured_employee_id` a `injury_description` nemajú SELECT grant; čítajú sa iba cez `quality.injury_details()`;
- RLS: nedostatky vidí oprávnený na kvalitu, zodpovedná osoba a autor; hlásenia oprávnený na BOZP a nahlasovateľ;
- upozornenia: triggre `notify_issue` (pridelenie, vrátenie) a `notify_incident` (nové hlásenie), stĺpec `notification_prefs.email_quality`.

## API (25 koncových bodov)

- šablóny: `GET/POST /organizations/{org}/quality/templates`, `PATCH /quality-templates/{id}`
- kontroly: `POST /projects/{id}/inspections`, `GET/PATCH/DELETE /inspections/{id}`, `POST /inspections/{id}/items`, `PATCH/DELETE /inspection-items/{id}`, `POST /inspections/{id}/complete`
- nedostatky: `GET /projects/{id}/quality`, `POST /projects/{id}/issues`, `GET/PATCH /issues/{id}`, `POST /issues/{id}/resolve|verify|cancel`, `GET /organizations/{org}/quality/overview`
- BOZP: `GET /projects/{id}/safety`, `POST /projects/{id}/safety-trainings`, `POST /projects/{id}/safety-incidents`, `GET/PATCH /safety-incidents/{id}`, `POST /safety-incidents/{id}/close`
- prílohy: `POST /issues/{id}/attachments`, `POST /safety-incidents/{id}/attachments`, `POST /quality-attachments/{id}/complete`, `GET /quality-attachments/{id}/download`

## Web

- záložky stavby **Kvalita** a **BOZP**, stránky `/quality`, `/quality/inspections/[id]`, `/quality/issues/[id]`, `/quality/incidents/[id]`, `/quality/templates`;
- odkazy z e-mailov (`/quality/issues/…`, `/quality/incidents/…`) vedú priamo na detail;
- prílohy sa otvárajú cez `/quality/files/[id]` (overenie oprávnenia, krátkodobý odkaz).

## Bezpečnosť

- všetky pravidlá platia v databáze (RLS, triggre, funkcie), nie iba skrytím tlačidiel;
- záznam, ku ktorému používateľ nemá prístup, sa tvári ako neexistujúci (404), aj pri nahrávaní príloh;
- osobné údaje o úraze nie sú v e-mailoch ani v zoznamoch a priamy SELECT na ne je zakázaný;
- oddelenie povinností: odstránenie overuje iná osoba, než ktorá ho nahlásila.

## Testy

`tests/test_quality.py` – 4 nové testy, **celá sada 57 testov prešla**, ruff bez chýb; web: TypeScript, ESLint a produkčný build prešli, vizuálna kontrola zoznamov a vyhodnocovania bodov.

Overuje sa: šablóna a jej oprávnenia; budúci dátum, kontrola bez bodov, cudzia stavba; nedá sa uzavrieť s nevyhodnotenými bodmi; vznik nedostatkov z nevyhovujúcich bodov (popis, miesto, termín); uzamknutie po uzavretí; zákaz priamej zmeny stavu a zmazania v DB; zodpovedná osoba bez oprávnenia vidí a rieši svoj nedostatok, iní nie; e-maily pri pridelení a vrátení (sebe nie); zákaz overenia vlastného odstránenia; vrátenie s dôvodom; zrušenie s dôvodom a oprávnením; konflikt verzií; školenie vytvorí personálne doklady, cudzí zamestnanec odmietnutý; úraz: budúci čas, údaje o zranení iba pri úraze, zranený z inej firmy, viditeľnosť údajov podľa rolí, zákaz priameho SELECT; e-mail stavbyvedeniu bez osobných údajov; zamestnanec vidí iba vlastné hlásenia; uzavretie s opatrením a uzamknutie; prílohy (typ, veľkosť, iba autor dokončí, nesúhlasná veľkosť, prístup podľa záznamu, iná firma).

## Nájdené a opravené chyby

- Nahrávanie prílohy k cudziemu nedostatku vracalo 403 namiesto 404, čím prezradilo, že záznam existuje. Opravené.
- Pri úraze nebolo v databáze overené, že zranený patrí do tej istej firmy. Doplnené.
- Pri vrátení nedostatku na dopracovanie nedostala zodpovedná osoba upozornenie. Doplnené.
- Nedostatok pridelený osobe, ktorá nie je v tíme stavby, by sa jej nezobrazil (spojenie so stavbou cez RLS). Opravené, zatiaľ bez samostatného testu.

## Čo ešte nie je implementované

- export protokolu z kontroly do PDF a podpis účastníkov kontroly;
- evidencia výdaja OOPP a pravidelné kontroly (revízie náradia, lešení);
- štatistiky úrazovosti a hlásenie pracovného úrazu na inšpektorát (zostáva na zodpovednej osobe);
- AI analýza fotiek a rizík (fáza MVP 4; nikdy nebude sama potvrdzovať bezpečnosť ani súlad s predpismi).
