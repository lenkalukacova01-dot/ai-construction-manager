-- =====================================================================
-- MVP 2: harmonogram stavby – etapy, činnosti, závislosti (koniec–začiatok s posunom), základný plán.
--
--  * činnosť má plánovaný začiatok a koniec (vrátane), trvanie v kalendárnych dňoch,
--    zodpovednú osobu, plánované hodiny, percento plnenia a stav podľa zadania (bod 10),
--  * závislosti iba v rámci jednej stavby, bez cyklov (kontrola v databáze),
--  * výpočet kritickej cesty a posun nadväzných činností robí API deterministicky z týchto dát,
--  * základný plán (baseline) sa uloží jedným krokom a slúži na meranie oneskorení,
--  * úlohy (tasks.tasks) sa môžu priradiť k činnosti harmonogramu.
-- =====================================================================

CREATE SCHEMA schedule;

CREATE TYPE schedule.activity_status AS ENUM
  ('new', 'ready', 'waiting_material', 'in_progress', 'paused', 'review', 'done', 'approved');

INSERT INTO core.permissions (code, module, description, is_sensitive) VALUES
  ('schedule.read.assigned',   'schedule', 'Vidieť harmonogram pridelených stavieb', false),
  ('schedule.read.all',        'schedule', 'Vidieť harmonogram všetkých stavieb', false),
  ('schedule.manage.assigned', 'schedule', 'Plánovať harmonogram pridelených stavieb', false),
  ('schedule.manage.all',      'schedule', 'Plánovať harmonogram všetkých stavieb', false);

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, p.code FROM core.roles r CROSS JOIN core.permissions p
WHERE r.code = 'owner' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, x.code FROM core.roles r
JOIN (VALUES
  ('project_manager', 'schedule.read.assigned'), ('project_manager', 'schedule.manage.assigned'),
  ('site_manager', 'schedule.read.assigned'), ('site_manager', 'schedule.manage.assigned'),
  ('foreman', 'schedule.read.assigned'),
  ('employee', 'schedule.read.assigned'),
  ('subcontractor', 'schedule.read.assigned'),
  ('accountant', 'schedule.read.all')
) AS x (role_code, code) ON x.role_code = r.code AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- Tabuľky
-- ---------------------------------------------------------------------
CREATE TABLE schedule.phases (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 200),
  position integer NOT NULL DEFAULT 0,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  UNIQUE (organization_id, id),
  UNIQUE (project_id, id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX phases_name_uq ON schedule.phases (project_id, lower(name));

CREATE TABLE schedule.activities (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  phase_id uuid,
  code text CHECK (code IS NULL OR code ~ '^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$'),
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 200),
  description text CHECK (description IS NULL OR length(description) <= 5000),
  start_date date NOT NULL CHECK (start_date BETWEEN DATE '2000-01-01' AND DATE '2100-12-31'),
  end_date date NOT NULL,
  duration_days integer GENERATED ALWAYS AS (end_date - start_date + 1) STORED,
  responsible_id uuid REFERENCES core.users (id),
  team text CHECK (team IS NULL OR length(team) <= 200),
  planned_hours numeric(10,2) CHECK (planned_hours IS NULL OR planned_hours >= 0),
  progress_pct numeric(5,2) NOT NULL DEFAULT 0 CHECK (progress_pct BETWEEN 0 AND 100),
  status schedule.activity_status NOT NULL DEFAULT 'new',
  budget_code text CHECK (budget_code IS NULL OR budget_code ~ '^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$'),
  is_milestone boolean NOT NULL DEFAULT false,
  baseline_start date,
  baseline_end date,
  actual_start date,
  actual_end date,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  CHECK (end_date >= start_date),
  CHECK (NOT is_milestone OR end_date = start_date),
  CHECK ((baseline_start IS NULL) = (baseline_end IS NULL)),
  CHECK (actual_end IS NULL OR (actual_start IS NOT NULL AND actual_end >= actual_start)),
  UNIQUE (project_id, id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  -- Etapa musí patriť tej istej stavbe.
  FOREIGN KEY (project_id, phase_id) REFERENCES schedule.phases (project_id, id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX activities_code_uq ON schedule.activities (project_id, lower(code)) WHERE code IS NOT NULL;
CREATE INDEX activities_project_idx ON schedule.activities (project_id, start_date);
CREATE INDEX activities_responsible_idx ON schedule.activities (responsible_id) WHERE responsible_id IS NOT NULL;

CREATE TABLE schedule.dependencies (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  predecessor_id uuid NOT NULL,
  successor_id uuid NOT NULL,
  -- Posun v kalendárnych dňoch medzi koncom predchodcu a začiatkom nástupcu (môže byť záporný = prekrytie).
  lag_days integer NOT NULL DEFAULT 0 CHECK (lag_days BETWEEN -365 AND 365),
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  CHECK (predecessor_id <> successor_id),
  UNIQUE (predecessor_id, successor_id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (project_id, predecessor_id) REFERENCES schedule.activities (project_id, id) ON DELETE CASCADE,
  FOREIGN KEY (project_id, successor_id) REFERENCES schedule.activities (project_id, id) ON DELETE CASCADE
);
CREATE INDEX dependencies_successor_idx ON schedule.dependencies (successor_id);

ALTER TABLE tasks.tasks ADD COLUMN activity_id uuid;
ALTER TABLE tasks.tasks ADD CONSTRAINT tasks_activity_fk
  FOREIGN KEY (project_id, activity_id) REFERENCES schedule.activities (project_id, id) ON DELETE SET NULL (activity_id);

-- ---------------------------------------------------------------------
-- Triggery
-- ---------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['schedule.phases', 'schedule.activities'] LOOP
    EXECUTE format('CREATE TRIGGER stamp_creator BEFORE INSERT ON %s FOR EACH ROW EXECUTE FUNCTION core.stamp_creator()', t);
    EXECUTE format('CREATE TRIGGER touch_row BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['schedule.phases', 'schedule.activities', 'schedule.dependencies'] LOOP
    EXECUTE format('CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.audit_row()', t);
  END LOOP;
END $$;

CREATE OR REPLACE FUNCTION schedule.stamp_dependency() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  NEW.created_by := coalesce(auth.uid(), NEW.created_by);
  NEW.created_at := now();
  RETURN NEW;
END $$;
CREATE TRIGGER stamp_dependency BEFORE INSERT ON schedule.dependencies FOR EACH ROW EXECUTE FUNCTION schedule.stamp_dependency();

-- Zodpovedná osoba smie meniť iba plnenie, stav (nie schválenie) a skutočné termíny svojej činnosti.
CREATE OR REPLACE FUNCTION schedule.guard_activity() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_manager boolean := core.has_project_permission(NEW.project_id, 'schedule.manage');
BEGIN
  IF TG_OP = 'UPDATE' AND (NEW.project_id <> OLD.project_id OR NEW.organization_id <> OLD.organization_id) THEN
    RAISE EXCEPTION 'Činnosť nie je možné presunúť na inú stavbu.' USING ERRCODE = 'P0422';
  END IF;
  IF TG_OP = 'UPDATE' AND NOT v_manager THEN
    IF OLD.responsible_id IS DISTINCT FROM auth.uid() THEN
      RAISE EXCEPTION 'Túto činnosť nemáte oprávnenie meniť.' USING ERRCODE = 'P0403';
    END IF;
    IF (NEW.phase_id, NEW.code, NEW.name, NEW.description, NEW.start_date, NEW.end_date, NEW.responsible_id, NEW.team,
        NEW.planned_hours, NEW.budget_code, NEW.is_milestone, NEW.baseline_start, NEW.baseline_end)
       IS DISTINCT FROM
       (OLD.phase_id, OLD.code, OLD.name, OLD.description, OLD.start_date, OLD.end_date, OLD.responsible_id, OLD.team,
        OLD.planned_hours, OLD.budget_code, OLD.is_milestone, OLD.baseline_start, OLD.baseline_end) THEN
      RAISE EXCEPTION 'Zodpovedná osoba môže meniť iba plnenie, stav a skutočné termíny.' USING ERRCODE = 'P0403';
    END IF;
    IF NEW.status = 'approved' OR OLD.status = 'approved' THEN
      RAISE EXCEPTION 'Schváliť dokončenú činnosť môže iba vedenie stavby.' USING ERRCODE = 'P0403';
    END IF;
  END IF;
  IF NEW.responsible_id IS NOT NULL AND (TG_OP = 'INSERT' OR NEW.responsible_id IS DISTINCT FROM OLD.responsible_id)
     AND NOT EXISTS (SELECT 1 FROM core.user_roles ur WHERE ur.organization_id = NEW.organization_id
                     AND ur.user_id = NEW.responsible_id AND ur.status = 'active' AND ur.record_status = 'active') THEN
    RAISE EXCEPTION 'Zodpovedná osoba musí byť aktívny člen firmy.' USING ERRCODE = 'P0422';
  END IF;
  -- Konzistencia stavu a plnenia.
  IF NEW.status = 'approved' AND (TG_OP = 'INSERT' OR OLD.status NOT IN ('done', 'approved')) THEN
    RAISE EXCEPTION 'Schváliť možno iba dokončenú činnosť.' USING ERRCODE = 'P0422';
  END IF;
  IF NEW.status IN ('done', 'approved') THEN
    NEW.progress_pct := 100;
    NEW.actual_start := coalesce(NEW.actual_start, least(current_date, NEW.start_date));
    NEW.actual_end := coalesce(NEW.actual_end, greatest(current_date, NEW.actual_start));
  ELSIF TG_OP = 'UPDATE' AND NEW.progress_pct = 100 AND OLD.progress_pct < 100 THEN
    -- Plnenie 100 % ešte neznamená prevzatie: činnosť ide na kontrolu.
    NEW.status := 'review';
  END IF;
  IF NEW.status IN ('in_progress', 'review') AND NEW.actual_start IS NULL THEN
    NEW.actual_start := least(current_date, NEW.start_date);
  END IF;
  IF NEW.status NOT IN ('done', 'approved') THEN
    NEW.actual_end := NULL;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_activity BEFORE INSERT OR UPDATE ON schedule.activities
  FOR EACH ROW EXECUTE FUNCTION schedule.guard_activity();

-- Závislosti bez cyklov (súbežné vkladanie serializuje zámok stavby).
CREATE OR REPLACE FUNCTION schedule.guard_dependency() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  PERFORM 1 FROM projects.projects WHERE id = NEW.project_id FOR UPDATE;
  IF EXISTS (
    WITH RECURSIVE reach (id) AS (
      SELECT d.successor_id FROM schedule.dependencies d WHERE d.predecessor_id = NEW.successor_id
      UNION
      SELECT d.successor_id FROM schedule.dependencies d JOIN reach r ON d.predecessor_id = r.id
    ) SELECT 1 FROM reach WHERE id = NEW.predecessor_id
  ) THEN
    RAISE EXCEPTION 'Závislosť by vytvorila cyklus v harmonograme.' USING ERRCODE = 'P0422';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_dependency BEFORE INSERT ON schedule.dependencies
  FOR EACH ROW EXECUTE FUNCTION schedule.guard_dependency();

-- Priradenie úlohy k činnosti mení iba vedenie úloh.
CREATE OR REPLACE FUNCTION tasks.guard_task_activity() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF (TG_OP = 'INSERT' AND NEW.activity_id IS NOT NULL OR TG_OP = 'UPDATE' AND NEW.activity_id IS DISTINCT FROM OLD.activity_id)
     AND NOT core.has_project_permission(NEW.project_id, 'tasks.manage') THEN
    RAISE EXCEPTION 'Priradiť úlohu k činnosti harmonogramu môže iba vedenie stavby.' USING ERRCODE = 'P0403';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_task_activity BEFORE INSERT OR UPDATE ON tasks.tasks
  FOR EACH ROW EXECUTE FUNCTION tasks.guard_task_activity();

-- Uloží aktuálne plánované termíny ako základný plán celej stavby.
CREATE OR REPLACE FUNCTION schedule.set_baseline(p_project uuid) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE n integer;
BEGIN
  IF NOT core.has_project_permission(p_project, 'schedule.manage') THEN
    RAISE EXCEPTION 'Na plánovanie harmonogramu tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  UPDATE schedule.activities SET baseline_start = start_date, baseline_end = end_date WHERE project_id = p_project;
  GET DIAGNOSTICS n = ROW_COUNT;
  IF n = 0 THEN
    RAISE EXCEPTION 'Harmonogram nemá žiadne činnosti.' USING ERRCODE = 'P0422';
  END IF;
  RETURN n;
END $$;

-- ---------------------------------------------------------------------
-- RLS a práva
-- ---------------------------------------------------------------------
ALTER TABLE schedule.phases ENABLE ROW LEVEL SECURITY;
ALTER TABLE schedule.activities ENABLE ROW LEVEL SECURITY;
ALTER TABLE schedule.dependencies ENABLE ROW LEVEL SECURITY;

CREATE POLICY phases_select ON schedule.phases FOR SELECT USING (core.has_project_permission(project_id, 'schedule.read'));
CREATE POLICY phases_write ON schedule.phases FOR ALL USING (core.has_project_permission(project_id, 'schedule.manage'))
  WITH CHECK (core.has_project_permission(project_id, 'schedule.manage'));
CREATE POLICY activities_select ON schedule.activities FOR SELECT USING (
  core.has_project_permission(project_id, 'schedule.read') OR responsible_id = auth.uid());
CREATE POLICY activities_insert ON schedule.activities FOR INSERT WITH CHECK (core.has_project_permission(project_id, 'schedule.manage'));
CREATE POLICY activities_update ON schedule.activities FOR UPDATE
  USING (core.has_project_permission(project_id, 'schedule.manage') OR responsible_id = auth.uid())
  WITH CHECK (core.has_project_permission(project_id, 'schedule.manage') OR responsible_id = auth.uid());
CREATE POLICY activities_delete ON schedule.activities FOR DELETE USING (core.has_project_permission(project_id, 'schedule.manage'));
CREATE POLICY dependencies_select ON schedule.dependencies FOR SELECT USING (core.has_project_permission(project_id, 'schedule.read'));
CREATE POLICY dependencies_insert ON schedule.dependencies FOR INSERT WITH CHECK (core.has_project_permission(project_id, 'schedule.manage'));
CREATE POLICY dependencies_delete ON schedule.dependencies FOR DELETE USING (core.has_project_permission(project_id, 'schedule.manage'));

REVOKE ALL ON ALL TABLES IN SCHEMA schedule FROM anon, authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA schedule FROM PUBLIC, anon;
GRANT USAGE ON SCHEMA schedule TO authenticated, service_role;
GRANT SELECT, DELETE ON schedule.phases, schedule.activities, schedule.dependencies TO authenticated;
GRANT INSERT (id, organization_id, project_id, name, position) ON schedule.phases TO authenticated;
GRANT UPDATE (name, position) ON schedule.phases TO authenticated;
GRANT INSERT (id, organization_id, project_id, phase_id, code, name, description, start_date, end_date, responsible_id, team,
              planned_hours, progress_pct, status, budget_code, is_milestone) ON schedule.activities TO authenticated;
GRANT UPDATE (phase_id, code, name, description, start_date, end_date, responsible_id, team, planned_hours, progress_pct, status,
              budget_code, is_milestone, actual_start, actual_end) ON schedule.activities TO authenticated;
GRANT INSERT (id, organization_id, project_id, predecessor_id, successor_id, lag_days) ON schedule.dependencies TO authenticated;
GRANT INSERT (activity_id) ON tasks.tasks TO authenticated;
GRANT UPDATE (activity_id) ON tasks.tasks TO authenticated;
GRANT EXECUTE ON FUNCTION schedule.set_baseline(uuid) TO authenticated;
