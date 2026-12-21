-- =====================================================================
-- MVP 2 / modul 1: zamestnanci a dochádzka (hodiny na stavbách).
--
-- Tok: zápis (návrh) -> odoslanie -> schválenie / zamietnutie -> uzávierka mesiaca.
--  * schválené hodiny sa automaticky premietnu do skutočných nákladov
--    projektu (controlling.cost_entries, zdroj 'timesheet', typ 'labor'),
--    suma = hodiny × interná hodinová sadzba zamestnanca (snímka pri schválení),
--  * schvaľovateľ nemôže schváliť vlastné hodiny,
--  * za jeden deň má zamestnanec spolu najviac 24 hodín (naprieč stavbami),
--  * uzavretý mesiac je nemenný,
--  * hodinové sadzby vidí iba HR, účtovník a vlastník.
-- =====================================================================

CREATE SCHEMA workforce;

CREATE TYPE workforce.employment_type AS ENUM ('employee', 'contractor', 'agency');
CREATE TYPE workforce.work_type AS ENUM ('regular', 'overtime', 'night', 'weekend', 'holiday', 'travel');
CREATE TYPE workforce.entry_status AS ENUM ('draft', 'submitted', 'approved', 'rejected');

-- ---------------------------------------------------------------------
-- Oprávnenia
-- ---------------------------------------------------------------------
INSERT INTO core.permissions (code, module, description, is_sensitive) VALUES
  ('employees.read',            'workforce', 'Zobraziť zoznam zamestnancov', false),
  ('employees.manage',          'workforce', 'Spravovať zamestnancov', true),
  ('employees.rates.read',      'workforce', 'Vidieť a meniť hodinové sadzby', true),
  ('attendance.read.own',       'workforce', 'Vidieť vlastnú dochádzku', false),
  ('attendance.write.own',      'workforce', 'Zapisovať vlastné hodiny', false),
  ('attendance.read.assigned',  'workforce', 'Vidieť dochádzku na pridelených stavbách', false),
  ('attendance.read.all',       'workforce', 'Vidieť dochádzku celej firmy', true),
  ('attendance.write.assigned', 'workforce', 'Zapisovať hodiny tímu na pridelených stavbách', false),
  ('attendance.write.all',      'workforce', 'Zapisovať hodiny na všetkých stavbách', false),
  ('attendance.approve.assigned','workforce', 'Schvaľovať hodiny na pridelených stavbách', false),
  ('attendance.approve.all',    'workforce', 'Schvaľovať hodiny na všetkých stavbách', true),
  ('attendance.close',          'workforce', 'Uzatvárať mesiac dochádzky', true);

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, p.code FROM core.roles r CROSS JOIN core.permissions p
WHERE r.code = 'owner' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, x.code
FROM core.roles r
JOIN (VALUES
  ('project_manager', 'employees.read'), ('project_manager', 'attendance.read.own'), ('project_manager', 'attendance.write.own'),
  ('project_manager', 'attendance.read.assigned'), ('project_manager', 'attendance.write.assigned'),
  ('project_manager', 'attendance.approve.assigned'),
  ('site_manager', 'employees.read'), ('site_manager', 'attendance.read.own'), ('site_manager', 'attendance.write.own'),
  ('site_manager', 'attendance.read.assigned'), ('site_manager', 'attendance.write.assigned'),
  ('site_manager', 'attendance.approve.assigned'),
  ('foreman', 'employees.read'), ('foreman', 'attendance.read.own'), ('foreman', 'attendance.write.own'),
  ('foreman', 'attendance.read.assigned'), ('foreman', 'attendance.write.assigned'),
  ('warehouse', 'attendance.read.own'), ('warehouse', 'attendance.write.own'),
  ('employee', 'attendance.read.own'), ('employee', 'attendance.write.own'),
  ('accountant', 'employees.read'), ('accountant', 'employees.rates.read'), ('accountant', 'attendance.read.all'),
  ('hr', 'employees.read'), ('hr', 'employees.manage'), ('hr', 'employees.rates.read'), ('hr', 'attendance.read.all'),
  ('hr', 'attendance.approve.all'), ('hr', 'attendance.close')
) AS x (role_code, code) ON x.role_code = r.code AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- Tabuľky
-- ---------------------------------------------------------------------
CREATE TABLE workforce.employees (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE RESTRICT,
  user_id uuid REFERENCES core.users (id),
  first_name text NOT NULL CHECK (length(btrim(first_name)) BETWEEN 1 AND 100),
  last_name text NOT NULL CHECK (length(btrim(last_name)) BETWEEN 1 AND 100),
  personal_number text CHECK (personal_number IS NULL OR personal_number ~ '^[A-Za-z0-9._/-]{1,30}$'),
  position text CHECK (position IS NULL OR length(position) <= 100),
  employment_type workforce.employment_type NOT NULL DEFAULT 'employee',
  hourly_cost numeric(10,2) CHECK (hourly_cost IS NULL OR hourly_cost > 0),
  is_active boolean NOT NULL DEFAULT true,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  UNIQUE (organization_id, id)
);
CREATE UNIQUE INDEX employees_user_per_org ON workforce.employees (organization_id, user_id) WHERE user_id IS NOT NULL;
CREATE UNIQUE INDEX employees_number_per_org ON workforce.employees (organization_id, personal_number) WHERE personal_number IS NOT NULL;

