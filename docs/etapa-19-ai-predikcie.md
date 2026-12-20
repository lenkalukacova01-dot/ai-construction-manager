# Etapa 19 – AI predikcia oneskorenia a prekročenia nákladov (+ kódy z nahraného rozpočtu)

Stav: **funkčné a otestované lokálne** (API 69/69 testov, web tsc + eslint + produkčný build). Iba lokálne, nič nebolo
odoslané na GitHub.

## Kódy z nahraného rozpočtu (na požiadanie)
- Napojenie na ÚRS/Cenkros sa nerobí. Kódy položiek zostávajú presne také, aké sú v nahranom rozpočte (import ich nemení).
- Cenové podklady teraz párujú **najprv podľa rovnakého kódu**: položky schválených rozpočtov iných stavieb a riadky
  objednávok a faktúr s rovnakým kódom rozpočtu. Až keď cena s rovnakým kódom neexistuje, použije sa podobný názov.
  Pri položke je uvedené, či je párovaná podľa kódu alebo názvu.
- S rovnakými kódmi ďalej pracujú náklady, objednávky, faktúry, harmonogram (kód rozpočtu pri činnosti) aj predikcia.

## Predikcia (záložka stavby „Predikcia“)
**Termín**
- Rozpracovaná činnosť: tempo (percentá za deň od skutočného začiatku) sa premietne do jej konca.
- Nezačatá činnosť po plánovanom začiatku sa posunie na dnešok. Posuny sa prenesú cez závislosti harmonogramu
  (výpočet kritickej cesty z etapy 8).
- Výsledok: predpokladané dokončenie, oneskorenie oproti plánu, základnému plánu a zmluvnému termínu stavby, postup
  k dnešku oproti plánu (index), hlavné príčiny s dôvodom (napr. „postup 50 % namiesto plánovaných 100 %“, „nezačatá,
  mala začať pred 10 dňami“, kritická cesta).

**Náklady**
- Kód rozpočtu s postupom prác (činnosti harmonogramu s rovnakým kódom): skutočné náklady ÷ postup. Nikdy to nie je
  menej ako skutočnosť + nevyfakturované objednávky.
- Kód bez postupu: väčšie z plánu a skutočnosti + nevyfakturovaných objednávok.
- Náklady a objednávky bez kódu idú do prognózy celou sumou.
- Výsledok: predpokladané náklady, prekročenie v € a %, predpokladaná marža z ceny diela, nákladový index, položky
  s prekročením a metóda pri každej.

**Riziko a spoľahlivosť**
- Riziko termínu: vysoké pri oneskorení nad 14 dní, stredné pri akomkoľvek oneskorení.
- Riziko nákladov: vysoké pri zápornej marži alebo prekročení nad 10 %.
- Spoľahlivosť sa určí podľa toho, pri akom podiele prác (alebo plánovaných nákladov) je známy skutočný postup.
- Postup a vzorce sú vypísané priamo na stránke. Predikcia je odhad na riadenie rizík, nie záväzný termín ani rozpočet.

## API a bezpečnosť
- `GET /projects/{id}/ai-forecast`. Bez novej tabuľky, číta sa pod RLS používateľa.
- Predikcia termínu vyžaduje prístup k harmonogramu a predikcia nákladov prístup k ekonomike stavby
  (`controlling.read`). Objednávky sa započítajú iba používateľovi s prístupom k objednávkam.
- Subdodávateľ uvidí nanajvýš termín, nikdy náklady. Cudzia firma dostane 404.

## Testy (`tests/test_ai_forecast.py`, 3 nové; spolu 69 passed)
- Model termínu s ručne prepočítanými dátumami: tempo 2,5 %/deň, posun nástupcu cez závislosť, nezačatá činnosť,
  zmluvný termín, index 0,33, spoľahlivosť, činnosť v termíne.
- Model nákladov s presnými sumami: 3000 ÷ 50 % = 6000, skutočnosť + objednávky = 7000, náklady bez kódu, marža
  −2600, nákladový index 0,67, pokrytie postupom 40 %.
- Celý tok cez API (harmonogram, schválený rozpočet, náklady): oneskorenie 10 dní, prognóza 17 000 €, oprávnenia.
  Cenové podklady podľa kódu majú prednosť pred podobným názvom.

## Čo nie je hotové
- Predikcia nepoužíva štatistiku z ukončených stavieb (na to zatiaľ chýbajú historické dáta). Model je lineárny podľa
  tempa a postupu.
- Počasie, sviatky a pracovný kalendár sa neberú do úvahy (harmonogram počíta v kalendárnych dňoch).
- Zostáva z MVP 4: analýza fotiek zo stavby a BIM.
