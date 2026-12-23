# Etapa 43: spojenie aplikácie von

Aplikácia posiela doklady von z firmy, sama upozorní na to, čo treba urobiť, a dá účtovníčke podklady jedným kliknutím.

## Čo pribudlo

- **Poslať** pri vydanej faktúre, schválenej objednávke, novej pozvánke a odkaze na stavebný denník: e-mail, SMS, WhatsApp alebo iba odkaz.
  Text je predvyplnený a dá sa upraviť. SMS a WhatsApp odošle človek zo svojho telefónu (pri počítači naskenuje QR kód firemným mobilom).
  Pri doklade ostáva história: komu, kedy, kto, či bol odkaz otvorený.
- **Dodávateľ potvrdí termín** cez odkaz bez prihlásenia. Môže navrhnúť iný termín; autor objednávky dostane upozornenie. Objednávku mení iba firma.
- **Kontakty** firmy (Nastavenia firmy) a stavby (Prehľad stavby). Nového príjemcu si aplikácia vie zapamätať rovno pri odosielaní.
- **Čaká na mňa**: objednávky, faktúry, zmenové listy, hodiny, neprítomnosti, preloženia, sklad, inventúry, denníky a úlohy na jednej obrazovke.
- **Upozornenia**: nová, zmenená, dokončená, blížiaca sa a zmeškaná úloha; faktúra na schválenie, 3 dni pred splatnosťou a každých 14 dní po nej;
  chýbajúci alebo nepodpísaný denník za včera (iba stavby v realizácii); vrátené a neschválené hodiny.
- **Exporty**: faktúry a cash flow v Exceli, objednávka v PDF, mesačný ZIP pre účtovníčku (faktúry, rekapitulácia DPH, úhrady, dochádzka,
  neprítomnosti a PDF vydaných faktúr). Každý export sa zapíše do auditu.
- **PAY by square** QR kód na vydanej neuhradenej faktúre, ak má firma vyplnený IBAN.

## Zapnutie firemnej pošty

V premenných prostredia servera (Vercel → Settings → Environment Variables, Production):

| Premenná | Hodnota pre Websupport |
|---|---|
| `ACM_SMTP_HOST` | `smtp.m1.websupport.sk` |
| `ACM_SMTP_PORT` | `465` |
| `ACM_SMTP_SECURITY` | `ssl` |
| `ACM_SMTP_USERNAME` | adresa schránky |
| `ACM_SMTP_FROM` | `Názov firmy <adresa schránky>` |
| `ACM_SMTP_PASSWORD` | heslo schránky; zadá ho iba majiteľ schránky priamo vo Verceli |

Po zmene treba nové nasadenie. Kým heslo chýba, aplikácia e-maily neposiela a pri „Poslať“ otvorí poštový program používateľa.
E-mail odíde hneď po akcii; neúspešný sa skúsi znova pri ďalšej akcii alebo pri dennej úlohe. Odpoveď príjemcu príde tomu, kto správu poslal.

## Bezpečnosť

- Odoslaný dokument je snímka PDF s platnosťou 60 dní. V databáze je iba odtlačok odkazu; po skončení platnosti sa PDF zmaže.
- Kto smie poslať, rozhoduje databáza rovnakými oprávneniami ako pri doklade. Na odkaz odpovie dodávateľ iba raz.
- Najviac 100 e-mailov von za deň na firmu.

## Technicky

- Migrácia `20261219004300_outbound_notifications.sql` (schéma `outbound`). **Treba ju spustiť v Supabase pred nasadením kódu.**
- Denné upozornenia spúšťa existujúca úloha (na bezplatnom Verceli raz denne ráno).

## Čo nie je súčasťou

- Elektronická faktúra cez digitálneho poštára a priamy import do KROS alebo MRP.
- Automatické SMS bez potvrdenia človekom.
