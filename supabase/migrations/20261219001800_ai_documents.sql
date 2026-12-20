-- =====================================================================
-- AI čítanie PDF: analýza projektovej dokumentácie a vyťaženie faktúr
--  * analýza sa viaže na konkrétnu verziu dokumentu (revíziu); vidí ju ten, kto vidí dokument (RLS dokumentov)
--  * každý vyťažený údaj je NÁVRH so zdrojom (strana, úryvok) a mierou spoľahlivosti; potvrdiť alebo zamietnuť
--    ho môže iba používateľ s právom zapisovať dokumentáciu stavby – AI nič nepotvrdzuje sama
-- =====================================================================
CREATE TABLE ai.document_analyses (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  project_id uuid NOT NULL,
  document_id uuid NOT NULL REFERENCES documents.documents (id) ON DELETE CASCADE,
  version_id uuid NOT NULL REFERENCES documents.document_versions (id) ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('technical', 'invoice')),
  status text NOT NULL CHECK (status IN ('ok', 'no_text', 'error')),
  method text NOT NULL CHECK (method IN ('rules', 'ai_text', 'ai_vision')),
  provider text NOT NULL,
  model text,
  page_count integer,
  text_chars integer,
  summary text CHECK (summary IS NULL OR length(summary) <= 4000),
  result jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(result) = 'object'),
  message text CHECK (message IS NULL OR length(message) <= 1000),
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL DEFAULT auth.uid() REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX document_analyses_doc_idx ON ai.document_analyses (document_id, created_at DESC);
ALTER TABLE ai.document_analyses ENABLE ROW LEVEL SECURITY;
CREATE POLICY analyses_select ON ai.document_analyses FOR SELECT USING (
  EXISTS (SELECT 1 FROM documents.documents d WHERE d.id = document_analyses.document_id));
CREATE POLICY analyses_insert ON ai.document_analyses FOR INSERT WITH CHECK (
  created_by = auth.uid() AND core.has_permission(organization_id, 'ai.use')
  AND EXISTS (SELECT 1 FROM documents.document_versions v
              WHERE v.id = document_analyses.version_id AND v.document_id = document_analyses.document_id
                AND v.project_id = document_analyses.project_id AND v.organization_id = document_analyses.organization_id));
GRANT SELECT, INSERT ON ai.document_analyses TO authenticated;   -- výsledok analýzy je nemenný

CREATE TABLE ai.findings (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  project_id uuid NOT NULL,
  analysis_id uuid NOT NULL REFERENCES ai.document_analyses (id) ON DELETE CASCADE,
  position integer NOT NULL,
  category text NOT NULL CHECK (length(category) BETWEEN 1 AND 60),
  label text NOT NULL CHECK (length(label) BETWEEN 1 AND 200),
  value text NOT NULL CHECK (length(value) BETWEEN 1 AND 2000),
  page integer CHECK (page IS NULL OR page > 0),
  excerpt text CHECK (excerpt IS NULL OR length(excerpt) <= 600),
  confidence numeric(3,2) CHECK (confidence IS NULL OR confidence BETWEEN 0 AND 1),
  source_verified boolean NOT NULL DEFAULT false,
  status text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'confirmed', 'rejected')),
  decided_by uuid REFERENCES core.users (id),
  decided_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX findings_analysis_idx ON ai.findings (analysis_id, position);

-- Nový návrh je vždy "navrhnutý"; rozhodnutie sa opečiatkuje menom a časom.
CREATE OR REPLACE FUNCTION ai.guard_finding() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    NEW.status := 'proposed'; NEW.decided_by := NULL; NEW.decided_at := NULL;
    RETURN NEW;
  END IF;
  IF NEW.status IS DISTINCT FROM OLD.status THEN
    NEW.decided_by := CASE WHEN NEW.status = 'proposed' THEN NULL ELSE auth.uid() END;
    NEW.decided_at := CASE WHEN NEW.status = 'proposed' THEN NULL ELSE now() END;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_finding BEFORE INSERT OR UPDATE ON ai.findings FOR EACH ROW EXECUTE FUNCTION ai.guard_finding();

ALTER TABLE ai.findings ENABLE ROW LEVEL SECURITY;
CREATE POLICY findings_select ON ai.findings FOR SELECT USING (
  EXISTS (SELECT 1 FROM ai.document_analyses a WHERE a.id = findings.analysis_id));
CREATE POLICY findings_insert ON ai.findings FOR INSERT WITH CHECK (
  EXISTS (SELECT 1 FROM ai.document_analyses a WHERE a.id = findings.analysis_id AND a.created_by = auth.uid()
            AND a.organization_id = findings.organization_id AND a.project_id = findings.project_id));
CREATE POLICY findings_update ON ai.findings FOR UPDATE
  USING (core.has_project_permission(project_id, 'document.write'))
  WITH CHECK (core.has_project_permission(project_id, 'document.write'));
GRANT SELECT, INSERT ON ai.findings TO authenticated;
GRANT UPDATE (status, decided_by, decided_at) ON ai.findings TO authenticated;

-- Rozhodnutia o návrhoch AI patria do auditu.
CREATE TRIGGER audit_row AFTER UPDATE ON ai.findings FOR EACH ROW EXECUTE FUNCTION core.audit_row();
