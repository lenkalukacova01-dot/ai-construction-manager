-- =====================================================================
-- Etapa 3: projektová dokumentácia s verziami.
-- Súbory sú v S3-kompatibilnom úložisku (AWS S3, Supabase Storage S3,
-- MinIO). Databáza drží metadáta, kľúč objektu a kontrolné údaje.
-- Nahrávanie: 1) API vytvorí verziu v stave 'pending' a vráti podpísanú
-- URL, 2) prehliadač nahrá súbor priamo do úložiska, 3) API overí objekt
-- (veľkosť) a verziu označí 'ready'. Zmazať verziu nemožno, iba archivovať
-- celý dokument.
-- =====================================================================

CREATE SCHEMA documents;

CREATE TYPE documents.document_category AS ENUM (
  'contract', 'drawing', 'permit', 'technical_report', 'protocol', 'photo', 'invoice', 'correspondence', 'other');
CREATE TYPE documents.version_status AS ENUM ('pending', 'ready', 'failed');

CREATE TABLE documents.documents (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  title text NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 300),
  category documents.document_category NOT NULL DEFAULT 'other',
  description text CHECK (description IS NULL OR length(description) <= 2000),
  current_version_no integer CHECK (current_version_no IS NULL OR current_version_no > 0),
  record_status core.record_status NOT NULL DEFAULT 'active',
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  UNIQUE (organization_id, project_id, id)
);
CREATE INDEX documents_project_idx ON documents.documents (project_id, category) WHERE record_status = 'active';

CREATE TABLE documents.document_versions (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  document_id uuid NOT NULL,
  version_no integer NOT NULL CHECK (version_no > 0),
  storage_key text NOT NULL UNIQUE CHECK (storage_key ~ '^org/[0-9a-f-]{36}/projects/[0-9a-f-]{36}/documents/[0-9a-f-]{36}/'),
  file_name text NOT NULL CHECK (length(file_name) BETWEEN 1 AND 255 AND file_name !~ '[/\\\x00-\x1f]'),
  mime_type text NOT NULL CHECK (mime_type ~ '^[a-z]+/[a-z0-9.+-]+$'),
  size_bytes bigint NOT NULL CHECK (size_bytes > 0 AND size_bytes <= 104857600),
  checksum_sha256 text CHECK (checksum_sha256 IS NULL OR checksum_sha256 ~ '^[0-9a-f]{64}$'),
  status documents.version_status NOT NULL DEFAULT 'pending',
  change_note text CHECK (change_note IS NULL OR length(change_note) <= 1000),
  uploaded_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id, document_id)
    REFERENCES documents.documents (organization_id, project_id, id) ON DELETE RESTRICT,
  UNIQUE (document_id, version_no),
  CHECK ((status = 'ready') = (uploaded_at IS NOT NULL))
);

-- ---------------------------------------------------------------------
-- Triggery
-- ---------------------------------------------------------------------
CREATE TRIGGER stamp_creator BEFORE INSERT ON documents.documents FOR EACH ROW EXECUTE FUNCTION core.stamp_creator();
CREATE TRIGGER touch_row BEFORE UPDATE ON documents.documents FOR EACH ROW EXECUTE FUNCTION core.touch_row();
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON documents.documents
  FOR EACH ROW EXECUTE FUNCTION core.audit_row();
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON documents.document_versions
  FOR EACH ROW EXECUTE FUNCTION core.audit_row();

CREATE OR REPLACE FUNCTION documents.guard_document() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF NEW.project_id <> OLD.project_id THEN
    RAISE EXCEPTION 'Dokument nie je možné presunúť na iný projekt.' USING ERRCODE = 'P0422';
  END IF;
  IF NEW.current_version_no IS DISTINCT FROM OLD.current_version_no
     AND coalesce(current_setting('app.document_finalize', true), '') <> 'on' THEN
    RAISE EXCEPTION 'Aktuálna verzia sa nastavuje iba dokončením nahrávania.' USING ERRCODE = 'P0403';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_document BEFORE UPDATE ON documents.documents
  FOR EACH ROW EXECUTE FUNCTION documents.guard_document();

