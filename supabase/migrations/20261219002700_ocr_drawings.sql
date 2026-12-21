-- =====================================================================
-- Etapa 28: OCR naskenovaných PDF a obrázkov, čítanie DWG (prevodom na DXF) a prehľad výkresu.
--  * pri texte z OCR sa ukladá, akým spôsobom vznikol (Tesseract na serveri alebo AI model s obrázkami),
--    koľko strán sa prečítalo a priemerná istota rozpoznania – OCR text môže obsahovať chyby,
--  * prehľad výkresu (mierka, číslo výkresu, miestnosti a plochy, počty blokov) je odvodený iba z textov
--    a blokov uložených vo výkrese; nič sa nedopočítava ani nedomýšľa,
--  * stĺpce smie zapísať iba ten, kto text indexuje (rovnaké pravidlá ako v etape 27).
-- =====================================================================

ALTER TABLE documents.text_index
  ADD COLUMN ocr_engine text CHECK (ocr_engine IS NULL OR ocr_engine IN ('tesseract', 'ai')),
  ADD COLUMN ocr_provider text CHECK (ocr_provider IS NULL OR ocr_provider ~ '^[a-z0-9_-]{2,40}$'),
  ADD COLUMN ocr_pages integer CHECK (ocr_pages IS NULL OR ocr_pages >= 0),
  ADD COLUMN ocr_confidence numeric(5, 2) CHECK (ocr_confidence IS NULL OR ocr_confidence BETWEEN 0 AND 100),
  ADD COLUMN drawing jsonb CHECK (drawing IS NULL OR (jsonb_typeof(drawing) = 'object' AND pg_column_size(drawing) <= 200000)),
  ADD CONSTRAINT text_index_ocr_consistent CHECK ((ocr_engine IS NULL) = (ocr_pages IS NULL));

GRANT INSERT (ocr_engine, ocr_provider, ocr_pages, ocr_confidence, drawing) ON documents.text_index TO authenticated;

-- Oprava z etapy 27: parser PostgreSQL bral „2026/118“ alebo „C30/37“ ako jedno slovo (cestu k súboru), takže sa
-- čísla faktúr a výkresov s lomkou nedali nájsť. Vyhľadávací vektor sa teraz tvorí z rovnakých slov [a-z0-9]+
-- ako dopyt v aplikácii (doc_text.query_tokens).
DROP INDEX documents.text_chunks_search_idx;
ALTER TABLE documents.text_chunks DROP COLUMN search;
ALTER TABLE documents.text_chunks ADD COLUMN search tsvector
  GENERATED ALWAYS AS (to_tsvector('simple'::regconfig, regexp_replace(norm, '[^a-z0-9]+', ' ', 'g'))) STORED;
CREATE INDEX text_chunks_search_idx ON documents.text_chunks USING gin (search);
