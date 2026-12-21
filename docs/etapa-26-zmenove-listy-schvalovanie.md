# Etapa 26 – Zmenové listy a nastaviteľné schvaľovacie postupy

Stav: **funkčné testy API prešli (86/86), web sa zostaví bez chýb** (`tsc`, `eslint`, `next build`). Obrazovky neboli vyskúšané v prehliadači so skutočným prihlásením (lokálne nebeží Supabase Auth).

## Čo vzniklo

### Zmenové listy (dodatky k zmluve)
- Na stavbe pribudla záložka **Zmeny**.
- Zmenový list má:
  - číslo ZL-01, ZL-02 … (čísluje sa v rámci stavby);
  - názov a dôvod (požiadavka investora, zmena projektu, nepredvídané podmienky, chyba zhotoviteľa, zmena predpisov, iné);
  - popis a číslo dodatku alebo požiadavky investora;
  - zmenu termínu v dňoch;
  - položky **práce naviac** aj **menej práce** (odpočet = záporné množstvo).
- Položka môže niesť **kód z nahraného rozpočtu**. Kódy sa nemenia.
- **Súhrn na stavbe:**
  - pôvodná hodnota zmluvy;
  - schválené zmeny;
  - **aktuálna hodnota zmluvy** = pôvodná + schválené;
  - zmeny na schválení;
  - nový termín dokončenia.

  Pôvodná hodnota stavby sa nikdy neprepíše. Hodnotu zmluvy vidí iba ten, kto má prístup k ekonomike stavby.
- **Schválený zmenový list je uzamknutý.** Nedá sa upraviť, meniť jeho položky ani stornovať. Oprava sa robí novým zmenovým listom.
- Zamietnutie vráti zmenový list do stavu návrhu s dôvodom. Po oprave sa odošle znova a začne nové kolo schvaľovania. História kôl ostáva viditeľná.

### Nastaviteľné schvaľovacie postupy (Nastavenia → Schvaľovacie postupy)
- Správca firmy nastaví, od akej sumy zmeny platí ktorý postup a ktoré roly schvaľujú v akom poradí. Príklad:
  - od 0 €: stavbyvedúci;
  - od 5 000 €: stavbyvedúci → projektový manažér → konateľ.
- Postup sa pri odoslaní **zmrazí do dokladu**. Neskoršia zmena nastavení rozpracované doklady neovplyvní.
- **Pravidlá vynútené v databáze:**
  - krok schvaľuje iba osoba s rolou kroku a s oprávnením schvaľovať zmeny na stavbe; vlastník môže zastúpiť ktorúkoľvek rolu;
  - autor svoju zmenu neschvaľuje;
  - jeden človek schváli v jednom kole najviac jeden krok (princíp štyroch očí);
  - kroky idú v poradí.
- Ak firma nemá nastavený žiadny postup, stačí jedno schválenie oprávnenou osobou (nie autorom).

### Na schválenie
- Nová položka v menu **„Na schválenie“**: zoznam zmenových listov, pri ktorých je na rade váš krok.
- Upozornenie v aplikácii aj e-mailom:
  - ďalšiemu schvaľovateľovi, keď príde na rad;
  - autorovi po schválení alebo zamietnutí.

## Databáza
- Migrácia `20261219002500_change_orders_workflows.sql`.
- Schémy `changes` a `workflow`.
- Tabuľky:
  - `changes.change_orders`, `changes.change_order_lines`;
  - `workflow.workflows`, `workflow.workflow_steps` (nastavenie);
  - `workflow.steps` (kroky konkrétneho dokladu).
- Funkcie:
  - `changes.submit`, `changes.decide`, `changes.cancel`, `changes.project_summary`;
  - `workflow.save_workflow`, `workflow.set_active`, `workflow.can_decide`, `workflow.my_pending`, `workflow.candidates`.
- Nové oprávnenia:
  - `change.read`, `change.write`, `change.approve` (vo variantoch `.assigned` a `.all`);
  - `workflow.manage`.
- Predvolené roly:
  - projektový manažér a stavbyvedúci: čítanie, zápis a schvaľovanie na pridelených stavbách;
  - účtovník: čítanie a schvaľovanie na všetkých stavbách;
  - vlastník: všetko.
- Majster a robotník zmenové listy nevidia (obsahujú ceny).
- Stav, číslo, sumy a kroky menia iba databázové funkcie. Priama zmena cez SQL je zakázaná (RLS a granty). Všetky zmeny idú do auditu.

## API
| Metóda | Cesta | Popis |
|---|---|---|
| GET/POST | `/projects/{id}/changes` | zoznam so súhrnom / nový návrh |
| GET/PATCH/DELETE | `/change-orders/{id}` | detail / úprava návrhu / zmazanie neodoslaného návrhu |
| POST | `/change-orders/{id}/lines` | pridať položku |
| PATCH/DELETE | `/change-order-lines/{id}` | upraviť / zmazať položku |
| POST | `/change-orders/{id}/submit`, `/decide`, `/cancel` | odoslať / schváliť alebo zamietnuť krok / stornovať |
| GET | `/organizations/{id}/approvals` | čaká na moje schválenie |
| GET/POST | `/organizations/{id}/workflows` | postupy firmy / nový postup |
| PUT | `/workflows/{id}` | upraviť postup |
| POST | `/workflows/{id}/active` | zapnúť alebo vypnúť postup |

## Testy
`apps/api/tests/test_changes.py` (2 testy). Overujú:
- nastavenie postupov (iba správca, neexistujúca rola sa odmietne);
- malú zmenu s odpočtom a predĺžením termínu;
- že autor ani nesprávna rola neschváli;
- upozornenia;
- uzamknutie po schválení;
- súhrn hodnoty zmluvy a termínu;
- trojkrokový postup v poradí (ten istý človek druhý krok neschváli);
- zamietnutie s povinným dôvodom a nové kolo;
- storno, zmazanie návrhu, prázdny návrh;
- izoláciu medzi firmami;
- zákaz priamej zmeny stavu v DB.

Celá sada: **86 testov prešlo**.

## Čo nefunguje / obmedzenia
1. Postupy zatiaľ platia iba pre **zmenové listy**. Objednávky a faktúry majú doterajšie schvaľovanie (objednávky s limitom, faktúry jedným krokom). Tabuľky sú pripravené na rozšírenie.
2. Schválená zmena sa zatiaľ **automaticky nepremieta** do rozpočtu ani do harmonogramu. Súhrn zmluvy a nový termín sa zobrazujú na záložke Zmeny. Väzbu na rozpočet tvorí kód položky.
3. Zmenové listy zatiaľ nie sú v PDF/XLSX reporte stavby a AI asistent ich zatiaľ nečíta.
4. Obrazovky neboli vyskúšané naživo so Supabase prihlásením.
