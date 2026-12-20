-- =====================================================================
-- Kvalita a BOZP
--  * šablóny kontrolných zoznamov, kontroly (kontrolný deň, vstupná kontrola materiálu, kontrola konštrukcie,
--    zakrývané práce, BOZP kontrola) s položkami ok / nevyhovuje / netýka sa
--  * nedostatky (vady): zodpovedná osoba, termín, nápravné opatrenie, odstránenie → overenie inou osobou
--  * BOZP: školenia na stavbe (zápis do personálnych dokladov s platnosťou), hlásenia nebezpečenstva,
--    skoronehody, úrazy (citlivé údaje iba pre oprávnených), porušenia OOPP
--  * prílohy (fotky, PDF) k nedostatkom a udalostiam v S3
-- =====================================================================
CREATE SCHEMA IF NOT EXISTS quality;

CREATE TYPE quality.inspection_kind AS ENUM ('inspection_day', 'material_entry', 'structure', 'covered_work', 'safety', 'handover', 'other');
CREATE TYPE quality.item_result AS ENUM ('ok', 'nok', 'na');
CREATE TYPE quality.issue_status AS ENUM ('open', 'resolved', 'verified', 'cancelled');
CREATE TYPE quality.severity AS ENUM ('low', 'medium', 'high', 'critical');
CREATE TYPE quality.incident_kind AS ENUM ('hazard', 'near_miss', 'injury', 'ppe_violation', 'other');

-- ---------------------------------------------------------------------
-- Oprávnenia
-- ---------------------------------------------------------------------
INSERT INTO core.permissions (code, module, description, is_sensitive) VALUES
  ('quality.read.assigned',    'quality', 'Vidieť kontroly a nedostatky na pridelených stavbách', false),
  ('quality.read.all',         'quality', 'Vidieť kontroly a nedostatky na všetkých stavbách', false),
  ('quality.write.assigned',   'quality', 'Vykonávať kontroly a evidovať nedostatky na pridelených stavbách', false),
  ('quality.write.all',        'quality', 'Vykonávať kontroly a evidovať nedostatky na všetkých stavbách', false),
  ('quality.verify.assigned',  'quality', 'Overovať odstránenie nedostatkov na pridelených stavbách', false),
  ('quality.verify.all',       'quality', 'Overovať odstránenie nedostatkov na všetkých stavbách', false),
  ('quality.templates.manage', 'quality', 'Spravovať šablóny kontrolných zoznamov', false),
  ('safety.report.assigned',   'safety', 'Hlásiť nebezpečenstvo a udalosti na pridelených stavbách', false),
  ('safety.read.assigned',     'safety', 'Vidieť BOZP záznamy pridelených stavieb', false),
  ('safety.read.all',          'safety', 'Vidieť BOZP záznamy všetkých stavieb', false),
  ('safety.manage.assigned',   'safety', 'Viesť školenia a uzatvárať BOZP udalosti na pridelených stavbách', false),
  ('safety.manage.all',        'safety', 'Viesť školenia a uzatvárať BOZP udalosti na všetkých stavbách', false),
  ('safety.injury.read',       'safety', 'Vidieť zranené osoby a popis zranení (osobné údaje)', true);

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, p.code FROM core.roles r CROSS JOIN core.permissions p
WHERE r.code = 'owner' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, x.code
FROM core.roles r
JOIN (VALUES
  ('project_manager', 'quality.read.assigned'), ('project_manager', 'quality.write.assigned'),
  ('project_manager', 'quality.verify.assigned'), ('project_manager', 'quality.templates.manage'),
  ('project_manager', 'safety.report.assigned'), ('project_manager', 'safety.read.assigned'),
  ('project_manager', 'safety.manage.assigned'), ('project_manager', 'safety.injury.read'),
  ('site_manager', 'quality.read.assigned'), ('site_manager', 'quality.write.assigned'), ('site_manager', 'quality.verify.assigned'),
  ('site_manager', 'safety.report.assigned'), ('site_manager', 'safety.read.assigned'), ('site_manager', 'safety.manage.assigned'),
  ('foreman', 'quality.read.assigned'), ('foreman', 'quality.write.assigned'),
  ('foreman', 'safety.report.assigned'), ('foreman', 'safety.read.assigned'),
  ('employee', 'safety.report.assigned'), ('subcontractor', 'safety.report.assigned'),
  ('hr', 'safety.read.all'), ('hr', 'safety.injury.read')
) AS x (role_code, code) ON x.role_code = r.code AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- Tabuľky
-- ---------------------------------------------------------------------
CREATE TABLE quality.checklist_templates (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE RESTRICT,
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 200),
  kind quality.inspection_kind NOT NULL DEFAULT 'other',
  items text[] NOT NULL CHECK (cardinality(items) BETWEEN 1 AND 100),
  record_status text NOT NULL DEFAULT 'active' CHECK (record_status IN ('active', 'archived')),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  UNIQUE (organization_id, id)
);
CREATE UNIQUE INDEX checklist_templates_name_uq ON quality.checklist_templates (organization_id, lower(name)) WHERE record_status = 'active';

CREATE TABLE quality.inspections (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  kind quality.inspection_kind NOT NULL,
  title text NOT NULL CHECK (length(btrim(title)) BETWEEN 2 AND 200),
  inspection_date date NOT NULL CHECK (inspection_date BETWEEN DATE '2000-01-01' AND DATE '2100-12-31'),
  location text CHECK (location IS NULL OR length(location) <= 200),
  participants text CHECK (participants IS NULL OR length(participants) <= 1000),
  note text CHECK (note IS NULL OR length(note) <= 4000),
  template_id uuid REFERENCES quality.checklist_templates (id) ON DELETE SET NULL,
  status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'completed')),
  result text CHECK (result IS NULL OR result IN ('ok', 'with_issues')),
  completed_at timestamptz,
  completed_by uuid REFERENCES core.users (id),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  UNIQUE (project_id, id),
  CHECK ((status = 'completed') = (completed_at IS NOT NULL AND result IS NOT NULL))
);
CREATE INDEX inspections_project_idx ON quality.inspections (project_id, inspection_date DESC);

CREATE TABLE quality.inspection_items (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  inspection_id uuid NOT NULL REFERENCES quality.inspections (id) ON DELETE CASCADE,
  position integer NOT NULL CHECK (position BETWEEN 0 AND 100000),
  text text NOT NULL CHECK (length(btrim(text)) BETWEEN 1 AND 500),
  result quality.item_result,
  note text CHECK (note IS NULL OR length(note) <= 1000),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id)
);
CREATE INDEX inspection_items_insp_idx ON quality.inspection_items (inspection_id, position);