CREATE TABLE workforce.time_entries (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  employee_id uuid NOT NULL,
  work_date date NOT NULL CHECK (work_date >= DATE '2000-01-01'),
  hours numeric(4,2) NOT NULL CHECK (hours > 0 AND hours <= 24),
  work_type workforce.work_type NOT NULL DEFAULT 'regular',
  budget_code text CHECK (budget_code IS NULL OR budget_code ~ '^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$'),
  note text CHECK (note IS NULL OR length(note) <= 1000),
  status workforce.entry_status NOT NULL DEFAULT 'draft',
  submitted_at timestamptz,
  approved_at timestamptz,
  approved_by uuid REFERENCES core.users (id),
  rejection_reason text CHECK (rejection_reason IS NULL OR length(rejection_reason) <= 500),
  cost_rate numeric(10,2),
  cost_amount numeric(12,2),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (organization_id, employee_id) REFERENCES workforce.employees (organization_id, id) ON DELETE RESTRICT,
  CHECK ((status = 'approved') = (approved_at IS NOT NULL AND cost_rate IS NOT NULL AND cost_amount IS NOT NULL)),
  CHECK (status <> 'rejected' OR rejection_reason IS NOT NULL)
);
CREATE INDEX time_entries_project_date_idx ON workforce.time_entries (project_id, work_date DESC);
CREATE INDEX time_entries_employee_date_idx ON workforce.time_entries (employee_id, work_date);

CREATE TABLE workforce.closed_periods (
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE RESTRICT,
  month date NOT NULL CHECK (month = date_trunc('month', month)::date),
  closed_at timestamptz NOT NULL DEFAULT now(),
  closed_by uuid REFERENCES core.users (id),
  PRIMARY KEY (organization_id, month)
);

-- Prepojenie nákladu na schválený záznam dochádzky.
ALTER TABLE controlling.cost_entries ADD COLUMN time_entry_id uuid UNIQUE REFERENCES workforce.time_entries (id);

