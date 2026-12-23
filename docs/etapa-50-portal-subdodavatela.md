# Etapa 50: portál subdodávateľa

Migrácia `20261219004800_supplier_portal.sql` (treba ju použiť pred nasadením kódu, po migrácii 4700).
Obrazovka: stavba, **Portály**, **Subdodávatelia**. Portál spravuje ten, kto má oprávnenie `diary.share`.

- **Firma vidí:** nedostatky, za ktoré zodpovedá (aj s fotkami), a činnosti a dokumenty, ktoré jej niekto vybral. Objednávky s cenami vidí iba odkaz, ktorý to má povolené.
- **Nevidí:** iných dodávateľov, rozpočet, faktúry, zmluvy, korešpondenciu, návrhy objednávok ani interné popisy činností.
- **Odpovede:** nedostatok je odstránený alebo termín odstránenia, pri objednávke termín dodania. Zodpovední ľudia dostanú upozornenie. Stav nedostatku ani objednávky odpoveď nemení, o tom rozhoduje firma.
- **Dokument** sa vždy otvorí v platnej verzii (na rozdiel od portálu investora, kde ostáva vybraná verzia).
- **Odkazy:** patria jednej firme na jednej stavbe, dajú sa hneď zrušiť a v databáze je iba odtlačok. Odkaz investora portál subdodávateľa neotvorí a naopak.
- Z jedného odkazu sa dá odoslať najviac 30 odpovedí za deň.