CREATE TABLE quality.issues (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  inspection_id uuid,
  inspection_item_id uuid REFERENCES quality.inspection_items (id) ON DELETE SET NULL,
  category text NOT NULL DEFAULT 'quality' CHECK (category IN ('quality', 'safety')),
  title text NOT NULL CHECK (length(btrim(title)) BETWEEN 2 AND 200),
  description text CHECK (description IS NULL OR length(description) <= 4000),
  location text CHECK (location IS NULL OR length(location) <= 200),
  severity quality.severity NOT NULL DEFAULT 'medium',
  corrective_action text CHECK (corrective_action IS NULL OR length(corrective_action) <= 2000),
  responsible_user_id uuid REFERENCES core.users (id),
  responsible_supplier_id uuid,
  due_date date CHECK (due_date IS NULL OR due_date BETWEEN DATE '2000-01-01' AND DATE '2100-12-31'),
  status quality.issue_status NOT NULL DEFAULT 'open',
  resolution_note text CHECK (resolution_note IS NULL OR length(resolution_note) <= 2000),
  resolved_at timestamptz,
  resolved_by uuid REFERENCES core.users (id),
  verified_at timestamptz,
  verified_by uuid REFERENCES core.users (id),
  reopen_reason text CHECK (reopen_reason IS NULL OR length(reopen_reason) <= 500),
  reopen_count integer NOT NULL DEFAULT 0,
  cancel_reason text CHECK (cancel_reason IS NULL OR length(cancel_reason) <= 500),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (project_id, inspection_id) REFERENCES quality.inspections (project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (organization_id, responsible_supplier_id) REFERENCES procurement.suppliers (organization_id, id) ON DELETE RESTRICT,
  CHECK ((status IN ('resolved', 'verified')) = (resolved_at IS NOT NULL AND resolution_note IS NOT NULL)),
  CHECK ((status = 'verified') = (verified_at IS NOT NULL)),
  CHECK ((status = 'cancelled') = (cancel_reason IS NOT NULL))
);
CREATE INDEX issues_project_idx ON quality.issues (project_id, status, due_date);
CREATE INDEX issues_responsible_idx ON quality.issues (responsible_user_id) WHERE status = 'open';

CREATE TABLE quality.safety_trainings (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  training_date date NOT NULL CHECK (training_date BETWEEN DATE '2000-01-01' AND DATE '2100-12-31'),
  topic text NOT NULL CHECK (length(btrim(topic)) BETWEEN 2 AND 200),
  trainer text NOT NULL CHECK (length(btrim(trainer)) BETWEEN 2 AND 200),
  valid_until date,
  note text CHECK (note IS NULL OR length(note) <= 2000),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  CHECK (valid_until IS NULL OR valid_until > training_date)
);
CREATE INDEX safety_trainings_project_idx ON quality.safety_trainings (project_id, training_date DESC);

CREATE TABLE quality.safety_training_attendees (
  training_id uuid NOT NULL REFERENCES quality.safety_trainings (id) ON DELETE CASCADE,
  organization_id uuid NOT NULL,
  employee_id uuid NOT NULL,
  document_id uuid REFERENCES workforce.employee_documents (id) ON DELETE SET NULL,
  PRIMARY KEY (training_id, employee_id),
  FOREIGN KEY (organization_id, employee_id) REFERENCES workforce.employees (organization_id, id) ON DELETE RESTRICT
);

CREATE TABLE quality.safety_incidents (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  kind quality.incident_kind NOT NULL,
  occurred_at timestamptz NOT NULL,
  location text CHECK (location IS NULL OR length(location) <= 200),
  description text NOT NULL CHECK (length(btrim(description)) BETWEEN 5 AND 4000),
  severity quality.severity NOT NULL DEFAULT 'medium',
  immediate_action text CHECK (immediate_action IS NULL OR length(immediate_action) <= 2000),
  -- Osobné údaje pri úraze: čítať ich smie iba nahlasovateľ a rola s safety.injury.read (stĺpce nie sú v SELECT grante).
  injured_employee_id uuid,
  injury_description text CHECK (injury_description IS NULL OR length(injury_description) <= 2000),
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
  closing_measure text CHECK (closing_measure IS NULL OR length(closing_measure) <= 2000),
  closed_at timestamptz,
  closed_by uuid REFERENCES core.users (id),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (organization_id, injured_employee_id) REFERENCES workforce.employees (organization_id, id) ON DELETE RESTRICT,
  CHECK ((status = 'closed') = (closed_at IS NOT NULL AND closing_measure IS NOT NULL)),
  CHECK (kind = 'injury' OR (injured_employee_id IS NULL AND injury_description IS NULL))
);
CREATE INDEX safety_incidents_project_idx ON quality.safety_incidents (project_id, occurred_at DESC);

CREATE TABLE quality.attachments (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  issue_id uuid REFERENCES quality.issues (id) ON DELETE RESTRICT,
  incident_id uuid REFERENCES quality.safety_incidents (id) ON DELETE RESTRICT,
  storage_key text NOT NULL UNIQUE CHECK (storage_key ~ '^org/[0-9a-f-]{36}/projects/[0-9a-f-]{36}/quality/[0-9a-f-]{36}$'),
  file_name text NOT NULL CHECK (length(file_name) BETWEEN 1 AND 255),
  mime_type text NOT NULL CHECK (mime_type IN ('application/pdf', 'image/jpeg', 'image/png', 'image/webp', 'image/heic')),
  size_bytes bigint NOT NULL CHECK (size_bytes > 0 AND size_bytes <= 26214400),
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'ready', 'failed')),
  uploaded_at timestamptz,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  CHECK ((issue_id IS NULL) <> (incident_id IS NULL))
);
CREATE INDEX attachments_issue_idx ON quality.attachments (issue_id);
CREATE INDEX attachments_incident_idx ON quality.attachments (incident_id);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['quality.checklist_templates', 'quality.inspections', 'quality.inspection_items', 'quality.issues',
                           'quality.safety_trainings', 'quality.safety_incidents', 'quality.attachments'] LOOP
    EXECUTE format('CREATE TRIGGER stamp_creator BEFORE INSERT ON %s FOR EACH ROW EXECUTE FUNCTION core.stamp_creator()', t);
    EXECUTE format('CREATE TRIGGER touch_row BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
    EXECUTE format('CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.audit_row()', t);
  END LOOP;
END $$;

-- ---------------------------------------------------------------------
-- Strážne triggre: stavy sa menia iba postupom (funkcie nižšie)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION quality.flow_on() RETURNS boolean
LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT coalesce(current_setting('app.quality_flow', true), '') = 'on'
$$;

CREATE OR REPLACE FUNCTION quality.guard_inspection() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NOT quality.flow_on() THEN
      NEW.status := 'draft'; NEW.result := NULL; NEW.completed_at := NULL; NEW.completed_by := NULL;
    END IF;
    RETURN NEW;
  END IF;
  IF TG_OP = 'DELETE' THEN
    IF OLD.status <> 'draft' THEN
      RAISE EXCEPTION 'Uzavretú kontrolu nemožno zmazať.' USING ERRCODE = 'P0409';
    END IF;
    RETURN OLD;
  END IF;
  IF NOT quality.flow_on() THEN
    IF OLD.status <> 'draft' THEN
      RAISE EXCEPTION 'Uzavretá kontrola je uzamknutá.' USING ERRCODE = 'P0409';
    END IF;
    IF (NEW.status, NEW.result, NEW.completed_at, NEW.completed_by, NEW.project_id)
       IS DISTINCT FROM (OLD.status, OLD.result, OLD.completed_at, OLD.completed_by, OLD.project_id) THEN
      RAISE EXCEPTION 'Kontrola sa uzatvára iba tlačidlom Uzavrieť kontrolu.' USING ERRCODE = 'P0403';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_inspection BEFORE INSERT OR UPDATE OR DELETE ON quality.inspections
  FOR EACH ROW EXECUTE FUNCTION quality.guard_inspection();

CREATE OR REPLACE FUNCTION quality.guard_item() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE v_status text; v_insp uuid := CASE WHEN TG_OP = 'DELETE' THEN OLD.inspection_id ELSE NEW.inspection_id END;
BEGIN
  SELECT status INTO v_status FROM quality.inspections WHERE id = v_insp;
  IF v_status IS DISTINCT FROM 'draft' AND NOT quality.flow_on() THEN
    RAISE EXCEPTION 'Položky uzavretej kontroly nemožno meniť.' USING ERRCODE = 'P0409';
  END IF;
  IF TG_OP = 'UPDATE' AND NEW.inspection_id <> OLD.inspection_id THEN
    RAISE EXCEPTION 'Položku nemožno presunúť do inej kontroly.' USING ERRCODE = 'P0422';
  END IF;
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;
CREATE TRIGGER guard_item BEFORE INSERT OR UPDATE OR DELETE ON quality.inspection_items
  FOR EACH ROW EXECUTE FUNCTION quality.guard_item();

-- Zodpovedná osoba musí byť aktívny člen firmy; dodávateľ musí byť z tej istej firmy (FK).
CREATE OR REPLACE FUNCTION quality.guard_issue() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Nedostatok nemožno zmazať, iba zrušiť s dôvodom.' USING ERRCODE = 'P0409';
  END IF;
  IF NEW.responsible_user_id IS NOT NULL AND (TG_OP = 'INSERT' OR NEW.responsible_user_id IS DISTINCT FROM OLD.responsible_user_id)
     AND NOT EXISTS (SELECT 1 FROM core.user_roles ur WHERE ur.organization_id = NEW.organization_id
                     AND ur.user_id = NEW.responsible_user_id AND ur.status = 'active' AND ur.record_status = 'active') THEN
    RAISE EXCEPTION 'Zodpovedná osoba nie je aktívnym členom firmy.' USING ERRCODE = 'P0422';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NOT quality.flow_on() THEN
      NEW.status := 'open'; NEW.resolved_at := NULL; NEW.resolved_by := NULL; NEW.resolution_note := NULL;
      NEW.verified_at := NULL; NEW.verified_by := NULL; NEW.cancel_reason := NULL; NEW.reopen_count := 0; NEW.reopen_reason := NULL;
    END IF;
    RETURN NEW;
  END IF;
  IF NOT quality.flow_on() THEN
    IF OLD.status <> 'open' THEN
      RAISE EXCEPTION 'Nedostatok, ktorý je odstránený, overený alebo zrušený, je uzamknutý.' USING ERRCODE = 'P0409';
    END IF;
    IF (NEW.status, NEW.resolution_note, NEW.resolved_at, NEW.resolved_by, NEW.verified_at, NEW.verified_by, NEW.cancel_reason,
        NEW.reopen_count, NEW.reopen_reason, NEW.project_id, NEW.inspection_id)
       IS DISTINCT FROM (OLD.status, OLD.resolution_note, OLD.resolved_at, OLD.resolved_by, OLD.verified_at, OLD.verified_by,
        OLD.cancel_reason, OLD.reopen_count, OLD.reopen_reason, OLD.project_id, OLD.inspection_id) THEN
      RAISE EXCEPTION 'Stav nedostatku sa mení iba postupom (odstránenie, overenie, zrušenie).' USING ERRCODE = 'P0403';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_issue BEFORE INSERT OR UPDATE OR DELETE ON quality.issues
  FOR EACH ROW EXECUTE FUNCTION quality.guard_issue();

CREATE OR REPLACE FUNCTION quality.guard_incident() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'BOZP záznam nemožno zmazať.' USING ERRCODE = 'P0409';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.occurred_at > now() + interval '5 minutes' THEN
      RAISE EXCEPTION 'Čas udalosti nemôže byť v budúcnosti.' USING ERRCODE = 'P0422';
    END IF;
    IF NEW.kind <> 'injury' AND (NEW.injured_employee_id IS NOT NULL OR NEW.injury_description IS NOT NULL) THEN
      RAISE EXCEPTION 'Zranenú osobu a popis zranenia možno uviesť iba pri úraze.' USING ERRCODE = 'P0422';
    END IF;
    -- Zranený musí byť zamestnancom tej istej firmy (overenie mimo RLS, nahlasovateľ zoznam zamestnancov nevidí).
    IF NEW.injured_employee_id IS NOT NULL AND NOT EXISTS (
         SELECT 1 FROM workforce.employees e WHERE e.id = NEW.injured_employee_id AND e.organization_id = NEW.organization_id) THEN
      RAISE EXCEPTION 'Zranená osoba nie je zamestnancom firmy.' USING ERRCODE = 'P0422';
    END IF;
    NEW.status := 'open'; NEW.closed_at := NULL; NEW.closed_by := NULL; NEW.closing_measure := NULL;
    RETURN NEW;
  END IF;
  IF NOT quality.flow_on() THEN
    IF OLD.status = 'closed' THEN
      RAISE EXCEPTION 'Uzavretý BOZP záznam je uzamknutý.' USING ERRCODE = 'P0409';
    END IF;
    IF (NEW.status, NEW.closed_at, NEW.closed_by, NEW.closing_measure, NEW.project_id, NEW.occurred_at, NEW.kind)
       IS DISTINCT FROM (OLD.status, OLD.closed_at, OLD.closed_by, OLD.closing_measure, OLD.project_id, OLD.occurred_at, OLD.kind) THEN
      RAISE EXCEPTION 'BOZP záznam sa uzatvára iba tlačidlom Uzavrieť.' USING ERRCODE = 'P0403';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_incident BEFORE INSERT OR UPDATE OR DELETE ON quality.safety_incidents
  FOR EACH ROW EXECUTE FUNCTION quality.guard_incident();

-- ---------------------------------------------------------------------
-- Postupy
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION quality._project_ok(p_project uuid) RETURNS uuid
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_org uuid;
BEGIN
  SELECT organization_id INTO v_org FROM projects.projects WHERE id = p_project AND record_status = 'active';
  RETURN v_org;
END $$;

-- Nová kontrola so šablónou (položky sa skopírujú; šablóna sa neskôr môže zmeniť bez vplyvu na kontrolu).
CREATE OR REPLACE FUNCTION quality.create_inspection(p_project uuid, p_kind quality.inspection_kind, p_title text, p_date date,
                                                     p_location text, p_participants text, p_note text, p_template uuid,
                                                     p_items text[])
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_org uuid := quality._project_ok(p_project); v_id uuid := extensions.gen_random_uuid(); v_items text[] := p_items;
        t quality.checklist_templates; i integer;
BEGIN
  IF v_org IS NULL OR NOT core.has_project_permission(p_project, 'quality.write') THEN
    RAISE EXCEPTION 'Na kontroly tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF p_date > current_date THEN
    RAISE EXCEPTION 'Dátum kontroly nemôže byť v budúcnosti.' USING ERRCODE = 'P0422';
  END IF;
  IF p_template IS NOT NULL THEN
    SELECT * INTO t FROM quality.checklist_templates WHERE id = p_template AND organization_id = v_org AND record_status = 'active';
    IF t.id IS NULL THEN
      RAISE EXCEPTION 'Šablóna neexistuje.' USING ERRCODE = 'P0422';
    END IF;
    v_items := t.items || coalesce(p_items, '{}');
  END IF;
  IF coalesce(cardinality(v_items), 0) = 0 THEN
    RAISE EXCEPTION 'Kontrola musí mať aspoň jednu kontrolovanú položku.' USING ERRCODE = 'P0422';
  END IF;
  IF cardinality(v_items) > 200 THEN
    RAISE EXCEPTION 'Kontrola môže mať najviac 200 položiek.' USING ERRCODE = 'P0422';
  END IF;
  INSERT INTO quality.inspections (id, organization_id, project_id, kind, title, inspection_date, location, participants, note, template_id)
  VALUES (v_id, v_org, p_project, p_kind, btrim(p_title), p_date, p_location, p_participants, p_note, p_template);
  FOR i IN 1 .. cardinality(v_items) LOOP
    IF length(btrim(v_items[i])) > 0 THEN
      INSERT INTO quality.inspection_items (organization_id, inspection_id, position, text) VALUES (v_org, v_id, i * 10, btrim(v_items[i]));
    END IF;
  END LOOP;
  RETURN v_id;
END $$;

-- Uzavretie: každá položka musí mať výsledok; z každej nevyhovujúcej vznikne nedostatok (termín o 7 dní).
CREATE OR REPLACE FUNCTION quality.complete_inspection(p_id uuid, p_version integer) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE ins quality.inspections; it record; v_n integer := 0;
BEGIN
  SELECT * INTO ins FROM quality.inspections WHERE id = p_id FOR UPDATE;
  IF ins.id IS NULL OR NOT core.has_project_permission(ins.project_id, 'quality.read') THEN
    RAISE EXCEPTION 'Kontrola neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF NOT core.has_project_permission(ins.project_id, 'quality.write') THEN
    RAISE EXCEPTION 'Na kontroly tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF ins.version <> p_version THEN
    RAISE EXCEPTION 'Kontrolu medzitým zmenil iný používateľ. Načítajte ju znova.' USING ERRCODE = 'P0409';
  END IF;
  IF ins.status <> 'draft' THEN
    RAISE EXCEPTION 'Kontrola je už uzavretá.' USING ERRCODE = 'P0409';
  END IF;
  IF EXISTS (SELECT 1 FROM quality.inspection_items WHERE inspection_id = p_id AND result IS NULL) THEN
    RAISE EXCEPTION 'Vyhodnoťte všetky položky (vyhovuje / nevyhovuje / netýka sa).' USING ERRCODE = 'P0422';
  END IF;
  PERFORM set_config('app.quality_flow', 'on', true);
  FOR it IN SELECT * FROM quality.inspection_items WHERE inspection_id = p_id AND result = 'nok' ORDER BY position LOOP
    INSERT INTO quality.issues (organization_id, project_id, inspection_id, inspection_item_id, category, title, description,
                                location, severity, due_date)
    VALUES (ins.organization_id, ins.project_id, ins.id, it.id, CASE WHEN ins.kind = 'safety' THEN 'safety' ELSE 'quality' END,
            left(it.text, 200), it.note, ins.location, 'medium', current_date + 7);
    v_n := v_n + 1;
  END LOOP;
  UPDATE quality.inspections SET status = 'completed', completed_at = now(), completed_by = auth.uid(),
         result = CASE WHEN v_n > 0 THEN 'with_issues' ELSE 'ok' END
   WHERE id = p_id;
  PERFORM set_config('app.quality_flow', '', true);
  RETURN v_n;
END $$;

CREATE OR REPLACE FUNCTION quality._lock_issue(p_id uuid, p_version integer) RETURNS quality.issues
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE i quality.issues;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  SELECT * INTO i FROM quality.issues WHERE id = p_id FOR UPDATE;
  IF i.id IS NULL OR NOT (core.has_project_permission(i.project_id, 'quality.read') OR i.responsible_user_id = auth.uid()
                          OR i.created_by = auth.uid()) THEN
    RAISE EXCEPTION 'Nedostatok neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF i.version <> p_version THEN
    RAISE EXCEPTION 'Nedostatok medzitým zmenil iný používateľ. Načítajte ho znova.' USING ERRCODE = 'P0409';
  END IF;
  RETURN i;
END $$;

-- Odstránenie hlási zodpovedná osoba alebo ten, kto smie evidovať nedostatky.
CREATE OR REPLACE FUNCTION quality.resolve_issue(p_id uuid, p_note text, p_version integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE i quality.issues := quality._lock_issue(p_id, p_version);
BEGIN
  IF NOT (core.has_project_permission(i.project_id, 'quality.write') OR i.responsible_user_id = auth.uid()) THEN
    RAISE EXCEPTION 'Odstránenie môže nahlásiť zodpovedná osoba alebo stavbyvedenie.' USING ERRCODE = 'P0403';
  END IF;
  IF i.status <> 'open' THEN
    RAISE EXCEPTION 'Nedostatok nie je otvorený.' USING ERRCODE = 'P0409';
  END IF;
  IF p_note IS NULL OR length(btrim(p_note)) < 3 THEN
    RAISE EXCEPTION 'Popíšte, ako bol nedostatok odstránený.' USING ERRCODE = 'P0422';
  END IF;
  PERFORM set_config('app.quality_flow', 'on', true);
  UPDATE quality.issues SET status = 'resolved', resolution_note = btrim(p_note), resolved_at = now(), resolved_by = auth.uid()
   WHERE id = p_id;
  PERFORM set_config('app.quality_flow', '', true);
END $$;

-- Overenie odstránenia: iná osoba ako tá, ktorá odstránenie nahlásila (princíp štyroch očí).
CREATE OR REPLACE FUNCTION quality.verify_issue(p_id uuid, p_accept boolean, p_reason text, p_version integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE i quality.issues := quality._lock_issue(p_id, p_version);
BEGIN
  IF NOT core.has_project_permission(i.project_id, 'quality.verify') THEN
    RAISE EXCEPTION 'Na overovanie nedostatkov tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF i.status <> 'resolved' THEN
    RAISE EXCEPTION 'Overiť možno iba nedostatok nahlásený ako odstránený.' USING ERRCODE = 'P0409';
  END IF;
  IF i.resolved_by = auth.uid() THEN
    RAISE EXCEPTION 'Odstránenie, ktoré ste nahlásili sami, musí overiť iná osoba.' USING ERRCODE = 'P0403';
  END IF;
  PERFORM set_config('app.quality_flow', 'on', true);
  IF p_accept THEN
    UPDATE quality.issues SET status = 'verified', verified_at = now(), verified_by = auth.uid() WHERE id = p_id;
  ELSE
    IF p_reason IS NULL OR length(btrim(p_reason)) < 3 THEN
      RAISE EXCEPTION 'Uveďte, prečo nedostatok nie je odstránený.' USING ERRCODE = 'P0422';
    END IF;
    UPDATE quality.issues SET status = 'open', resolution_note = NULL, resolved_at = NULL, resolved_by = NULL,
           reopen_reason = btrim(p_reason), reopen_count = reopen_count + 1
     WHERE id = p_id;
  END IF;
  PERFORM set_config('app.quality_flow', '', true);
END $$;

CREATE OR REPLACE FUNCTION quality.cancel_issue(p_id uuid, p_reason text, p_version integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE i quality.issues := quality._lock_issue(p_id, p_version);
BEGIN
  IF NOT core.has_project_permission(i.project_id, 'quality.verify') THEN
    RAISE EXCEPTION 'Zrušiť nedostatok môže iba stavbyvedenie s oprávnením na overovanie.' USING ERRCODE = 'P0403';
  END IF;
  IF i.status IN ('verified', 'cancelled') THEN
    RAISE EXCEPTION 'Nedostatok je už uzavretý.' USING ERRCODE = 'P0409';
  END IF;
  IF p_reason IS NULL OR length(btrim(p_reason)) < 3 THEN
    RAISE EXCEPTION 'Uveďte dôvod zrušenia.' USING ERRCODE = 'P0422';
  END IF;
  PERFORM set_config('app.quality_flow', 'on', true);
  UPDATE quality.issues SET status = 'cancelled', cancel_reason = btrim(p_reason) WHERE id = p_id;
  PERFORM set_config('app.quality_flow', '', true);
END $$;

-- Školenie BOZP na stavbe: účastníkom sa zapíše personálny doklad "Školenie BOZP" (s platnosťou → upozornenia).
CREATE OR REPLACE FUNCTION quality.record_training(p_project uuid, p_date date, p_topic text, p_trainer text, p_valid_until date,
                                                   p_note text, p_employees uuid[])
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_org uuid := quality._project_ok(p_project); v_id uuid := extensions.gen_random_uuid(); v_emp uuid; v_doc uuid;
        v_proj text;
BEGIN
  IF v_org IS NULL OR NOT core.has_project_permission(p_project, 'safety.manage') THEN
    RAISE EXCEPTION 'Na školenia BOZP tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF p_date > current_date THEN
    RAISE EXCEPTION 'Dátum školenia nemôže byť v budúcnosti.' USING ERRCODE = 'P0422';
  END IF;
  IF coalesce(cardinality(p_employees), 0) = 0 OR cardinality(p_employees) > 500 THEN
    RAISE EXCEPTION 'Vyberte účastníkov školenia (1 až 500).' USING ERRCODE = 'P0422';
  END IF;
  SELECT project_number INTO v_proj FROM projects.projects WHERE id = p_project;
  INSERT INTO quality.safety_trainings (id, organization_id, project_id, training_date, topic, trainer, valid_until, note)
  VALUES (v_id, v_org, p_project, p_date, btrim(p_topic), btrim(p_trainer), p_valid_until, p_note);
  FOREACH v_emp IN ARRAY (SELECT array_agg(DISTINCT e) FROM unnest(p_employees) e) LOOP
    IF NOT EXISTS (SELECT 1 FROM workforce.employees WHERE id = v_emp AND organization_id = v_org AND is_active) THEN
      RAISE EXCEPTION 'Účastník nie je aktívnym zamestnancom firmy.' USING ERRCODE = 'P0422';
    END IF;
    v_doc := extensions.gen_random_uuid();
    INSERT INTO workforce.employee_documents (id, organization_id, employee_id, doc_type, title, issuer, issued_on, valid_until, note)
    VALUES (v_doc, v_org, v_emp, 'bozp_training', left('Školenie BOZP: ' || btrim(p_topic) || ' (' || v_proj || ')', 200),
            left(btrim(p_trainer), 200), p_date, p_valid_until, 'Zapísané zo školenia na stavbe ' || v_proj || '.');
    INSERT INTO quality.safety_training_attendees (training_id, organization_id, employee_id, document_id)
    VALUES (v_id, v_org, v_emp, v_doc);
  END LOOP;
  RETURN v_id;
END $$;

CREATE OR REPLACE FUNCTION quality.close_incident(p_id uuid, p_measure text, p_version integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE x quality.safety_incidents;
BEGIN
  SELECT * INTO x FROM quality.safety_incidents WHERE id = p_id FOR UPDATE;
  IF x.id IS NULL OR NOT (core.has_project_permission(x.project_id, 'safety.read') OR x.created_by = auth.uid()) THEN
    RAISE EXCEPTION 'Záznam neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF NOT core.has_project_permission(x.project_id, 'safety.manage') THEN
    RAISE EXCEPTION 'Uzavrieť BOZP záznam môže iba stavbyvedenie.' USING ERRCODE = 'P0403';
  END IF;
  IF x.version <> p_version THEN
    RAISE EXCEPTION 'Záznam medzitým zmenil iný používateľ. Načítajte ho znova.' USING ERRCODE = 'P0409';
  END IF;
  IF x.status <> 'open' THEN
    RAISE EXCEPTION 'Záznam je už uzavretý.' USING ERRCODE = 'P0409';
  END IF;
  IF p_measure IS NULL OR length(btrim(p_measure)) < 3 THEN
    RAISE EXCEPTION 'Uveďte prijaté opatrenie.' USING ERRCODE = 'P0422';
  END IF;
  PERFORM set_config('app.quality_flow', 'on', true);
  UPDATE quality.safety_incidents SET status = 'closed', closing_measure = btrim(p_measure), closed_at = now(), closed_by = auth.uid()
   WHERE id = p_id;
  PERFORM set_config('app.quality_flow', '', true);
END $$;

-- Osobné údaje k úrazu: nahlasovateľ a rola so safety.injury.read.
CREATE OR REPLACE FUNCTION quality.can_see_injury(p_id uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (SELECT 1 FROM quality.safety_incidents x WHERE x.id = p_id
                 AND (x.created_by = auth.uid() OR core.has_permission(x.organization_id, 'safety.injury.read', x.project_id)))
$$;
CREATE OR REPLACE FUNCTION quality.injury_details(p_id uuid)
RETURNS TABLE (injured_employee_id uuid, injured_name text, injury_description text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT x.injured_employee_id, e.last_name || ' ' || e.first_name, x.injury_description
  FROM quality.safety_incidents x LEFT JOIN workforce.employees e ON e.id = x.injured_employee_id
  WHERE x.id = p_id AND quality.can_see_injury(p_id)
$$;

-- Prílohy (fotky / PDF) k nedostatku alebo udalosti.
CREATE OR REPLACE FUNCTION quality.begin_upload(p_issue uuid, p_incident uuid, p_file_name text, p_mime text, p_size bigint)
RETURNS TABLE (file_id uuid, storage_key text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_org uuid; v_proj uuid; v_ok boolean; v_id uuid := extensions.gen_random_uuid(); v_key text; v_status text;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  IF (p_issue IS NULL) = (p_incident IS NULL) THEN
    RAISE EXCEPTION 'Príloha patrí k nedostatku alebo k BOZP udalosti.' USING ERRCODE = 'P0422';
  END IF;
  IF p_issue IS NOT NULL THEN
    SELECT i.organization_id, i.project_id, i.status::text,
           core.has_project_permission(i.project_id, 'quality.write') OR i.responsible_user_id = auth.uid() OR i.created_by = auth.uid()
      INTO v_org, v_proj, v_status, v_ok FROM quality.issues i WHERE i.id = p_issue;
    v_ok := v_ok AND v_status IN ('open', 'resolved');
  ELSE
    SELECT x.organization_id, x.project_id, x.status,
           core.has_project_permission(x.project_id, 'safety.manage') OR x.created_by = auth.uid()
      INTO v_org, v_proj, v_status, v_ok FROM quality.safety_incidents x WHERE x.id = p_incident;
    v_ok := v_ok AND v_status = 'open';
  END IF;
  -- Funkcia beží mimo RLS: záznam, ktorý používateľ nevidí, sa tvári ako neexistujúci.
  IF v_org IS NULL
     OR (p_issue IS NOT NULL AND NOT EXISTS (
           SELECT 1 FROM quality.issues i WHERE i.id = p_issue
             AND (core.has_project_permission(i.project_id, 'quality.read') OR i.responsible_user_id = auth.uid()
                  OR i.created_by = auth.uid())))
     OR (p_incident IS NOT NULL AND NOT EXISTS (
           SELECT 1 FROM quality.safety_incidents x WHERE x.id = p_incident
             AND (core.has_project_permission(x.project_id, 'safety.read') OR x.created_by = auth.uid()))) THEN
    RAISE EXCEPTION 'Záznam neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF NOT coalesce(v_ok, false) THEN
    RAISE EXCEPTION 'K tomuto záznamu nemôžete pridať prílohu.' USING ERRCODE = 'P0403';
  END IF;
  IF (SELECT count(*) FROM quality.attachments a WHERE a.issue_id IS NOT DISTINCT FROM p_issue
        AND a.incident_id IS NOT DISTINCT FROM p_incident AND a.status <> 'failed') >= 30 THEN
    RAISE EXCEPTION 'Záznam môže mať najviac 30 príloh.' USING ERRCODE = 'P0422';
  END IF;
  v_key := format('org/%s/projects/%s/quality/%s', v_org, v_proj, v_id);
  INSERT INTO quality.attachments (id, organization_id, project_id, issue_id, incident_id, storage_key, file_name, mime_type, size_bytes)
  VALUES (v_id, v_org, v_proj, p_issue, p_incident, v_key, btrim(p_file_name), lower(p_mime), p_size);
  RETURN QUERY SELECT v_id, v_key;
END $$;

CREATE OR REPLACE FUNCTION quality.finish_upload(p_file uuid, p_ok boolean) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE a quality.attachments;
BEGIN
  SELECT * INTO a FROM quality.attachments WHERE id = p_file FOR UPDATE;
  IF a.id IS NULL OR a.created_by IS DISTINCT FROM auth.uid() THEN
    RAISE EXCEPTION 'Prílohu môže dokončiť iba ten, kto ju začal nahrávať.' USING ERRCODE = 'P0404';
  END IF;
  IF a.status <> 'pending' THEN
    RAISE EXCEPTION 'Nahrávanie tejto prílohy už bolo ukončené.' USING ERRCODE = 'P0409';
  END IF;
  PERFORM set_config('app.quality_flow', 'on', true);
  UPDATE quality.attachments SET status = CASE WHEN p_ok THEN 'ready' ELSE 'failed' END, uploaded_at = CASE WHEN p_ok THEN now() END
   WHERE id = p_file;
  PERFORM set_config('app.quality_flow', '', true);
END $$;

CREATE OR REPLACE FUNCTION quality.guard_attachment() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF NOT quality.flow_on() THEN
    RAISE EXCEPTION 'Príloha sa mení iba nahrávaním.' USING ERRCODE = 'P0403';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_attachment BEFORE UPDATE ON quality.attachments FOR EACH ROW EXECUTE FUNCTION quality.guard_attachment();

-- ---------------------------------------------------------------------
-- RLS a práva
-- ---------------------------------------------------------------------
ALTER TABLE quality.checklist_templates ENABLE ROW LEVEL SECURITY;
ALTER TABLE quality.inspections ENABLE ROW LEVEL SECURITY;
ALTER TABLE quality.inspection_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE quality.issues ENABLE ROW LEVEL SECURITY;
ALTER TABLE quality.safety_trainings ENABLE ROW LEVEL SECURITY;
ALTER TABLE quality.safety_training_attendees ENABLE ROW LEVEL SECURITY;
ALTER TABLE quality.safety_incidents ENABLE ROW LEVEL SECURITY;
ALTER TABLE quality.attachments ENABLE ROW LEVEL SECURITY;

CREATE POLICY templates_select ON quality.checklist_templates FOR SELECT USING (core.is_member(organization_id));
CREATE POLICY templates_insert ON quality.checklist_templates FOR INSERT
  WITH CHECK (core.has_permission(organization_id, 'quality.templates.manage'));
CREATE POLICY templates_update ON quality.checklist_templates FOR UPDATE
  USING (core.has_permission(organization_id, 'quality.templates.manage'))
  WITH CHECK (core.has_permission(organization_id, 'quality.templates.manage'));

CREATE POLICY inspections_select ON quality.inspections FOR SELECT USING (core.has_project_permission(project_id, 'quality.read'));
CREATE POLICY inspections_update ON quality.inspections FOR UPDATE
  USING (core.has_project_permission(project_id, 'quality.write')) WITH CHECK (core.has_project_permission(project_id, 'quality.write'));
CREATE POLICY inspections_delete ON quality.inspections FOR DELETE USING (core.has_project_permission(project_id, 'quality.write'));

CREATE POLICY items_select ON quality.inspection_items FOR SELECT USING (
  EXISTS (SELECT 1 FROM quality.inspections i WHERE i.id = inspection_id));
CREATE POLICY items_insert ON quality.inspection_items FOR INSERT WITH CHECK (
  EXISTS (SELECT 1 FROM quality.inspections i WHERE i.id = inspection_items.inspection_id
          AND i.organization_id = inspection_items.organization_id
          AND core.has_project_permission(i.project_id, 'quality.write')));
CREATE POLICY items_update ON quality.inspection_items FOR UPDATE
  USING (EXISTS (SELECT 1 FROM quality.inspections i WHERE i.id = inspection_id AND core.has_project_permission(i.project_id, 'quality.write')))
  WITH CHECK (EXISTS (SELECT 1 FROM quality.inspections i WHERE i.id = inspection_id
                      AND core.has_project_permission(i.project_id, 'quality.write')));
CREATE POLICY items_delete ON quality.inspection_items FOR DELETE
  USING (EXISTS (SELECT 1 FROM quality.inspections i WHERE i.id = inspection_id AND core.has_project_permission(i.project_id, 'quality.write')));

-- Nedostatok vidí stavbyvedenie, zodpovedná osoba (aj bez prístupu ku kvalite) a ten, kto ho zapísal.
CREATE POLICY issues_select ON quality.issues FOR SELECT USING (
  core.has_project_permission(project_id, 'quality.read') OR responsible_user_id = auth.uid() OR created_by = auth.uid());
CREATE POLICY issues_insert ON quality.issues FOR INSERT WITH CHECK (core.has_project_permission(project_id, 'quality.write'));
CREATE POLICY issues_update ON quality.issues FOR UPDATE
  USING (core.has_project_permission(project_id, 'quality.write')) WITH CHECK (core.has_project_permission(project_id, 'quality.write'));

CREATE POLICY trainings_select ON quality.safety_trainings FOR SELECT USING (core.has_project_permission(project_id, 'safety.read'));
CREATE POLICY attendees_select ON quality.safety_training_attendees FOR SELECT USING (
  EXISTS (SELECT 1 FROM quality.safety_trainings t WHERE t.id = training_id) OR workforce.is_own_employee(employee_id));

CREATE POLICY incidents_select ON quality.safety_incidents FOR SELECT USING (
  core.has_project_permission(project_id, 'safety.read') OR created_by = auth.uid());
CREATE POLICY incidents_insert ON quality.safety_incidents FOR INSERT WITH CHECK (
  core.has_project_permission(project_id, 'safety.report') OR core.has_project_permission(project_id, 'safety.manage'));
CREATE POLICY incidents_update ON quality.safety_incidents FOR UPDATE
  USING (core.has_project_permission(project_id, 'safety.manage')) WITH CHECK (core.has_project_permission(project_id, 'safety.manage'));

CREATE POLICY attachments_select ON quality.attachments FOR SELECT USING (
  (issue_id IS NOT NULL AND EXISTS (SELECT 1 FROM quality.issues i WHERE i.id = issue_id))
  OR (incident_id IS NOT NULL AND EXISTS (SELECT 1 FROM quality.safety_incidents x WHERE x.id = incident_id)));

REVOKE ALL ON ALL TABLES IN SCHEMA quality FROM anon, authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA quality FROM PUBLIC, anon;
GRANT USAGE ON SCHEMA quality TO authenticated, service_role;
GRANT SELECT ON quality.checklist_templates, quality.inspections, quality.inspection_items, quality.issues,
  quality.safety_trainings, quality.safety_training_attendees, quality.attachments TO authenticated;
GRANT INSERT (id, organization_id, name, kind, items) ON quality.checklist_templates TO authenticated;
GRANT UPDATE (name, kind, items, record_status) ON quality.checklist_templates TO authenticated;
GRANT UPDATE (title, inspection_date, location, participants, note) ON quality.inspections TO authenticated;
GRANT DELETE ON quality.inspections TO authenticated;
GRANT INSERT (id, organization_id, inspection_id, position, text) ON quality.inspection_items TO authenticated;
GRANT UPDATE (text, result, note, position) ON quality.inspection_items TO authenticated;
GRANT DELETE ON quality.inspection_items TO authenticated;
GRANT INSERT (id, organization_id, project_id, category, title, description, location, severity, corrective_action,
              responsible_user_id, responsible_supplier_id, due_date) ON quality.issues TO authenticated;
GRANT UPDATE (title, description, location, severity, corrective_action, responsible_user_id, responsible_supplier_id, due_date)
  ON quality.issues TO authenticated;
-- Udalosti: stĺpce so zranením nie sú v SELECT grante, čítajú sa cez quality.injury_details().
GRANT SELECT (id, organization_id, project_id, kind, occurred_at, location, description, severity, immediate_action, status,
              closing_measure, closed_at, closed_by, version, created_at, updated_at, created_by, updated_by)
  ON quality.safety_incidents TO authenticated;
GRANT INSERT (id, organization_id, project_id, kind, occurred_at, location, description, severity, immediate_action,
              injured_employee_id, injury_description) ON quality.safety_incidents TO authenticated;
GRANT UPDATE (location, description, severity, immediate_action) ON quality.safety_incidents TO authenticated;
GRANT EXECUTE ON FUNCTION
  quality.create_inspection(uuid, quality.inspection_kind, text, date, text, text, text, uuid, text[]),
  quality.complete_inspection(uuid, integer), quality.resolve_issue(uuid, text, integer),
  quality.verify_issue(uuid, boolean, text, integer), quality.cancel_issue(uuid, text, integer),
  quality.record_training(uuid, date, text, text, date, text, uuid[]), quality.close_incident(uuid, text, integer),
  quality.can_see_injury(uuid), quality.injury_details(uuid),
  quality.begin_upload(uuid, uuid, text, text, bigint), quality.finish_upload(uuid, boolean), quality.flow_on()
  TO authenticated;

-- ---------------------------------------------------------------------
-- E-mailové upozornenia: pridelený nedostatok a nové hlásenie BOZP
-- ---------------------------------------------------------------------
ALTER TABLE core.notification_prefs ADD COLUMN email_quality boolean NOT NULL DEFAULT true;
GRANT UPDATE (email_quality) ON core.notification_prefs TO authenticated;
ALTER TABLE core.email_outbox DROP CONSTRAINT email_outbox_kind_check;
ALTER TABLE core.email_outbox ADD CONSTRAINT email_outbox_kind_check
  CHECK (kind IN ('leave_request', 'leave_decision', 'hr_expiry', 'purchase_request', 'purchase_decision', 'quality_issue', 'safety_report'));

CREATE OR REPLACE FUNCTION core.enqueue_email(p_org uuid, p_user uuid, p_kind text, p_subject text, p_body text,
                                              p_link text, p_dedup text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE pr core.notification_prefs; v_on boolean;
BEGIN
  IF p_user IS NULL OR NOT EXISTS (SELECT 1 FROM core.user_roles ur WHERE ur.organization_id = p_org AND ur.user_id = p_user
                                     AND ur.status = 'active' AND ur.record_status = 'active') THEN
    RETURN;
  END IF;
  SELECT * INTO pr FROM core.notification_prefs WHERE organization_id = p_org AND user_id = p_user;
  v_on := CASE WHEN p_kind IN ('leave_request', 'leave_decision') THEN pr.email_leave
               WHEN p_kind = 'hr_expiry' THEN pr.email_hr_expiry
               WHEN p_kind IN ('quality_issue', 'safety_report') THEN pr.email_quality
               ELSE pr.email_purchase END;
  IF pr.user_id IS NOT NULL AND NOT v_on THEN
    RETURN;
  END IF;
  INSERT INTO core.email_outbox (organization_id, user_id, kind, subject, body, link_path, dedup_key)
  VALUES (p_org, p_user, p_kind, left(p_subject, 200), p_body, p_link, p_dedup)
  ON CONFLICT (dedup_key) DO NOTHING;
END $$;
REVOKE ALL ON FUNCTION core.enqueue_email(uuid, uuid, text, text, text, text, text) FROM PUBLIC, anon, authenticated;

CREATE OR REPLACE FUNCTION quality.severity_label(p quality.severity) RETURNS text
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
  SELECT CASE p WHEN 'low' THEN 'nízka' WHEN 'medium' THEN 'stredná' WHEN 'high' THEN 'vysoká' ELSE 'kritická' END
$$;

CREATE OR REPLACE FUNCTION quality.notify_issue() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_proj text; v_reopen boolean := TG_OP = 'UPDATE' AND OLD.status = 'resolved' AND NEW.status = 'open';
BEGIN
  IF NEW.responsible_user_id IS NULL OR NEW.responsible_user_id = auth.uid() OR NEW.status <> 'open'
     OR (TG_OP = 'UPDATE' AND NOT v_reopen AND NEW.responsible_user_id IS NOT DISTINCT FROM OLD.responsible_user_id) THEN
    RETURN NULL;
  END IF;
  SELECT project_number INTO v_proj FROM projects.projects WHERE id = NEW.project_id;
  IF v_reopen THEN
    PERFORM core.enqueue_email(NEW.organization_id, NEW.responsible_user_id, 'quality_issue',
      'Nedostatok vrátený na dopracovanie: ' || NEW.title || ' (' || v_proj || ')',
      'Odstránenie nedostatku „' || NEW.title || '“ na stavbe ' || v_proj || ' nebolo potvrdené.'
        || coalesce(E'\nDôvod: ' || NEW.reopen_reason, ''),
      '/quality/issues/' || NEW.id, 'quality_reopen:' || NEW.id || ':' || NEW.reopen_count);
    RETURN NULL;
  END IF;
  PERFORM core.enqueue_email(NEW.organization_id, NEW.responsible_user_id, 'quality_issue',
    'Pridelený nedostatok: ' || NEW.title || ' (' || v_proj || ')',
    'Na stavbe ' || v_proj || ' vám bol pridelený nedostatok „' || NEW.title || '“ (závažnosť ' || quality.severity_label(NEW.severity)
      || coalesce(', termín odstránenia ' || to_char(NEW.due_date, 'DD.MM.YYYY'), '') || ').'
      || coalesce(E'\nNápravné opatrenie: ' || NEW.corrective_action, ''),
    '/quality/issues/' || NEW.id, 'quality_issue:' || NEW.id || ':' || NEW.responsible_user_id);
  RETURN NULL;
END $$;
CREATE TRIGGER notify_issue AFTER INSERT OR UPDATE OF responsible_user_id, status ON quality.issues
  FOR EACH ROW EXECUTE FUNCTION quality.notify_issue();

-- Nové hlásenie BOZP: tým, ktorí smú udalosti na stavbe uzatvárať. Bez osobných údajov o zranení.
CREATE OR REPLACE FUNCTION quality.notify_incident() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_user uuid; v_prev text; v_ok boolean; v_proj text;
BEGIN
  SELECT project_number INTO v_proj FROM projects.projects WHERE id = NEW.project_id;
  FOR v_user IN SELECT * FROM core._members(NEW.organization_id, NEW.created_by) LOOP
    v_prev := core._act_as(v_user);
    v_ok := core.has_project_permission(NEW.project_id, 'safety.manage');
    PERFORM core._act_restore(v_prev);
    IF v_ok THEN
      PERFORM core.enqueue_email(NEW.organization_id, v_user, 'safety_report',
        'BOZP – ' || CASE NEW.kind WHEN 'hazard' THEN 'hlásenie nebezpečenstva' WHEN 'near_miss' THEN 'skoronehoda'
                                    WHEN 'injury' THEN 'úraz' WHEN 'ppe_violation' THEN 'porušenie OOPP' ELSE 'udalosť' END
          || ' (' || v_proj || ')',
        'Na stavbe ' || v_proj || ' bola nahlásená udalosť BOZP (závažnosť ' || quality.severity_label(NEW.severity) || ', '
          || to_char(NEW.occurred_at AT TIME ZONE 'Europe/Bratislava', 'DD.MM.YYYY HH24:MI') || ').'
          || coalesce(E'\nMiesto: ' || NEW.location, '') || E'\nPodrobnosti nájdete v aplikácii.',
        '/quality/incidents/' || NEW.id, 'safety_report:' || NEW.id || ':' || v_user);
    END IF;
  END LOOP;
  RETURN NULL;
END $$;
CREATE TRIGGER notify_incident AFTER INSERT ON quality.safety_incidents FOR EACH ROW EXECUTE FUNCTION quality.notify_incident();
