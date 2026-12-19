-- =====================================================================
-- MVP 2 / modul 2: stavebný denník a úlohy na stavbe.
--
-- Stavebný denník:
--  * jeden denný záznam na stavbu a deň, nie do budúcnosti,
--  * podpisom (stavbyvedúci) sa záznam uzamkne a je nemenný a nezmazateľný,
--  * neskoršie opravy a doplnky sa zapisujú iba ako samostatné nemenné doplnky,
--  * každá zmena je v audit logu.
-- Úlohy:
--  * zadáva ich vedenie stavby, riešiteľ musí byť aktívny člen firmy,
--  * riešiteľ s oprávnením tasks.own mení iba stav vlastnej úlohy.
-- =====================================================================

CREATE SCHEMA diary;
CREATE SCHEMA tasks;

CREATE TYPE diary.entry_status AS ENUM ('draft', 'signed');
CREATE TYPE diary.weather AS ENUM ('sunny', 'cloudy', 'rain', 'storm', 'snow', 'fog', 'wind', 'frost');
CREATE TYPE tasks.task_status AS ENUM ('open', 'in_progress', 'done', 'cancelled');
CREATE TYPE tasks.task_priority AS ENUM ('low', 'normal', 'high', 'urgent');

-- ---------------------------------------------------------------------
-- Oprávnenia
-- ---------------------------------------------------------------------
INSERT INTO core.permissions (code, module, description, is_sensitive) VALUES
  ('diary.read.assigned',  'diary', 'Čítať stavebný denník pridelených stavieb', false),
  ('diary.read.all',       'diary', 'Čítať stavebný denník všetkých stavieb', false),
  ('diary.write.assigned', 'diary', 'Zapisovať do denníka pridelených stavieb', false),
  ('diary.write.all',      'diary', 'Zapisovať do denníka všetkých stavieb', false),
  ('diary.sign.assigned',  'diary', 'Podpisovať denné záznamy pridelených stavieb', true),
  ('diary.sign.all',       'diary', 'Podpisovať denné záznamy všetkých stavieb', true),
  ('tasks.read.assigned',  'tasks', 'Vidieť úlohy pridelených stavieb', false),
  ('tasks.read.all',       'tasks', 'Vidieť úlohy všetkých stavieb', false),
  ('tasks.manage.assigned','tasks', 'Zadávať a upravovať úlohy pridelených stavieb', false),
  ('tasks.manage.all',     'tasks', 'Zadávať a upravovať úlohy všetkých stavieb', false),
  ('tasks.own',            'tasks', 'Vidieť vlastné úlohy a meniť ich stav', false);

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, p.code FROM core.roles r CROSS JOIN core.permissions p
WHERE r.code = 'owner' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, x.code
FROM core.roles r
JOIN (VALUES
  ('project_manager', 'diary.read.assigned'), ('project_manager', 'diary.write.assigned'), ('project_manager', 'diary.sign.assigned'),
  ('project_manager', 'tasks.read.assigned'), ('project_manager', 'tasks.manage.assigned'), ('project_manager', 'tasks.own'),
  ('site_manager', 'diary.read.assigned'), ('site_manager', 'diary.write.assigned'), ('site_manager', 'diary.sign.assigned'),
  ('site_manager', 'tasks.read.assigned'), ('site_manager', 'tasks.manage.assigned'), ('site_manager', 'tasks.own'),
  ('foreman', 'diary.read.assigned'), ('foreman', 'diary.write.assigned'),
  ('foreman', 'tasks.read.assigned'), ('foreman', 'tasks.manage.assigned'), ('foreman', 'tasks.own'),
  ('warehouse', 'tasks.own'), ('employee', 'tasks.own'), ('subcontractor', 'tasks.own')
) AS x (role_code, code) ON x.role_code = r.code AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- Stavebný denník
-- ---------------------------------------------------------------------
CREATE TABLE diary.entries (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  entry_date date NOT NULL CHECK (entry_date >= DATE '2000-01-01'),
  weather diary.weather,
  temperature_min numeric(4,1) CHECK (temperature_min BETWEEN -50 AND 60),
  temperature_max numeric(4,1) CHECK (temperature_max BETWEEN -50 AND 60),
  workers_count integer CHECK (workers_count BETWEEN 0 AND 10000),
  work_description text NOT NULL CHECK (length(btrim(work_description)) BETWEEN 1 AND 10000),
  materials text CHECK (materials IS NULL OR length(materials) <= 5000),
  machinery text CHECK (machinery IS NULL OR length(machinery) <= 5000),
  inspections text CHECK (inspections IS NULL OR length(inspections) <= 5000),
  events text CHECK (events IS NULL OR length(events) <= 5000),
  status diary.entry_status NOT NULL DEFAULT 'draft',
  signed_at timestamptz,
  signed_by uuid REFERENCES core.users (id),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  UNIQUE (project_id, entry_date),
  CHECK (temperature_min IS NULL OR temperature_max IS NULL OR temperature_min <= temperature_max),
  CHECK ((status = 'signed') = (signed_at IS NOT NULL AND signed_by IS NOT NULL))
);
CREATE INDEX diary_entries_project_date_idx ON diary.entries (project_id, entry_date DESC);

