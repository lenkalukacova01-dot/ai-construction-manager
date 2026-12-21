-- =====================================================================
-- Etapa 27: text z dokumentácie (PDF, Word, Excel, CSV/TXT, ZIP, DXF) a vyhľadávanie s citáciou zdroja.
--  * text sa ukladá po častiach (strana, hárok, súbor v ZIP …) ku konkrétnej verzii dokumentu,
--  * vidí ho iba ten, kto vidí dokument (RLS dokumentov) – vyhľadávanie ani AI odpoveď neobídu oprávnenia,
--  * text je odvodený údaj: dá sa kedykoľvek znova vytvoriť zo súboru, preto ho smie obnoviť každý, kto dokument vidí,
--  * vyhľadáva sa bez diakritiky (normalizovaný text pripraví aplikácia) a s predponami slov.
-- =====================================================================

CREATE TABLE documents.text_index (
  version_id uuid PRIMARY KEY REFERENCES documents.document_versions (id) ON DELETE CASCADE,
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  document_id uuid NOT NULL REFERENCES documents.documents (id) ON DELETE CASCADE,
  format text NOT NULL CHECK (format ~ '^[a-z0-9_]{2,20}$'),
  status text NOT NULL CHECK (status IN ('ok', 'no_text', 'unsupported', 'error')),
  parts integer NOT NULL DEFAULT 0 CHECK (parts >= 0),
  chars integer NOT NULL DEFAULT 0 CHECK (chars >= 0),
  message text CHECK (message IS NULL OR length(message) <= 1000),
  indexed_at timestamptz NOT NULL DEFAULT now(),
  indexed_by uuid REFERENCES core.users (id) DEFAULT auth.uid(),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX text_index_project_idx ON documents.text_index (project_id);

CREATE TABLE documents.text_chunks (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  version_id uuid NOT NULL REFERENCES documents.text_index (version_id) ON DELETE CASCADE,
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  document_id uuid NOT NULL,
  chunk_no integer NOT NULL CHECK (chunk_no >= 1),
  location text NOT NULL CHECK (length(location) BETWEEN 1 AND 300),
  page integer CHECK (page IS NULL OR page > 0),
  content text NOT NULL CHECK (length(content) BETWEEN 1 AND 6000),
  -- Malé písmená bez diakritiky, znak po znaku zarovnané s content (na zvýraznenie úryvku).
  norm text NOT NULL CHECK (length(norm) = length(content)),
  search tsvector GENERATED ALWAYS AS (to_tsvector('simple'::regconfig, norm)) STORED,
  UNIQUE (version_id, chunk_no)
);
CREATE INDEX text_chunks_search_idx ON documents.text_chunks USING gin (search);
CREATE INDEX text_chunks_project_idx ON documents.text_chunks (project_id);

-- Údaje (organizácia, stavba, dokument) sa doplnia z verzie – klient ich nemôže podvrhnúť.
CREATE OR REPLACE FUNCTION documents.stamp_text_index() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v documents.document_versions;
BEGIN
  SELECT * INTO v FROM documents.document_versions WHERE id = NEW.version_id;
  IF v.id IS NULL OR v.status <> 'ready' THEN
    RAISE EXCEPTION 'Verzia dokumentu nie je nahratá.' USING ERRCODE = 'P0409';
  END IF;
  NEW.organization_id := v.organization_id; NEW.project_id := v.project_id; NEW.document_id := v.document_id;
  NEW.indexed_at := now(); NEW.indexed_by := auth.uid();
  RETURN NEW;
END $$;
CREATE TRIGGER stamp BEFORE INSERT ON documents.text_index FOR EACH ROW EXECUTE FUNCTION documents.stamp_text_index();

CREATE OR REPLACE FUNCTION documents.stamp_text_chunk() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE t documents.text_index;
BEGIN
  SELECT * INTO t FROM documents.text_index WHERE version_id = NEW.version_id;
  NEW.organization_id := t.organization_id; NEW.project_id := t.project_id; NEW.document_id := t.document_id;
  RETURN NEW;
END $$;
CREATE TRIGGER stamp BEFORE INSERT ON documents.text_chunks FOR EACH ROW EXECUTE FUNCTION documents.stamp_text_chunk();

ALTER TABLE documents.text_index ENABLE ROW LEVEL SECURITY;
ALTER TABLE documents.text_chunks ENABLE ROW LEVEL SECURITY;

CREATE POLICY text_index_select ON documents.text_index FOR SELECT USING (core.has_project_permission(project_id, 'document.read'));
CREATE POLICY text_index_insert ON documents.text_index FOR INSERT WITH CHECK (
  EXISTS (SELECT 1 FROM documents.document_versions v WHERE v.id = version_id));
CREATE POLICY text_index_delete ON documents.text_index FOR DELETE USING (core.has_project_permission(project_id, 'document.read'));
CREATE POLICY text_chunks_select ON documents.text_chunks FOR SELECT USING (core.has_project_permission(project_id, 'document.read'));
CREATE POLICY text_chunks_insert ON documents.text_chunks FOR INSERT WITH CHECK (
  EXISTS (SELECT 1 FROM documents.text_index t WHERE t.version_id = text_chunks.version_id AND t.indexed_by = auth.uid()));

GRANT SELECT, DELETE, INSERT (version_id, format, status, parts, chars, message) ON documents.text_index TO authenticated;
GRANT SELECT, INSERT (version_id, chunk_no, location, page, content, norm) ON documents.text_chunks TO authenticated;