-- ---------------------------------------------------------------------
-- Triggery
-- ---------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['workforce.employees', 'workforce.time_entries'] LOOP
    EXECUTE format('CREATE TRIGGER stamp_creator BEFORE INSERT ON %s FOR EACH ROW EXECUTE FUNCTION core.stamp_creator()', t);
    EXECUTE format('CREATE TRIGGER touch_row BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
    EXECUTE format('CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.audit_row()', t);
  END LOOP;
END $$;
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON workforce.closed_periods
  FOR EACH ROW EXECUTE FUNCTION core.audit_row();

-- Prepojený používateľ musí byť členom tej istej organizácie.
CREATE OR REPLACE FUNCTION workforce.guard_employee() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NEW.user_id IS NOT NULL AND (TG_OP = 'INSERT' OR NEW.user_id IS DISTINCT FROM OLD.user_id)
     AND NOT EXISTS (SELECT 1 FROM core.user_roles ur WHERE ur.organization_id = NEW.organization_id
                     AND ur.user_id = NEW.user_id AND ur.record_status = 'active') THEN
    RAISE EXCEPTION 'Prepojený používateľ nie je členom tejto organizácie.' USING ERRCODE = 'P0422';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_employee BEFORE INSERT OR UPDATE ON workforce.employees
  FOR EACH ROW EXECUTE FUNCTION workforce.guard_employee();

CREATE OR REPLACE FUNCTION workforce.is_closed(p_org uuid, p_date date) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (SELECT 1 FROM workforce.closed_periods c
                 WHERE c.organization_id = p_org AND c.month = date_trunc('month', p_date)::date)
$$;

CREATE OR REPLACE FUNCTION workforce.guard_time_entry() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  v_flow boolean := coalesce(current_setting('app.attendance_flow', true), '') = 'on';
  v_total numeric;
  v_rec workforce.time_entries := coalesce(NEW, OLD);
BEGIN
  -- Uzavretý mesiac (pôvodný aj nový dátum).
  IF workforce.is_closed(v_rec.organization_id, v_rec.work_date)
     OR (TG_OP = 'UPDATE' AND workforce.is_closed(OLD.organization_id, OLD.work_date)) THEN
    RAISE EXCEPTION 'Mesiac dochádzky je uzavretý. Zmeny nie sú možné.' USING ERRCODE = 'P0409';
  END IF;

  IF TG_OP = 'DELETE' THEN
    IF OLD.status = 'approved' THEN
      RAISE EXCEPTION 'Schválené hodiny nie je možné zmazať.' USING ERRCODE = 'P0409';
    END IF;
    RETURN OLD;
  END IF;

  IF TG_OP = 'INSERT' THEN
    IF NOT v_flow THEN
      NEW.status := 'draft';
      NEW.submitted_at := NULL; NEW.approved_at := NULL; NEW.approved_by := NULL;
      NEW.rejection_reason := NULL; NEW.cost_rate := NULL; NEW.cost_amount := NULL;
    END IF;
  ELSE
    IF NEW.employee_id <> OLD.employee_id OR NEW.project_id <> OLD.project_id THEN
      RAISE EXCEPTION 'Zamestnanca ani stavbu záznamu nie je možné zmeniť. Zmažte ho a vytvorte nový.' USING ERRCODE = 'P0422';
    END IF;
    IF NOT v_flow THEN
      IF OLD.status = 'approved' THEN
        RAISE EXCEPTION 'Schválené hodiny sú uzamknuté.' USING ERRCODE = 'P0409';
      END IF;
      IF (NEW.status, NEW.submitted_at, NEW.approved_at, NEW.approved_by, NEW.rejection_reason, NEW.cost_rate, NEW.cost_amount)
         IS DISTINCT FROM
         (OLD.status, OLD.submitted_at, OLD.approved_at, OLD.approved_by, OLD.rejection_reason, OLD.cost_rate, OLD.cost_amount) THEN
        RAISE EXCEPTION 'Stav záznamu sa mení iba odoslaním alebo schválením.' USING ERRCODE = 'P0403';
      END IF;
      -- Úprava zamietnutého alebo odoslaného záznamu ho vráti do návrhu.
      IF OLD.status IN ('rejected', 'submitted') THEN
        NEW.status := 'draft'; NEW.submitted_at := NULL; NEW.rejection_reason := NULL;
      END IF;
    END IF;
  END IF;

  IF NOT v_flow AND NEW.work_date > current_date THEN
    RAISE EXCEPTION 'Hodiny nie je možné zapísať do budúcnosti.' USING ERRCODE = 'P0422';
  END IF;
  IF NOT v_flow AND NOT EXISTS (SELECT 1 FROM workforce.employees e WHERE e.id = NEW.employee_id AND e.is_active) THEN
    RAISE EXCEPTION 'Zamestnanec nie je aktívny.' USING ERRCODE = 'P0422';
  END IF;
  -- Najviac 24 hodín za deň naprieč stavbami (zamietnuté sa nepočítajú).
  -- Zámok na zamestnanca a deň zabráni obídeniu limitu súbežnými zápismi.
  PERFORM pg_advisory_xact_lock(hashtextextended(NEW.employee_id::text || NEW.work_date::text, 0));
  SELECT coalesce(sum(t.hours), 0) INTO v_total FROM workforce.time_entries t
  WHERE t.employee_id = NEW.employee_id AND t.work_date = NEW.work_date AND t.status <> 'rejected' AND t.id <> NEW.id;
  IF NEW.status <> 'rejected' AND v_total + NEW.hours > 24 THEN
    RAISE EXCEPTION 'Zamestnanec by mal za % spolu % h. Za deň je možné najviac 24 h.',
      to_char(NEW.work_date, 'DD.MM.YYYY'), v_total + NEW.hours USING ERRCODE = 'P0422';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_time_entry BEFORE INSERT OR UPDATE OR DELETE ON workforce.time_entries
  FOR EACH ROW EXECUTE FUNCTION workforce.guard_time_entry();

-- Náklady z dochádzky vznikajú a menia sa iba schvaľovaním.
CREATE OR REPLACE FUNCTION controlling.guard_timesheet_cost() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF coalesce(current_setting('app.attendance_flow', true), '') = 'on' THEN
    RETURN NEW;
  END IF;
  IF NEW.source = 'timesheet' OR NEW.time_entry_id IS NOT NULL
     OR (TG_OP = 'UPDATE' AND (OLD.source = 'timesheet' OR OLD.time_entry_id IS NOT NULL)) THEN
    RAISE EXCEPTION 'Náklady z dochádzky sa menia iba schválením alebo vrátením hodín.' USING ERRCODE = 'P0409';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_timesheet_cost BEFORE INSERT OR UPDATE ON controlling.cost_entries
  FOR EACH ROW EXECUTE FUNCTION controlling.guard_timesheet_cost();

-- ---------------------------------------------------------------------
-- Pomocné funkcie a tok schvaľovania
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION workforce.my_employee_id(p_org uuid) RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT e.id FROM workforce.employees e WHERE e.organization_id = p_org AND e.user_id = auth.uid() AND e.is_active
$$;

CREATE OR REPLACE FUNCTION workforce.is_own_employee(p_employee uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (SELECT 1 FROM workforce.employees e WHERE e.id = p_employee AND e.user_id = auth.uid())
$$;

-- Odoslanie návrhov na schválenie (zapisovateľ záznamu).
CREATE OR REPLACE FUNCTION workforce.submit_entries(p_ids uuid[]) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE t workforce.time_entries; n integer := 0;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  FOR t IN SELECT * FROM workforce.time_entries WHERE id = ANY (p_ids) ORDER BY id FOR UPDATE LOOP
    IF NOT (core.has_project_permission(t.project_id, 'attendance.write')
            OR (workforce.is_own_employee(t.employee_id) AND core.has_permission(t.organization_id, 'attendance.write.own'))) THEN
      RAISE EXCEPTION 'Na odoslanie týchto hodín nemáte oprávnenie.' USING ERRCODE = 'P0403';
    END IF;
    IF t.status <> 'draft' THEN
      CONTINUE;
    END IF;
    PERFORM set_config('app.attendance_flow', 'on', true);
    UPDATE workforce.time_entries SET status = 'submitted', submitted_at = now() WHERE id = t.id;
    PERFORM set_config('app.attendance_flow', '', true);
    n := n + 1;
  END LOOP;
  RETURN n;
END $$;

-- Schválenie alebo zamietnutie odoslaných hodín.
CREATE OR REPLACE FUNCTION workforce.decide_entries(p_ids uuid[], p_approve boolean, p_reason text DEFAULT NULL)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  t workforce.time_entries;
  e workforce.employees;
  v_amount numeric(12,2);
  v_pcur char(3);
  v_ocur char(3);
  n integer := 0;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  IF NOT p_approve AND length(btrim(coalesce(p_reason, ''))) < 3 THEN
    RAISE EXCEPTION 'Pri zamietnutí uveďte dôvod.' USING ERRCODE = 'P0422';
  END IF;
  FOR t IN SELECT * FROM workforce.time_entries WHERE id = ANY (p_ids) ORDER BY id FOR UPDATE LOOP
    IF NOT core.has_project_permission(t.project_id, 'attendance.approve') THEN
      RAISE EXCEPTION 'Na schvaľovanie hodín na tejto stavbe nemáte oprávnenie.' USING ERRCODE = 'P0403';
    END IF;
    SELECT * INTO e FROM workforce.employees WHERE id = t.employee_id;
    IF e.user_id = auth.uid() THEN
      RAISE EXCEPTION 'Vlastné hodiny nemôžete schváliť ani zamietnuť.' USING ERRCODE = 'P0403';
    END IF;
    IF t.status <> 'submitted' THEN
      RAISE EXCEPTION 'Rozhodnúť je možné iba o odoslaných hodinách (záznam % má stav %).',
        to_char(t.work_date, 'DD.MM.YYYY'), t.status USING ERRCODE = 'P0409';
    END IF;
    PERFORM set_config('app.attendance_flow', 'on', true);
    IF p_approve THEN
      IF e.hourly_cost IS NULL THEN
        RAISE EXCEPTION 'Zamestnanec % % nemá nastavenú hodinovú sadzbu. Nastaví ju HR.',
          e.first_name, e.last_name USING ERRCODE = 'P0422';
      END IF;
      -- Sadzby sú v predvolenej mene firmy; bez kurzu ich nemožno použiť na stavbu v inej mene.
      SELECT p.currency, os.default_currency INTO v_pcur, v_ocur
      FROM projects.projects p LEFT JOIN core.organization_settings os ON os.organization_id = p.organization_id
      WHERE p.id = t.project_id;
      IF v_pcur IS DISTINCT FROM coalesce(v_ocur, 'EUR') THEN
        RAISE EXCEPTION 'Stavba je v mene %, hodinové sadzby sú v mene firmy %. Prepočet kurzom zatiaľ nie je podporený.',
          v_pcur, coalesce(v_ocur, 'EUR') USING ERRCODE = 'P0422';
      END IF;
      v_amount := round(t.hours * e.hourly_cost, 2);
      UPDATE workforce.time_entries
        SET status = 'approved', approved_at = now(), approved_by = auth.uid(),
            cost_rate = e.hourly_cost, cost_amount = v_amount
        WHERE id = t.id;
      INSERT INTO controlling.cost_entries (organization_id, project_id, entry_date, budget_code, cost_type, amount,
                                            currency, description, source, time_entry_id)
      SELECT t.organization_id, t.project_id, t.work_date, t.budget_code, 'labor', v_amount, p.currency,
             format('Práca: %s %s, %s h', e.first_name, e.last_name, t.hours), 'timesheet', t.id
      FROM projects.projects p WHERE p.id = t.project_id;
    ELSE
      UPDATE workforce.time_entries SET status = 'rejected', rejection_reason = btrim(p_reason) WHERE id = t.id;
    END IF;
    PERFORM set_config('app.attendance_flow', '', true);
    n := n + 1;
  END LOOP;
  RETURN n;
END $$;

-- Vrátenie schválených hodín na opravu (pred uzávierkou); náklad sa stornuje.
CREATE OR REPLACE FUNCTION workforce.reopen_entry(p_id uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE t workforce.time_entries;
BEGIN
  SELECT * INTO t FROM workforce.time_entries WHERE id = p_id FOR UPDATE;
  IF t.id IS NULL OR NOT core.has_project_permission(t.project_id, 'attendance.approve') THEN
    RAISE EXCEPTION 'Záznam neexistuje alebo naň nemáte oprávnenie.' USING ERRCODE = 'P0404';
  END IF;
  IF t.status <> 'approved' THEN
    RAISE EXCEPTION 'Vrátiť je možné iba schválené hodiny.' USING ERRCODE = 'P0409';
  END IF;
  PERFORM set_config('app.attendance_flow', 'on', true);
  UPDATE controlling.cost_entries SET record_status = 'archived', time_entry_id = NULL,
         description = description || ' (vrátené na opravu)'
    WHERE time_entry_id = t.id;
  UPDATE workforce.time_entries
    SET status = 'submitted', approved_at = NULL, approved_by = NULL, cost_rate = NULL, cost_amount = NULL
    WHERE id = t.id;
  PERFORM set_config('app.attendance_flow', '', true);
END $$;

-- Uzávierka mesiaca: všetky záznamy musia byť schválené alebo zamietnuté.
CREATE OR REPLACE FUNCTION workforce.close_period(p_org uuid, p_month date) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_month date := date_trunc('month', p_month)::date; v_open integer;
BEGIN
  IF NOT core.has_permission(p_org, 'attendance.close') THEN
    RAISE EXCEPTION 'Na uzávierku dochádzky nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF v_month >= date_trunc('month', current_date)::date THEN
    RAISE EXCEPTION 'Uzavrieť je možné iba ukončený mesiac.' USING ERRCODE = 'P0422';
  END IF;
  SELECT count(*) INTO v_open FROM workforce.time_entries
  WHERE organization_id = p_org AND work_date >= v_month AND work_date < v_month + interval '1 month'
    AND status IN ('draft', 'submitted');
  IF v_open > 0 THEN
    RAISE EXCEPTION 'V mesiaci je % neschválených záznamov. Najprv ich schváľte alebo zamietnite.', v_open
      USING ERRCODE = 'P0409';
  END IF;
  INSERT INTO workforce.closed_periods (organization_id, month, closed_by) VALUES (p_org, v_month, auth.uid());
END $$;

-- Mesačný prehľad pre mzdy: hodiny podľa druhu, iba schválené; náklady iba s oprávnením na sadzby.
CREATE OR REPLACE FUNCTION workforce.monthly_summary(p_org uuid, p_month date)
RETURNS TABLE (employee_id uuid, first_name text, last_name text, personal_number text,
               regular numeric, overtime numeric, night numeric, weekend numeric, holiday numeric, travel numeric,
               total_hours numeric, pending_hours numeric, cost_amount numeric)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_month date := date_trunc('month', p_month)::date; v_rates boolean;
BEGIN
  IF NOT core.has_permission(p_org, 'attendance.read.all') THEN
    RAISE EXCEPTION 'Na mesačný prehľad dochádzky nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  v_rates := core.has_permission(p_org, 'employees.rates.read');
  RETURN QUERY
  SELECT e.id, e.first_name, e.last_name, e.personal_number,
         coalesce(sum(t.hours) FILTER (WHERE t.status = 'approved' AND t.work_type = 'regular'), 0),
         coalesce(sum(t.hours) FILTER (WHERE t.status = 'approved' AND t.work_type = 'overtime'), 0),
         coalesce(sum(t.hours) FILTER (WHERE t.status = 'approved' AND t.work_type = 'night'), 0),
         coalesce(sum(t.hours) FILTER (WHERE t.status = 'approved' AND t.work_type = 'weekend'), 0),
         coalesce(sum(t.hours) FILTER (WHERE t.status = 'approved' AND t.work_type = 'holiday'), 0),
         coalesce(sum(t.hours) FILTER (WHERE t.status = 'approved' AND t.work_type = 'travel'), 0),
         coalesce(sum(t.hours) FILTER (WHERE t.status = 'approved'), 0),
         coalesce(sum(t.hours) FILTER (WHERE t.status IN ('draft', 'submitted')), 0),
         CASE WHEN v_rates THEN coalesce(sum(t.cost_amount) FILTER (WHERE t.status = 'approved'), 0) END
  FROM workforce.employees e
  JOIN workforce.time_entries t ON t.employee_id = e.id
       AND t.work_date >= v_month AND t.work_date < v_month + interval '1 month'
  WHERE e.organization_id = p_org
  GROUP BY e.id
  ORDER BY e.last_name, e.first_name;
END $$;

-- Hodinové sadzby (stĺpec hourly_cost nie je bežne čitateľný).
CREATE OR REPLACE FUNCTION workforce.employee_rates(p_org uuid) RETURNS TABLE (employee_id uuid, hourly_cost numeric)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NOT core.has_permission(p_org, 'employees.rates.read') THEN
    RAISE EXCEPTION 'Hodinové sadzby nemáte oprávnenie vidieť.' USING ERRCODE = 'P0403';
  END IF;
  RETURN QUERY SELECT e.id, e.hourly_cost FROM workforce.employees e WHERE e.organization_id = p_org;
END $$;

CREATE OR REPLACE FUNCTION workforce.set_hourly_cost(p_employee uuid, p_rate numeric) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_org uuid;
BEGIN
  SELECT organization_id INTO v_org FROM workforce.employees WHERE id = p_employee;
  IF v_org IS NULL OR NOT (core.has_permission(v_org, 'employees.rates.read') AND core.has_permission(v_org, 'employees.manage')) THEN
    RAISE EXCEPTION 'Hodinovú sadzbu nemáte oprávnenie meniť.' USING ERRCODE = 'P0403';
  END IF;
  UPDATE workforce.employees SET hourly_cost = p_rate WHERE id = p_employee;
END $$;

-- ---------------------------------------------------------------------
-- RLS a práva
-- ---------------------------------------------------------------------
ALTER TABLE workforce.employees ENABLE ROW LEVEL SECURITY;
ALTER TABLE workforce.time_entries ENABLE ROW LEVEL SECURITY;
ALTER TABLE workforce.closed_periods ENABLE ROW LEVEL SECURITY;

CREATE POLICY employees_select ON workforce.employees FOR SELECT USING (
  core.has_permission(organization_id, 'employees.read') OR user_id = auth.uid());
CREATE POLICY employees_insert ON workforce.employees FOR INSERT
  WITH CHECK (core.has_permission(organization_id, 'employees.manage'));
CREATE POLICY employees_update ON workforce.employees FOR UPDATE
  USING (core.has_permission(organization_id, 'employees.manage'))
  WITH CHECK (core.has_permission(organization_id, 'employees.manage'));

CREATE POLICY time_entries_select ON workforce.time_entries FOR SELECT USING (
  core.has_project_permission(project_id, 'attendance.read')
  OR (workforce.is_own_employee(employee_id) AND core.has_permission(organization_id, 'attendance.read.own')));
CREATE POLICY time_entries_insert ON workforce.time_entries FOR INSERT WITH CHECK (
  core.has_project_permission(project_id, 'attendance.write')
  OR (workforce.is_own_employee(employee_id) AND core.has_permission(organization_id, 'attendance.write.own')
      AND core.is_assigned(project_id)));
CREATE POLICY time_entries_update ON workforce.time_entries FOR UPDATE
  USING (core.has_project_permission(project_id, 'attendance.write')
         OR (workforce.is_own_employee(employee_id) AND core.has_permission(organization_id, 'attendance.write.own')))
  WITH CHECK (core.has_project_permission(project_id, 'attendance.write')
         OR (workforce.is_own_employee(employee_id) AND core.has_permission(organization_id, 'attendance.write.own')));
CREATE POLICY time_entries_delete ON workforce.time_entries FOR DELETE USING (
  core.has_project_permission(project_id, 'attendance.write')
  OR (workforce.is_own_employee(employee_id) AND core.has_permission(organization_id, 'attendance.write.own')));

CREATE POLICY closed_periods_select ON workforce.closed_periods FOR SELECT USING (core.is_member(organization_id));

REVOKE ALL ON ALL TABLES IN SCHEMA workforce FROM anon, authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA workforce FROM PUBLIC, anon;
GRANT USAGE ON SCHEMA workforce TO authenticated, service_role;
-- hourly_cost zámerne chýba: čítanie a zmena iba cez employee_rates / set_hourly_cost.
GRANT SELECT (id, organization_id, user_id, first_name, last_name, personal_number, position, employment_type, is_active,
              version, created_at, updated_at, created_by, updated_by) ON workforce.employees TO authenticated;
GRANT INSERT (id, organization_id, user_id, first_name, last_name, personal_number, position, employment_type)
  ON workforce.employees TO authenticated;
GRANT UPDATE (user_id, first_name, last_name, personal_number, position, employment_type, is_active)
  ON workforce.employees TO authenticated;
-- cost_rate / cost_amount zámerne chýbajú: sadzbu nesmie odvodiť každý, kto vidí dochádzku.
GRANT SELECT (id, organization_id, project_id, employee_id, work_date, hours, work_type, budget_code, note, status,
              submitted_at, approved_at, approved_by, rejection_reason, version, created_at, updated_at,
              created_by, updated_by) ON workforce.time_entries TO authenticated;
GRANT DELETE ON workforce.time_entries TO authenticated;
GRANT INSERT (id, organization_id, project_id, employee_id, work_date, hours, work_type, budget_code, note)
  ON workforce.time_entries TO authenticated;
GRANT UPDATE (work_date, hours, work_type, budget_code, note) ON workforce.time_entries TO authenticated;
GRANT SELECT ON workforce.closed_periods TO authenticated;

GRANT EXECUTE ON FUNCTION workforce.is_closed(uuid, date), workforce.my_employee_id(uuid), workforce.is_own_employee(uuid),
  workforce.submit_entries(uuid[]), workforce.decide_entries(uuid[], boolean, text), workforce.reopen_entry(uuid),
  workforce.close_period(uuid, date), workforce.monthly_summary(uuid, date), workforce.employee_rates(uuid),
  workforce.set_hourly_cost(uuid, numeric) TO authenticated;