-- Verzie sú nemenné; jediná povolená zmena je pending -> ready/failed cez funkciu.
CREATE OR REPLACE FUNCTION documents.guard_version() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.status = 'ready' THEN
      RAISE EXCEPTION 'Nahratú verziu dokumentu nie je možné zmazať.' USING ERRCODE = 'P0409';
    END IF;
    RETURN OLD;
  END IF;
  IF TG_OP = 'INSERT' THEN
    NEW.created_by := coalesce(auth.uid(), NEW.created_by);
    NEW.created_at := now();
    NEW.status := 'pending';
    NEW.uploaded_at := NULL;
    NEW.checksum_sha256 := NULL;
    RETURN NEW;
  END IF;
  IF coalesce(current_setting('app.document_finalize', true), '') <> 'on' OR OLD.status <> 'pending'
     OR (to_jsonb(NEW) - 'status' - 'uploaded_at' - 'checksum_sha256')
        IS DISTINCT FROM (to_jsonb(OLD) - 'status' - 'uploaded_at' - 'checksum_sha256') THEN
    RAISE EXCEPTION 'Verziu dokumentu nie je možné meniť.' USING ERRCODE = 'P0409';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_version BEFORE INSERT OR UPDATE OR DELETE ON documents.document_versions
  FOR EACH ROW EXECUTE FUNCTION documents.guard_version();

-- ---------------------------------------------------------------------
-- Funkcie
-- ---------------------------------------------------------------------

-- Založí (ak treba) dokument a novú verziu v stave 'pending'. Vracia id a kľúč objektu.
CREATE OR REPLACE FUNCTION documents.begin_upload(
  p_project uuid, p_document uuid, p_title text, p_category documents.document_category,
  p_file_name text, p_mime text, p_size bigint, p_change_note text DEFAULT NULL)
