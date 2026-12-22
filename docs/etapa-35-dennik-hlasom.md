# Etapa 35 – denník hlasom

Dátum: 22. 12. 2026

## Čo bolo vytvorené

- Pri novom dennom zázname sa vyberá **Nadiktovať** alebo **Písať ručne**. Ručný formulár je bez zmeny a prepnutím sa rozpísaný text nestratí.
- Postup diktovania: reč → text, ktorý sa dá opraviť → návrh zápisu → uloženie po potvrdení. Do potvrdenia sa nič nezapíše.
- Návrh vyplní kolónky denníka, úlohy a chýbajúci materiál. Chýbajúci materiál sa uloží ako úloha „Objednať materiál: …“ s vysokou
  prioritou. Objednávka sa nevytvára, lebo potrebuje dodávateľa a cenu.
- Podľa stavu dňa sa vytvorí nový záznam, text sa pripojí k nepodpísanému záznamu, alebo sa k podpísanému zapíše doplnok.
- Záznam a úlohy sa ukladajú jednou transakciou. Ak sa záznam medzitým zmenil, uloženie sa odmietne a návrh zostane na obrazovke.

## Kto prepisuje reč

| Nastavenie AI firmy | Prepis reči | Rozdelenie do kolónok | Ukrajinčina |
|---|---|---|---|
| skúšobný režim, vypnutá AI | prehliadač | pravidlá podľa kľúčových slov | nie |
| OpenAI, Mistral, Groq, Gemini | poskytovateľ | jazykový model | áno, zápis je po slovensky |
| OpenRouter, Ollama | prehliadač | jazykový model | áno, ak ju vie prehliadač |

- Modely na prepis: OpenAI `gpt-transcribe`, Mistral `voxtral-mini-latest`, Groq `whisper-large-v3`, Gemini bežný model z nastavenia.
- Prepis aj návrh sa počítajú do limitov AI (dve úlohy na jeden diktát) a sú v audite AI ako `diary_voice`.
- Jedna nahrávka má najviac 2 minúty, diktovať sa dá opakovane. Nahrávka ani pôvodný prepis sa v aplikácii neukladajú.
- Prehliadač môže pri rozpoznávaní poslať zvuk svojmu výrobcovi. Upozornenie je pod diktovacím oknom.

## Ochrana pred chybami

- Na počet pracovníkov a množstvo materiálu, ktoré v diktáte nezazneli, návrh od AI upozorní. Takú teplotu vynechá.
- Pri výpadku AI sa slovenský text rozdelí podľa pravidiel. Ukrajinský zostane v okne, nepreložený sa neuloží.
- Pri výpadku prepisu ostane nahrávka v okne a dá sa odoslať znova.

## API a databáza

`GET /projects/{id}/diary/voice`, `GET …/voice/target`, `POST …/voice/transcribe`, `…/propose`, `…/save`. Oprávnenia sú rovnaké ako pri
ručnom zápise a úlohách. Etapa nemá žiadnu migráciu. Hlavička `Permissions-Policy` povoľuje mikrofón iba vlastnej stránke.

## Čo nie je overené

- Skutočné rozpoznávanie slovenskej a ukrajinskej reči a presnosť na hlučnej stavbe. V testoch boli odpovede poskytovateľov aj
  rozpoznávanie v prehliadači simulované.
- Fyzický telefón, najmä iPhone.