CREATE TABLE diary.addenda (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  entry_id uuid NOT NULL REFERENCES diary.entries (id) ON DELETE RESTRICT,
  project_id uuid NOT NULL,
  text text NOT NULL CHECK (length(btrim(text)) BETWEEN 3 AND 5000),
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL REFERENCES core.users (id)
);
CREATE INDEX diary_addenda_entry_idx ON diary.addenda (entry_id, created_at);

-- ---------------------------------------------------------------------
-- Úlohy
-- ---------------------------------------------------------------------
CREATE TABLE tasks.tasks (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  title text NOT NULL CHECK (length(btrim(title)) BETWEEN 3 AND 200),
  description text CHECK (description IS NULL OR length(description) <= 5000),
  assignee_id uuid REFERENCES core.users (id),
  due_date date,
  priority tasks.task_priority NOT NULL DEFAULT 'normal',
  status tasks.task_status NOT NULL DEFAULT 'open',
  completed_at timestamptz,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  CHECK ((status = 'done') = (completed_at IS NOT NULL))
);
CREATE INDEX tasks_project_idx ON tasks.tasks (project_id, status, due_date);
CREATE INDEX tasks_assignee_idx ON tasks.tasks (assignee_id, status) WHERE assignee_id IS NOT NULL;

-- ---------------------------------------------------------------------
-- Triggery
-- ---------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['diary.entries', 'tasks.tasks'] LOOP
    EXECUTE format('CREATE TRIGGER stamp_creator BEFORE INSERT ON %s FOR EACH ROW EXECUTE FUNCTION core.stamp_creator()', t);
    EXECUTE format('CREATE TRIGGER touch_row BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
    EXECUTE format('CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.audit_row()', t);
  END LOOP;
END $$;
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON diary.addenda
  FOR EACH ROW EXECUTE FUNCTION core.audit_row();

CREATE OR REPLACE FUNCTION diary.guard_entry() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE v_flow boolean := coalesce(current_setting('app.diary_sign', true), '') = 'on';
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.status = 'signed' THEN
      RAISE EXCEPTION 'Podpísaný denný záznam nie je možné zmazať.' USING ERRCODE = 'P0409';
    END IF;
    RETURN OLD;
  END IF;
  IF TG_OP = 'INSERT' THEN
    NEW.status := 'draft'; NEW.signed_at := NULL; NEW.signed_by := NULL;
  ELSE
    IF OLD.status = 'signed' THEN
      RAISE EXCEPTION 'Podpísaný denný záznam je uzamknutý. Opravu zapíšte ako doplnok.' USING ERRCODE = 'P0409';
    END IF;
    IF NEW.project_id <> OLD.project_id THEN
      RAISE EXCEPTION 'Záznam nie je možné presunúť na inú stavbu.' USING ERRCODE = 'P0422';
    END IF;
    IF NOT v_flow AND (NEW.status, NEW.signed_at, NEW.signed_by) IS DISTINCT FROM (OLD.status, OLD.signed_at, OLD.signed_by) THEN
      RAISE EXCEPTION 'Záznam sa podpisuje iba funkciou podpisu.' USING ERRCODE = 'P0403';
    END IF;
  END IF;
  IF NEW.entry_date > current_date THEN
    RAISE EXCEPTION 'Do denníka nie je možné zapisovať dopredu.' USING ERRCODE = 'P0422';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_entry BEFORE INSERT OR UPDATE OR DELETE ON diary.entries
  FOR EACH ROW EXECUTE FUNCTION diary.guard_entry();

-- Doplnky sú nemenné a nezmazateľné (aj pre vlastníka databázových práv cez API).
CREATE OR REPLACE FUNCTION diary.guard_addendum() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  RAISE EXCEPTION 'Doplnok denníka je nemenný.' USING ERRCODE = 'P0409';
END $$;
CREATE TRIGGER guard_addendum BEFORE UPDATE OR DELETE ON diary.addenda
  FOR EACH ROW EXECUTE FUNCTION diary.guard_addendum();

CREATE OR REPLACE FUNCTION tasks.guard_task() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_manager boolean := core.has_project_permission(NEW.project_id, 'tasks.manage');
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.project_id <> OLD.project_id THEN
    RAISE EXCEPTION 'Úlohu nie je možné presunúť na inú stavbu.' USING ERRCODE = 'P0422';
  END IF;
  -- Riešiteľ bez práva spravovať úlohy smie meniť iba stav (nie zrušiť) vlastnej úlohy.
  IF TG_OP = 'UPDATE' AND NOT v_manager THEN
    IF OLD.assignee_id IS DISTINCT FROM auth.uid() THEN
      RAISE EXCEPTION 'Túto úlohu nemáte oprávnenie meniť.' USING ERRCODE = 'P0403';
    END IF;
    IF (NEW.title, NEW.description, NEW.assignee_id, NEW.due_date, NEW.priority)
       IS DISTINCT FROM (OLD.title, OLD.description, OLD.assignee_id, OLD.due_date, OLD.priority) THEN
      RAISE EXCEPTION 'Riešiteľ môže meniť iba stav úlohy.' USING ERRCODE = 'P0403';
    END IF;
    IF NEW.status = 'cancelled' OR OLD.status = 'cancelled' THEN
      RAISE EXCEPTION 'Zrušiť alebo obnoviť úlohu môže iba vedenie stavby.' USING ERRCODE = 'P0403';
    END IF;
  END IF;
  IF NEW.assignee_id IS NOT NULL AND (TG_OP = 'INSERT' OR NEW.assignee_id IS DISTINCT FROM OLD.assignee_id)
     AND NOT EXISTS (SELECT 1 FROM core.user_roles ur WHERE ur.organization_id = NEW.organization_id
                     AND ur.user_id = NEW.assignee_id AND ur.status = 'active' AND ur.record_status = 'active') THEN
    RAISE EXCEPTION 'Riešiteľ musí byť aktívny člen firmy.' USING ERRCODE = 'P0422';
  END IF;
  -- Dátum dokončenia nastavuje databáza podľa stavu.
  IF NEW.status = 'done' THEN
    NEW.completed_at := CASE WHEN TG_OP = 'UPDATE' AND OLD.status = 'done' THEN OLD.completed_at ELSE now() END;
  ELSE
    NEW.completed_at := NULL;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_task BEFORE INSERT OR UPDATE ON tasks.tasks
  FOR EACH ROW EXECUTE FUNCTION tasks.guard_task();

-- ---------------------------------------------------------------------
-- Funkcie
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION diary.sign_entry(p_id uuid, p_expected_version integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE e diary.entries;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  SELECT * INTO e FROM diary.entries WHERE id = p_id FOR UPDATE;
  IF e.id IS NULL OR NOT core.has_project_permission(e.project_id, 'diary.read') THEN
    RAISE EXCEPTION 'Záznam neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF NOT core.has_project_permission(e.project_id, 'diary.sign') THEN
    RAISE EXCEPTION 'Na podpis denných záznamov tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF e.status = 'signed' THEN
    RAISE EXCEPTION 'Záznam je už podpísaný.' USING ERRCODE = 'P0409';
  END IF;
  IF e.version <> p_expected_version THEN
    RAISE EXCEPTION 'Záznam medzitým zmenil iný používateľ. Skontrolujte ho a podpíšte znova.' USING ERRCODE = 'P0409';
  END IF;
  PERFORM set_config('app.diary_sign', 'on', true);
  UPDATE diary.entries SET status = 'signed', signed_at = now(), signed_by = auth.uid() WHERE id = p_id;
  PERFORM set_config('app.diary_sign', '', true);
END $$;

CREATE OR REPLACE FUNCTION diary.add_addendum(p_entry uuid, p_text text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE e diary.entries; v_id uuid := extensions.gen_random_uuid();
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  SELECT * INTO e FROM diary.entries WHERE id = p_entry;
  IF e.id IS NULL OR NOT core.has_project_permission(e.project_id, 'diary.read') THEN
    RAISE EXCEPTION 'Záznam neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF NOT core.has_project_permission(e.project_id, 'diary.write') THEN
    RAISE EXCEPTION 'Do denníka tejto stavby nemáte oprávnenie zapisovať.' USING ERRCODE = 'P0403';
  END IF;
  IF e.status <> 'signed' THEN
    RAISE EXCEPTION 'Nepodpísaný záznam upravte priamo; doplnok sa pridáva iba k podpísanému.' USING ERRCODE = 'P0409';
  END IF;
  INSERT INTO diary.addenda (id, organization_id, entry_id, project_id, text, created_by)
  VALUES (v_id, e.organization_id, e.id, e.project_id, btrim(p_text), auth.uid());
  RETURN v_id;
END $$;

-- Meno kolegu na zobrazenie (podpis, autor doplnku, riešiteľ). Iba meno, nie e-mail,
-- a iba ak volajúci a dotyčný sú aktívni členovia tej istej firmy.
CREATE OR REPLACE FUNCTION core.colleague_name(p_org uuid, p_user uuid) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT coalesce(nullif(btrim(u.full_name), ''), 'Používateľ')
  FROM core.users u
  WHERE u.id = p_user AND core.is_member(p_org)
    AND EXISTS (SELECT 1 FROM core.user_roles ur WHERE ur.organization_id = p_org AND ur.user_id = p_user
                AND ur.record_status = 'active')
$$;
REVOKE ALL ON FUNCTION core.colleague_name(uuid, uuid) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION core.colleague_name(uuid, uuid) TO authenticated;

-- Kandidáti na riešiteľa úlohy: aktívni členovia firmy pridelení na stavbu (iba meno).
CREATE OR REPLACE FUNCTION tasks.assignable_users(p_project uuid) RETURNS TABLE (user_id uuid, full_name text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NOT core.has_project_permission(p_project, 'tasks.manage') THEN
    RAISE EXCEPTION 'Na zadávanie úloh tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  RETURN QUERY
  SELECT DISTINCT u.id, coalesce(nullif(btrim(u.full_name), ''), u.email::text)
  FROM core.user_project_assignments a
  JOIN projects.projects p ON p.id = a.project_id
  JOIN core.users u ON u.id = a.user_id
  JOIN core.user_roles ur ON ur.user_id = u.id AND ur.organization_id = p.organization_id
       AND ur.status = 'active' AND ur.record_status = 'active'
  WHERE a.project_id = p_project AND a.record_status = 'active'
  ORDER BY 2;
END $$;

-- ---------------------------------------------------------------------
-- RLS a práva
-- ---------------------------------------------------------------------
ALTER TABLE diary.entries ENABLE ROW LEVEL SECURITY;
ALTER TABLE diary.addenda ENABLE ROW LEVEL SECURITY;
ALTER TABLE tasks.tasks ENABLE ROW LEVEL SECURITY;

CREATE POLICY entries_select ON diary.entries FOR SELECT USING (core.has_project_permission(project_id, 'diary.read'));
CREATE POLICY entries_insert ON diary.entries FOR INSERT WITH CHECK (core.has_project_permission(project_id, 'diary.write'));
CREATE POLICY entries_update ON diary.entries FOR UPDATE
  USING (core.has_project_permission(project_id, 'diary.write'))
  WITH CHECK (core.has_project_permission(project_id, 'diary.write'));
CREATE POLICY entries_delete ON diary.entries FOR DELETE USING (core.has_project_permission(project_id, 'diary.write'));
CREATE POLICY addenda_select ON diary.addenda FOR SELECT USING (core.has_project_permission(project_id, 'diary.read'));

CREATE POLICY tasks_select ON tasks.tasks FOR SELECT USING (
  core.has_project_permission(project_id, 'tasks.read')
  OR (assignee_id = auth.uid() AND core.has_permission(organization_id, 'tasks.own')));
CREATE POLICY tasks_insert ON tasks.tasks FOR INSERT WITH CHECK (core.has_project_permission(project_id, 'tasks.manage'));
CREATE POLICY tasks_update ON tasks.tasks FOR UPDATE
  USING (core.has_project_permission(project_id, 'tasks.manage')
         OR (assignee_id = auth.uid() AND core.has_permission(organization_id, 'tasks.own')))
  WITH CHECK (core.has_project_permission(project_id, 'tasks.manage')
         OR (assignee_id = auth.uid() AND core.has_permission(organization_id, 'tasks.own')));
CREATE POLICY tasks_delete ON tasks.tasks FOR DELETE USING (core.has_project_permission(project_id, 'tasks.manage'));

REVOKE ALL ON ALL TABLES IN SCHEMA diary, tasks FROM anon, authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA diary, tasks FROM PUBLIC, anon;
GRANT USAGE ON SCHEMA diary, tasks TO authenticated, service_role;

GRANT SELECT, DELETE ON diary.entries TO authenticated;
GRANT INSERT (id, organization_id, project_id, entry_date, weather, temperature_min, temperature_max, workers_count,
              work_description, materials, machinery, inspections, events) ON diary.entries TO authenticated;
GRANT UPDATE (entry_date, weather, temperature_min, temperature_max, workers_count, work_description, materials,
              machinery, inspections, events) ON diary.entries TO authenticated;
GRANT SELECT ON diary.addenda TO authenticated;

GRANT SELECT, DELETE ON tasks.tasks TO authenticated;
GRANT INSERT (id, organization_id, project_id, title, description, assignee_id, due_date, priority) ON tasks.tasks TO authenticated;
GRANT UPDATE (title, description, assignee_id, due_date, priority, status) ON tasks.tasks TO authenticated;

GRANT EXECUTE ON FUNCTION diary.sign_entry(uuid, integer), diary.add_addendum(uuid, text), tasks.assignable_users(uuid)
  TO authenticated;