RETURNS TABLE (document_id uuid, version_id uuid, version_no integer, storage_key text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  v_org uuid;
  v_doc uuid := p_document;
  v_ver uuid := extensions.gen_random_uuid();
  v_no integer;
  v_key text;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  SELECT organization_id INTO v_org FROM projects.projects WHERE id = p_project AND record_status = 'active';
  IF v_org IS NULL OR NOT core.has_project_permission(p_project, 'document.write') THEN
    RAISE EXCEPTION 'Na nahrávanie dokumentov tohto projektu nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF v_doc IS NULL THEN
    v_doc := extensions.gen_random_uuid();
    INSERT INTO documents.documents (id, organization_id, project_id, title, category)
    VALUES (v_doc, v_org, p_project, btrim(p_title), coalesce(p_category, 'other'));
  ELSE
    PERFORM 1 FROM documents.documents d
      WHERE d.id = v_doc AND d.project_id = p_project AND d.record_status = 'active' FOR UPDATE;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'Dokument neexistuje alebo je archivovaný.' USING ERRCODE = 'P0404';
    END IF;
  END IF;
  SELECT coalesce(max(v.version_no), 0) + 1 INTO v_no FROM documents.document_versions v WHERE v.document_id = v_doc;
  v_key := format('org/%s/projects/%s/documents/%s/v%s-%s', v_org, p_project, v_doc, v_no, v_ver);
  INSERT INTO documents.document_versions (id, organization_id, project_id, document_id, version_no, storage_key,
                                           file_name, mime_type, size_bytes, change_note)
  VALUES (v_ver, v_org, p_project, v_doc, v_no, v_key, p_file_name, lower(p_mime), p_size, p_change_note);
  RETURN QUERY SELECT v_doc, v_ver, v_no, v_key;
END $$;

-- Dokončenie nahrávania po overení objektu v úložisku (volá API).
CREATE OR REPLACE FUNCTION documents.finish_upload(p_version uuid, p_ok boolean, p_checksum text DEFAULT NULL)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v documents.document_versions;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  SELECT * INTO v FROM documents.document_versions WHERE id = p_version FOR UPDATE;
  IF v.id IS NULL OR NOT core.has_project_permission(v.project_id, 'document.write') THEN
    RAISE EXCEPTION 'Verzia neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF v.created_by IS DISTINCT FROM auth.uid() THEN
    RAISE EXCEPTION 'Nahrávanie môže dokončiť iba ten, kto ho začal.' USING ERRCODE = 'P0403';
  END IF;
  IF v.status <> 'pending' THEN
    RAISE EXCEPTION 'Nahrávanie tejto verzie už bolo ukončené.' USING ERRCODE = 'P0409';
  END IF;
  PERFORM set_config('app.document_finalize', 'on', true);
  IF p_ok THEN
    UPDATE documents.document_versions SET status = 'ready', uploaded_at = now(), checksum_sha256 = p_checksum
      WHERE id = v.id;
    UPDATE documents.documents SET current_version_no = greatest(coalesce(current_version_no, 0), v.version_no)
      WHERE id = v.document_id;
  ELSE
    UPDATE documents.document_versions SET status = 'failed' WHERE id = v.id;
  END IF;
  PERFORM set_config('app.document_finalize', '', true);
END $$;

-- Záznam o zobrazení/stiahnutí dokumentu (ak to má firma zapnuté).
CREATE OR REPLACE FUNCTION documents.log_download(p_version uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v documents.document_versions;
BEGIN
  SELECT * INTO v FROM documents.document_versions WHERE id = p_version;
  IF v.id IS NULL OR NOT core.has_project_permission(v.project_id, 'document.read') THEN
    RAISE EXCEPTION 'Verzia neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF EXISTS (SELECT 1 FROM core.organization_settings s WHERE s.organization_id = v.organization_id AND s.audit_document_views) THEN
    INSERT INTO core.audit_logs (organization_id, table_schema, table_name, record_id, action, new_values,
                                 actor_user_id, request_id, client_ip, user_agent)
    VALUES (v.organization_id, 'documents', 'document_versions', v.id::text, 'VIEW',
            jsonb_build_object('document_id', v.document_id, 'version_no', v.version_no, 'file_name', v.file_name),
            auth.uid(), nullif(current_setting('app.request_id', true), ''),
            nullif(current_setting('app.client_ip', true), ''), nullif(current_setting('app.user_agent', true), ''));
  END IF;
END $$;

-- ---------------------------------------------------------------------
-- RLS a práva
-- ---------------------------------------------------------------------
ALTER TABLE documents.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE documents.document_versions ENABLE ROW LEVEL SECURITY;

CREATE POLICY documents_select ON documents.documents FOR SELECT
  USING (core.has_project_permission(project_id, 'document.read'));
CREATE POLICY documents_update ON documents.documents FOR UPDATE
  USING (core.has_project_permission(project_id, 'document.write'))
  WITH CHECK (core.has_project_permission(project_id, 'document.write'));
CREATE POLICY document_versions_select ON documents.document_versions FOR SELECT
  USING (core.has_project_permission(project_id, 'document.read'));

REVOKE ALL ON ALL TABLES IN SCHEMA documents FROM anon, authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA documents FROM PUBLIC, anon;
GRANT USAGE ON SCHEMA documents TO authenticated, service_role;
GRANT SELECT ON documents.documents, documents.document_versions TO authenticated;
GRANT UPDATE (title, category, description, record_status) ON documents.documents TO authenticated;
GRANT EXECUTE ON FUNCTION
  documents.begin_upload(uuid, uuid, text, documents.document_category, text, text, bigint, text),
  documents.finish_upload(uuid, boolean, text), documents.log_download(uuid) TO authenticated;
