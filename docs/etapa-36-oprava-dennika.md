# Etapa 36: Oprava podpísaného denníka do 7 dní

Ak sa v podpísanom dennom zázname niečo zapíše zle, dá sa to opraviť ešte **7 dní od podpisu**.

## Ako to funguje

1. Na podpísanom zázname je karta **Oprava podpísaného záznamu** s termínom, dokedy sa dá opravovať.
2. Upravia sa údaje, uvedie sa **dôvod opravy** a záznam sa **znova podpíše rukou**.
3. Pôvodné znenie aj s pôvodným podpisom zostáva v **Histórii opráv** pri zázname.
4. Po 7 dňoch sa záznam uzamkne natrvalo a dá sa už iba doplniť (doplnok).

## Pravidlá

- Opraviť môže iba ten, kto smie denník podpisovať (oprávnenie `diary.sign`).
- Lehota sa počíta od **prvého** podpisu. Ďalšia oprava ju nepredlžuje.
- Záznam je po celý čas podpísaný: oprava a nový podpis sa uložia naraz.
- Podpísaný záznam sa nedá zmazať a jeho históriu nemožno meniť.
- PDF denníka (aj cez zdieľací odkaz) pri opravenom zázname uvedie, kto, kedy a prečo ho opravil.
- Platí to aj pre záznamy podpísané pred touto etapou, ak od podpisu neuplynulo 7 dní.

## Technicky

- Migrácia `20261219003700_diary_corrections.sql`: tabuľka `diary.revisions`, funkcie `diary.correct_entry` a `diary.correctable_until`.
- API: `POST /diary/{id}/correct` (zmenené polia, `version`, `reason`, `signature`); záznam vracia `can_correct` a `correctable_until`, detail aj `revisions`.
- Migráciu treba spustiť v Supabase **pred** nasadením kódu.
