-- =====================================================================
-- Etapa 22: AI analýza fotiek zo stavby
--  * AI na fotke zo stavebného denníka navrhne možné nedostatky kvality a BOZP, popíše postup prác a materiál
--  * všetko sú iba NÁVRHY s mierou istoty (najviac 0,6); potvrdiť alebo zamietnuť ich môže iba človek s právom na kvalitu
--  * z potvrdeného návrhu vznikne nedostatok (quality.issues) – AI ho sama nikdy nevytvorí
--  * AI nepotvrdzuje statickú bezpečnosť ani zákonnú zhodu a neidentifikuje osoby
-- =====================================================================
CREATE TABLE ai.photo_analyses (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  photo_id uuid NOT NULL REFERENCES diary.photos (id) ON DELETE CASCADE,
  status text NOT NULL CHECK (status IN ('ok', 'error')),
  provider text NOT NULL CHECK (provider ~ '^[a-z_]{2,40}$'),
  model text CHECK (model IS NULL OR length(model) <= 200),
  summary text CHECK (summary IS NULL OR length(summary) <= 2000),
  message text CHECK (message IS NULL OR length(message) <= 1000),
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX photo_analyses_photo_idx ON ai.photo_analyses (photo_id, created_at DESC);

CREATE TABLE ai.photo_findings (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  analysis_id uuid NOT NULL REFERENCES ai.photo_analyses (id) ON DELETE CASCADE,
  position integer NOT NULL,
  category text NOT NULL CHECK (category IN ('safety', 'quality', 'progress', 'material', 'other')),
  label text NOT NULL CHECK (length(btrim(label)) BETWEEN 1 AND 200),
  description text CHECK (description IS NULL OR length(description) <= 2000),
  severity text CHECK (severity IS NULL OR severity IN ('low', 'medium', 'high', 'critical')),
  region jsonb CHECK (region IS NULL OR (jsonb_typeof(region) = 'object' AND length(region::text) <= 200)),
  confidence numeric(3, 2) NOT NULL CHECK (confidence BETWEEN 0 AND 0.6),
  status text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'confirmed', 'rejected')),
  issue_id uuid REFERENCES quality.issues (id) ON DELETE SET NULL,
  decided_by uuid REFERENCES core.users (id),
  decided_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (analysis_id, position),
  CHECK (issue_id IS NULL OR status = 'confirmed')
);
CREATE INDEX photo_findings_analysis_idx ON ai.photo_findings (analysis_id, position);
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON ai.photo_findings FOR EACH ROW EXECUTE FUNCTION core.audit_row();

-- Integrita: analýza patrí k fotke tej istej stavby; nález k analýze tej istej stavby; meniť sa smie iba rozhodnutie.
CREATE OR REPLACE FUNCTION ai.guard_photo_analysis() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM diary.photos p WHERE p.id = NEW.photo_id AND p.project_id = NEW.project_id
                   AND p.organization_id = NEW.organization_id AND p.status = 'ready') THEN
    RAISE EXCEPTION 'Fotka nepatrí k stavbe alebo ešte nie je nahratá.' USING ERRCODE = 'P0422';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard BEFORE INSERT ON ai.photo_analyses FOR EACH ROW EXECUTE FUNCTION ai.guard_photo_analysis();

CREATE OR REPLACE FUNCTION ai.guard_photo_finding() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NOT EXISTS (SELECT 1 FROM ai.photo_analyses a WHERE a.id = NEW.analysis_id AND a.project_id = NEW.project_id
                     AND a.organization_id = NEW.organization_id) THEN
      RAISE EXCEPTION 'Návrh nepatrí k analýze tejto stavby.' USING ERRCODE = 'P0422';
    END IF;
    NEW.status := 'proposed'; NEW.issue_id := NULL; NEW.decided_by := NULL; NEW.decided_at := NULL;
    RETURN NEW;
  END IF;
  IF NEW.issue_id IS DISTINCT FROM OLD.issue_id THEN
    IF OLD.issue_id IS NOT NULL THEN
      RAISE EXCEPTION 'Z návrhu už nedostatok vznikol.' USING ERRCODE = 'P0409';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM quality.issues i WHERE i.id = NEW.issue_id AND i.project_id = NEW.project_id) THEN
      RAISE EXCEPTION 'Nedostatok patrí k inej stavbe.' USING ERRCODE = 'P0422';
    END IF;
  END IF;
  IF OLD.issue_id IS NOT NULL AND NEW.status <> 'confirmed' THEN
    RAISE EXCEPTION 'Návrh, z ktorého vznikol nedostatok, už nemožno zamietnuť.' USING ERRCODE = 'P0409';
  END IF;
  IF NEW.status IS DISTINCT FROM OLD.status THEN
    NEW.decided_by := auth.uid();
    NEW.decided_at := CASE WHEN NEW.status = 'proposed' THEN NULL ELSE now() END;
  ELSE
    NEW.decided_by := OLD.decided_by; NEW.decided_at := OLD.decided_at;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard BEFORE INSERT OR UPDATE ON ai.photo_findings FOR EACH ROW EXECUTE FUNCTION ai.guard_photo_finding();

ALTER TABLE ai.photo_analyses ENABLE ROW LEVEL SECURITY;
ALTER TABLE ai.photo_findings ENABLE ROW LEVEL SECURITY;
-- Vidí, kto vidí stavebný denník; spustiť smie, kto smie používať AI; rozhoduje, kto smie zapisovať nedostatky.
CREATE POLICY photo_analyses_select ON ai.photo_analyses FOR SELECT USING (core.has_project_permission(project_id, 'diary.read'));
CREATE POLICY photo_analyses_insert ON ai.photo_analyses FOR INSERT WITH CHECK (
  created_by = auth.uid() AND core.has_permission(organization_id, 'ai.use') AND core.has_project_permission(project_id, 'diary.read'));
CREATE POLICY photo_findings_select ON ai.photo_findings FOR SELECT USING (core.has_project_permission(project_id, 'diary.read'));
CREATE POLICY photo_findings_insert ON ai.photo_findings FOR INSERT WITH CHECK (
  EXISTS (SELECT 1 FROM ai.photo_analyses a WHERE a.id = analysis_id AND a.created_by = auth.uid()
            AND a.created_at > now() - interval '10 minutes'));
CREATE POLICY photo_findings_update ON ai.photo_findings FOR UPDATE
  USING (core.has_project_permission(project_id, 'quality.write')) WITH CHECK (core.has_project_permission(project_id, 'quality.write'));
GRANT SELECT, INSERT ON ai.photo_analyses TO authenticated;
GRANT SELECT, INSERT ON ai.photo_findings TO authenticated;
GRANT UPDATE (status, issue_id) ON ai.photo_findings TO authenticated;
