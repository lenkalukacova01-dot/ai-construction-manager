# Etapa 32 – Vozový park a mechanizácia (fázy 1 až 3)

## Fáza 1: analýza a návrh

Aplikácia ostáva jedna: FastAPI (`apps/api`), Next.js (`apps/web`), PostgreSQL so zabezpečením na úrovni riadkov. Využili sa existujúce
tabuľky firiem, používateľov, rolí, zamestnancov, projektov, nákladov (`controlling.cost_entries`), auditu, upozornení a súborov.
Pribudla iba schéma `fleet`. Vozidlá, vodiči ani stavby sa nikde neduplikujú: vodič je zamestnanec a stavba je existujúci projekt.

## Čo bolo vytvorené a funguje

- **Vozidlá a stroje:** karta so všetkými požadovanými údajmi, 8 kategórií, pridelenie stavbe a vodičovi s históriou, fotografie a dokumenty, vyradenie bez zmazania histórie.
- **GPS zariadenia:** mapovanie IMEI na vozidlo, token zariadenia alebo brány, webhook/API, Traccar, import CSV, samostatný most pre MQTT a Teltonika TCP (`tools/gps-bridge`).
- **Kontrola údajov:** duplicity, budúci alebo príliš starý čas, neplatné súradnice, nereálny skok a rýchlosť, výpadky. Odmietnuté údaje vidí správca aj s dôvodom.
- **Mapa:** stav jazda / stojí / vypnuté / offline farbou aj textom, filtre, vyhľadávanie, trasa za obdobie, obnova každých 20 sekúnd.
- **Kniha jázd:** automatické rozpoznanie, ručný zápis, účel, stavba, oprava s dôvodom a históriou, denný, týždenný a mesačný prehľad, export CSV.
- **Porovnanie kilometrov:** GPS, tachometer a údaj vodiča; väčší rozdiel sa označí na preverenie.
- **Palivo:** tankovanie s bločkom, spotreba medzi plnými nádržami na 100 km a motohodinu, hladina zo senzora, porovnanie dokladu so senzorom, pokles, nezapísané a neobvyklé tankovanie.
- **Servis:** termíny podľa dátumu, km a motohodín, opakovanie, náklad po dokončení, poruchy od vodiča.
- **Ekonomika:** náklady podľa druhu, cena za km a motohodinu, využitie, prestoje, mesiace. Rozdelenie nákladu na stavby ručne alebo návrhom podľa km či motohodín; suma sa objaví v nákladoch stavby.
- **Moje vozidlo:** vodič vidí iba svoje vozidlo, jazdy a tankovania a pravidlá spracúvania polohy.

## Databáza

Migrácie `20261219003200_fleet_stock_enums.sql` a `20261219003300_fleet.sql`: 21 tabuliek schémy `fleet`, 9 oprávnení, rola *Správca vozového parku*
a väzba `controlling.cost_entries.fleet_allocation_id`. Náklad, ktorý príde na prijatej faktúre, sa označí a do stavby sa nezapíše druhýkrát.

## GDPR a oprávnenia

- Príjem polôh sa nedá zapnúť bez účelu, právneho základu a dátumu informovania pracovníkov.
- Poloha mimo prevádzkového času sa neukladá. Výnimka platí iba pre stroje, nie pre osobné autá.
- Podrobné polohy sa mažú po nastavenej dobe (predvolene 90 dní), miesta jázd po 365 dňoch; kilometre ostávajú.
- Každé zobrazenie mapy, histórie a trasy sa zapisuje do auditu. Vodič potvrdzuje aktuálnu verziu informácie.
- Upozornenia opisujú nezrovnalosť v údajoch a neuvádzajú meno osoby.
- Token zariadenia je v databáze iba ako odtlačok SHA-256.

## Testy

`tests/test_fleet.py` (8) a `tests/test_gps_bridge.py` (5) proti skutočnej databáze: príjem, duplicity, trasa a kilometre, palivo a senzor, servis, náklady stavby,
roly, oddelenie firiem, uchovávanie, súbory, dekódovanie paketov podľa dokumentácie výrobcu. Obrazovky boli prejdené v prehliadači Chromium na počítači aj v rozmere mobilu.

## Nájdené a opravené chyby

- Tankovanie zapísané spätne pred prvým pridelením vozidla sa nepriradilo žiadnej stavbe; použije sa súčasná stavba.
- Časy na serveri sa zobrazovali v UTC; všetky sa teraz zobrazujú v slovenskom čase.
- Na mobile sa dalo dostať iba k prvým piatim modulom; pribudla ponuka „Viac“.

## Čo ešte nefunguje alebo treba pripojiť

- **Skutočné zariadenie:** overené bolo simulovanými údajmi a ukážkovými paketmi výrobcu, nie fyzickou GPS jednotkou.
- **Mapový podklad** je OpenStreetMap. V testovacom prostredí nie je dostupný, preto sa overili iba polohy a trasa. Pri väčšej prevádzke treba platený mapový server (`NEXT_PUBLIC_MAP_TILE_URL`).
- **MQTT a TCP** potrebujú vlastný server s verejnou adresou, Vercel ich neumožňuje. MQTT časť nebola skúšaná so skutočným brokerom.
- Čísla údajov o palive a motohodinách sa líšia podľa modelu Teltonika a treba ich doplniť pri pripojení.
- Denná kontrola (termíny, výpadky, mazanie) beží raz denne s existujúcou plánovanou úlohou.
- Začiatok a koniec jazdy sú súradnice, kým ich niekto nedoplní názvom; vyhľadávanie adries nie je zapojené.
