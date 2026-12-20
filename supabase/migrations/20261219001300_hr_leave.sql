-- =====================================================================
-- MVP 2 / HR: personálna karta, personálne doklady s platnosťou,
-- žiadosti o neprítomnosť (dovolenka, lekár, voľno…), nároky na dovolenku
-- a firemný kalendár sviatkov.
--
--  * citlivé údaje karty a doklady vidí iba HR (a vlastník) a samotný zamestnanec,
--  * žiadosť podáva zamestnanec za seba, HR môže zadať aj za iného,
--  * schvaľuje vedenie stavby, na ktorej zamestnanec pracuje, alebo HR;
--    nikto nesmie schváliť vlastnú žiadosť,
--  * prekrývajúce sa žiadosti toho istého zamestnanca sú odmietnuté,
--  * počet dní = pracovné dni (bez víkendov a firemných sviatkov), snímka pri podaní,
--  * dôvod žiadosti vidí iba žiadateľ a HR (nie stavbyvedúci),
--  * hranica upozornenia na končiacu platnosť je nastaviteľná pre firmu.
-- =====================================================================

CREATE TYPE workforce.employment_status AS ENUM ('active', 'notice', 'suspended', 'ended');
CREATE TYPE workforce.employee_doc_type AS ENUM (
  'employment_contract', 'amendment', 'agreement', 'confirmation', 'bozp_training', 'professional_license',
  'medical_exam', 'ppe', 'equipment_handover', 'qualification', 'other');
CREATE TYPE workforce.leave_type AS ENUM ('vacation', 'doctor', 'unpaid', 'paid_leave', 'sick', 'obstacle', 'other');
CREATE TYPE workforce.leave_status AS ENUM ('pending', 'approved', 'rejected', 'cancelled');

-- ---------------------------------------------------------------------
-- Oprávnenia
-- ---------------------------------------------------------------------
INSERT INTO core.permissions (code, module, description, is_sensitive) VALUES
  ('hr.cards.read',          'hr', 'Vidieť personálne karty (kontakty, pracovný pomer)', true),
  ('hr.cards.manage',        'hr', 'Spravovať personálne karty', true),
  ('hr.documents.read',      'hr', 'Vidieť personálne doklady a ich platnosť', true),
  ('hr.documents.manage',    'hr', 'Spravovať personálne doklady', true),
  ('hr.settings.manage',     'hr', 'Nastaviť sviatky a hranicu upozornení', true),
  ('leave.request.own',      'hr', 'Žiadať o vlastnú dovolenku a neprítomnosť', false),
  ('leave.read.assigned',    'hr', 'Vidieť neprítomnosti tímu na pridelených stavbách', false),
  ('leave.read.all',         'hr', 'Vidieť neprítomnosti celej firmy', true),
  ('leave.approve.assigned', 'hr', 'Schvaľovať neprítomnosti tímu na pridelených stavbách', false),
  ('leave.approve.all',      'hr', 'Schvaľovať neprítomnosti v celej firme', true),
  ('leave.balances.manage',  'hr', 'Nastavovať nárok na dovolenku', true);

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, p.code FROM core.roles r CROSS JOIN core.permissions p
WHERE r.code = 'owner' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, x.code
FROM core.roles r
JOIN (VALUES
  ('hr', 'hr.cards.read'), ('hr', 'hr.cards.manage'), ('hr', 'hr.documents.read'), ('hr', 'hr.documents.manage'),
  ('hr', 'hr.settings.manage'), ('hr', 'leave.request.own'), ('hr', 'leave.read.all'), ('hr', 'leave.approve.all'),
  ('hr', 'leave.balances.manage'),
  ('project_manager', 'leave.request.own'), ('project_manager', 'leave.read.assigned'), ('project_manager', 'leave.approve.assigned'),
  ('site_manager', 'leave.request.own'), ('site_manager', 'leave.read.assigned'), ('site_manager', 'leave.approve.assigned'),
  ('foreman', 'leave.request.own'), ('foreman', 'leave.read.assigned'),
  ('warehouse', 'leave.request.own'), ('employee', 'leave.request.own'), ('accountant', 'leave.request.own')
) AS x (role_code, code) ON x.role_code = r.code AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- Tabuľky
-- ---------------------------------------------------------------------
CREATE TABLE workforce.employee_cards (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  employee_id uuid NOT NULL UNIQUE,
  department text CHECK (department IS NULL OR length(department) <= 100),
  supervisor_id uuid,
  hire_date date CHECK (hire_date IS NULL OR hire_date >= DATE '1950-01-01'),
  termination_date date,
  employment_status workforce.employment_status NOT NULL DEFAULT 'active',
  contract_type text CHECK (contract_type IS NULL OR length(contract_type) <= 100),
  work_fraction numeric(4,3) NOT NULL DEFAULT 1 CHECK (work_fraction > 0 AND work_fraction <= 1),
  weekly_hours numeric(4,1) CHECK (weekly_hours IS NULL OR (weekly_hours > 0 AND weekly_hours <= 60)),
  work_schedule text CHECK (work_schedule IS NULL OR length(work_schedule) <= 200),
  qualification text CHECK (qualification IS NULL OR length(qualification) <= 2000),
  phone text CHECK (phone IS NULL OR phone ~ '^[+0-9 ()/-]{5,30}$'),
  email text CHECK (email IS NULL OR (length(email) <= 254 AND email ~ '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$')),
  emergency_contact text CHECK (emergency_contact IS NULL OR length(emergency_contact) <= 200),
  note text CHECK (note IS NULL OR length(note) <= 2000),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, employee_id) REFERENCES workforce.employees (organization_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (organization_id, supervisor_id) REFERENCES workforce.employees (organization_id, id) ON DELETE RESTRICT,
  CHECK (supervisor_id IS NULL OR supervisor_id <> employee_id),
  CHECK (termination_date IS NULL OR hire_date IS NULL OR termination_date >= hire_date),
  CHECK (employment_status <> 'ended' OR termination_date IS NOT NULL)
);

CREATE TABLE workforce.employee_documents (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  employee_id uuid NOT NULL,
  doc_type workforce.employee_doc_type NOT NULL,
  title text NOT NULL CHECK (length(btrim(title)) BETWEEN 2 AND 200),
  doc_number text CHECK (doc_number IS NULL OR length(doc_number) <= 60),
  issuer text CHECK (issuer IS NULL OR length(issuer) <= 200),
  issued_on date CHECK (issued_on IS NULL OR issued_on >= DATE '1950-01-01'),
  valid_until date CHECK (valid_until IS NULL OR valid_until <= DATE '2100-12-31'),
  note text CHECK (note IS NULL OR length(note) <= 2000),
  record_status text NOT NULL DEFAULT 'active' CHECK (record_status IN ('active', 'archived')),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, employee_id) REFERENCES workforce.employees (organization_id, id) ON DELETE RESTRICT,
  CHECK (valid_until IS NULL OR issued_on IS NULL OR valid_until >= issued_on)
);
CREATE INDEX employee_documents_employee_idx ON workforce.employee_documents (employee_id);
CREATE INDEX employee_documents_expiry_idx ON workforce.employee_documents (organization_id, valid_until)
  WHERE record_status = 'active' AND valid_until IS NOT NULL;

CREATE TABLE workforce.hr_settings (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL UNIQUE REFERENCES core.organizations (id) ON DELETE RESTRICT,
  expiry_warning_days integer NOT NULL DEFAULT 30 CHECK (expiry_warning_days BETWEEN 1 AND 365),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id)
);

CREATE TABLE workforce.holidays (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE RESTRICT,
  day date NOT NULL CHECK (day BETWEEN DATE '2000-01-01' AND DATE '2100-12-31'),
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 100),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  UNIQUE (organization_id, day)
);

CREATE TABLE workforce.leave_balances (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  employee_id uuid NOT NULL,
  year integer NOT NULL CHECK (year BETWEEN 2000 AND 2100),
  entitlement_days numeric(4,1) NOT NULL CHECK (entitlement_days BETWEEN 0 AND 100 AND entitlement_days * 2 = trunc(entitlement_days * 2)),
  carried_over_days numeric(4,1) NOT NULL DEFAULT 0
    CHECK (carried_over_days BETWEEN 0 AND 100 AND carried_over_days * 2 = trunc(carried_over_days * 2)),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, employee_id) REFERENCES workforce.employees (organization_id, id) ON DELETE RESTRICT,
  UNIQUE (employee_id, year)
);

CREATE TABLE workforce.leave_requests (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  employee_id uuid NOT NULL,
  leave_type workforce.leave_type NOT NULL,
  date_from date NOT NULL CHECK (date_from BETWEEN DATE '2000-01-01' AND DATE '2100-12-31'),
  date_to date NOT NULL,
  half_day boolean NOT NULL DEFAULT false,
  days numeric(5,1) NOT NULL DEFAULT 0,
  note text CHECK (note IS NULL OR length(note) <= 1000),
  status workforce.leave_status NOT NULL DEFAULT 'pending',
  decided_by uuid REFERENCES core.users (id),
  decided_at timestamptz,
  rejection_reason text CHECK (rejection_reason IS NULL OR length(rejection_reason) <= 500),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, employee_id) REFERENCES workforce.employees (organization_id, id) ON DELETE RESTRICT,
  CHECK (date_to >= date_from),
  -- Žiadosť patrí do jedného kalendárneho roka (nárok na dovolenku sa sleduje po rokoch).
  CHECK (extract(year FROM date_to) = extract(year FROM date_from)),
  CHECK (NOT half_day OR date_to = date_from),
  CHECK (status <> 'rejected' OR rejection_reason IS NOT NULL),
  CHECK ((status IN ('approved', 'rejected')) = (decided_at IS NOT NULL AND decided_by IS NOT NULL) OR status = 'cancelled')
);
CREATE INDEX leave_requests_employee_idx ON workforce.leave_requests (employee_id, date_from);
CREATE INDEX leave_requests_org_dates_idx ON workforce.leave_requests (organization_id, date_from, date_to)
  WHERE status IN ('pending', 'approved');

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['workforce.employee_cards', 'workforce.employee_documents', 'workforce.hr_settings',
                           'workforce.holidays', 'workforce.leave_balances', 'workforce.leave_requests'] LOOP
    EXECUTE format('CREATE TRIGGER stamp_creator BEFORE INSERT ON %s FOR EACH ROW EXECUTE FUNCTION core.stamp_creator()', t);
    EXECUTE format('CREATE TRIGGER touch_row BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
    EXECUTE format('CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.audit_row()', t);
  END LOOP;
END $$;

-- ---------------------------------------------------------------------
-- Pomocné funkcie
-- ---------------------------------------------------------------------
-- Pracovné dni v intervale: pondelok až piatok okrem firemných sviatkov.
CREATE OR REPLACE FUNCTION workforce.working_days(p_org uuid, p_from date, p_to date) RETURNS integer
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT count(*)::integer
  FROM generate_series(p_from, p_to, interval '1 day') AS g(d)
  WHERE extract(isodow FROM g.d) < 6
    AND NOT EXISTS (SELECT 1 FROM workforce.holidays h WHERE h.organization_id = p_org AND h.day = g.d::date)
$$;

CREATE OR REPLACE FUNCTION workforce.warning_days(p_org uuid) RETURNS integer
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT coalesce((SELECT s.expiry_warning_days FROM workforce.hr_settings s WHERE s.organization_id = p_org), 30)
$$;

-- Zamestnanec patrí do "tímu" volajúceho, ak je pridelený na stavbu (alebo na nej za posledných 90 dní
-- pracoval), na ktorej má volajúci oprávnenie p_base (.all alebo .assigned + pridelenie).
CREATE OR REPLACE FUNCTION workforce.in_team(p_employee uuid, p_base text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (
    SELECT 1 FROM workforce.employees e
    JOIN core.user_project_assignments a ON a.user_id = e.user_id AND a.record_status = 'active'
      AND (a.valid_until IS NULL OR a.valid_until >= current_date)
    JOIN projects.projects p ON p.id = a.project_id AND p.organization_id = e.organization_id
    WHERE e.id = p_employee AND core.has_project_permission(p.id, p_base))
  OR EXISTS (
    SELECT 1 FROM workforce.time_entries t
    WHERE t.employee_id = p_employee AND t.work_date >= current_date - 90
      AND core.has_project_permission(t.project_id, p_base))
$$;

CREATE OR REPLACE FUNCTION workforce.can_approve_leave(p_employee uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT NOT workforce.is_own_employee(p_employee) AND EXISTS (
    SELECT 1 FROM workforce.employees e WHERE e.id = p_employee
      AND (core.has_permission(e.organization_id, 'leave.approve.all') OR workforce.in_team(p_employee, 'leave.approve')))
$$;

CREATE OR REPLACE FUNCTION workforce.can_see_leave(p_employee uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT workforce.is_own_employee(p_employee) OR EXISTS (
    SELECT 1 FROM workforce.employees e WHERE e.id = p_employee
      AND (core.has_permission(e.organization_id, 'leave.read.all') OR core.has_permission(e.organization_id, 'leave.approve.all')
           OR workforce.in_team(p_employee, 'leave.read') OR workforce.in_team(p_employee, 'leave.approve')))
$$;

-- Dôvod žiadosti (môže obsahovať zdravotné údaje): iba žiadateľ a HR.
CREATE OR REPLACE FUNCTION workforce.leave_note(p_id uuid) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT r.note FROM workforce.leave_requests r
  WHERE r.id = p_id AND (workforce.is_own_employee(r.employee_id) OR core.has_permission(r.organization_id, 'leave.read.all'))
$$;

-- Vyčerpaná (schválená) a čakajúca dovolenka v roku.
CREATE OR REPLACE FUNCTION workforce.vacation_days(p_employee uuid, p_year integer, p_status workforce.leave_status)
RETURNS numeric
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT coalesce(sum(r.days), 0) FROM workforce.leave_requests r
  WHERE r.employee_id = p_employee AND r.leave_type = 'vacation' AND r.status = p_status
    AND extract(year FROM r.date_from) = p_year AND workforce.can_see_leave(p_employee)
$$;


-- Kolegovia z tých istých stavieb, ktorí chýbajú v rovnakom čase (konflikt kapacít).
-- Vráti iba tých, ktorých neprítomnosť smie volajúci vidieť.
CREATE OR REPLACE FUNCTION workforce.leave_overlaps(p_id uuid) RETURNS TABLE (employee_name text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT DISTINCT e2.last_name || ' ' || e2.first_name
  FROM workforce.leave_requests r
  JOIN workforce.employees e ON e.id = r.employee_id
  JOIN core.user_project_assignments a ON a.user_id = e.user_id AND a.record_status = 'active'
  JOIN core.user_project_assignments a2 ON a2.project_id = a.project_id AND a2.record_status = 'active' AND a2.user_id <> a.user_id
  JOIN workforce.employees e2 ON e2.user_id = a2.user_id AND e2.organization_id = r.organization_id
  JOIN workforce.leave_requests r2 ON r2.employee_id = e2.id AND r2.status IN ('pending', 'approved')
       AND r2.date_from <= r.date_to AND r2.date_to >= r.date_from
  WHERE r.id = p_id AND workforce.can_see_leave(r.employee_id) AND workforce.can_see_leave(e2.id)
$$;

-- ---------------------------------------------------------------------
-- Strážcovia
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION workforce.guard_leave() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  v_flow boolean := coalesce(current_setting('app.leave_flow', true), '') = 'on';
  v_dates_changed boolean;
BEGIN
  IF TG_OP = 'INSERT' THEN
    NEW.status := 'pending';
    NEW.decided_by := NULL;
    NEW.decided_at := NULL;
    NEW.rejection_reason := NULL;
    v_dates_changed := true;
  ELSE
    IF NEW.employee_id <> OLD.employee_id OR NEW.organization_id <> OLD.organization_id THEN
      RAISE EXCEPTION 'Žiadosť nemožno presunúť na iného zamestnanca.' USING ERRCODE = 'P0422';
    END IF;
    v_dates_changed := NEW.date_from <> OLD.date_from OR NEW.date_to <> OLD.date_to OR NEW.half_day <> OLD.half_day;
    IF (v_dates_changed OR NEW.leave_type <> OLD.leave_type OR NEW.note IS DISTINCT FROM OLD.note) AND OLD.status <> 'pending' THEN
      RAISE EXCEPTION 'Spracovanú žiadosť nemožno meniť. Podajte novú.' USING ERRCODE = 'P0422';
    END IF;
    IF (v_dates_changed OR NEW.leave_type <> OLD.leave_type OR NEW.note IS DISTINCT FROM OLD.note)
       AND NOT workforce.is_own_employee(OLD.employee_id) AND NOT core.has_permission(OLD.organization_id, 'leave.approve.all') THEN
      RAISE EXCEPTION 'Žiadosť môže upraviť iba žiadateľ alebo HR.' USING ERRCODE = 'P0403';
    END IF;
    IF NEW.status <> OLD.status AND NOT v_flow THEN
      -- Bez schvaľovacej funkcie je dovolené iba zrušenie.
      IF NEW.status <> 'cancelled' THEN
        RAISE EXCEPTION 'Stav žiadosti mení iba schvaľovateľ.' USING ERRCODE = 'P0403';
      ELSIF OLD.status = 'pending' AND NOT (workforce.is_own_employee(OLD.employee_id) OR workforce.can_approve_leave(OLD.employee_id)) THEN
        RAISE EXCEPTION 'Žiadosť môže zrušiť iba žiadateľ alebo schvaľovateľ.' USING ERRCODE = 'P0403';
      ELSIF OLD.status = 'approved' AND NOT workforce.can_approve_leave(OLD.employee_id) THEN
        RAISE EXCEPTION 'Schválenú neprítomnosť môže zrušiť iba schvaľovateľ.' USING ERRCODE = 'P0403';
      ELSIF OLD.status IN ('rejected', 'cancelled') THEN
        RAISE EXCEPTION 'Žiadosť už je uzavretá.' USING ERRCODE = 'P0409';
      END IF;
    END IF;
    IF NOT v_flow AND (NEW.decided_by IS DISTINCT FROM OLD.decided_by OR NEW.decided_at IS DISTINCT FROM OLD.decided_at
                       OR NEW.rejection_reason IS DISTINCT FROM OLD.rejection_reason) THEN
      RAISE EXCEPTION 'Rozhodnutie o žiadosti mení iba schvaľovateľ.' USING ERRCODE = 'P0403';
    END IF;
  END IF;

  IF v_dates_changed THEN
    NEW.days := workforce.working_days(NEW.organization_id, NEW.date_from, NEW.date_to) * CASE WHEN NEW.half_day THEN 0.5 ELSE 1 END;
    IF NEW.days <= 0 THEN
      RAISE EXCEPTION 'Zvolené obdobie neobsahuje žiadny pracovný deň.' USING ERRCODE = 'P0422';
    END IF;
  END IF;

  IF NEW.status IN ('pending', 'approved') AND (v_dates_changed OR (TG_OP = 'UPDATE' AND OLD.status NOT IN ('pending', 'approved'))) THEN
    -- Zámok na zamestnanca: dve súbežné žiadosti sa nemôžu prekryť.
    PERFORM 1 FROM workforce.employees e WHERE e.id = NEW.employee_id FOR UPDATE;
    IF EXISTS (SELECT 1 FROM workforce.leave_requests r
               WHERE r.employee_id = NEW.employee_id AND r.id <> NEW.id AND r.status IN ('pending', 'approved')
                 AND r.date_from <= NEW.date_to AND r.date_to >= NEW.date_from) THEN
      RAISE EXCEPTION 'V tomto období už má zamestnanec inú žiadosť o neprítomnosť.' USING ERRCODE = 'P0409';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_leave BEFORE INSERT OR UPDATE ON workforce.leave_requests
  FOR EACH ROW EXECUTE FUNCTION workforce.guard_leave();

-- Schválenie / zamietnutie žiadosti.
CREATE OR REPLACE FUNCTION workforce.decide_leave(p_id uuid, p_approve boolean, p_reason text DEFAULT NULL)
RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE r workforce.leave_requests;
BEGIN
  SELECT * INTO r FROM workforce.leave_requests WHERE id = p_id FOR UPDATE;
  IF NOT FOUND OR NOT workforce.can_see_leave(r.employee_id) THEN
    RAISE EXCEPTION 'Žiadosť neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF workforce.is_own_employee(r.employee_id) THEN
    RAISE EXCEPTION 'Vlastnú žiadosť nemôžete schváliť ani zamietnuť.' USING ERRCODE = 'P0403';
  END IF;
  IF NOT workforce.can_approve_leave(r.employee_id) THEN
    RAISE EXCEPTION 'Na schvaľovanie tejto žiadosti nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF r.status <> 'pending' THEN
    RAISE EXCEPTION 'Žiadosť už bola spracovaná.' USING ERRCODE = 'P0409';
  END IF;
  IF NOT p_approve AND (p_reason IS NULL OR length(btrim(p_reason)) < 3) THEN
    RAISE EXCEPTION 'Pri zamietnutí uveďte dôvod.' USING ERRCODE = 'P0422';
  END IF;
  PERFORM set_config('app.leave_flow', 'on', true);
  UPDATE workforce.leave_requests
     SET status = CASE WHEN p_approve THEN 'approved'::workforce.leave_status ELSE 'rejected'::workforce.leave_status END,
         decided_by = auth.uid(), decided_at = now(),
         rejection_reason = CASE WHEN p_approve THEN NULL ELSE btrim(p_reason) END
   WHERE id = p_id;
  PERFORM set_config('app.leave_flow', 'off', true);
END $$;

-- ---------------------------------------------------------------------
-- RLS a práva
-- ---------------------------------------------------------------------
ALTER TABLE workforce.employee_cards ENABLE ROW LEVEL SECURITY;
ALTER TABLE workforce.employee_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE workforce.hr_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE workforce.holidays ENABLE ROW LEVEL SECURITY;
ALTER TABLE workforce.leave_balances ENABLE ROW LEVEL SECURITY;
ALTER TABLE workforce.leave_requests ENABLE ROW LEVEL SECURITY;

CREATE POLICY cards_select ON workforce.employee_cards FOR SELECT USING (
  core.has_permission(organization_id, 'hr.cards.read') OR workforce.is_own_employee(employee_id));
CREATE POLICY cards_insert ON workforce.employee_cards FOR INSERT WITH CHECK (core.has_permission(organization_id, 'hr.cards.manage'));
CREATE POLICY cards_update ON workforce.employee_cards FOR UPDATE
  USING (core.has_permission(organization_id, 'hr.cards.manage')) WITH CHECK (core.has_permission(organization_id, 'hr.cards.manage'));

CREATE POLICY emp_docs_select ON workforce.employee_documents FOR SELECT USING (
  core.has_permission(organization_id, 'hr.documents.read') OR workforce.is_own_employee(employee_id));
CREATE POLICY emp_docs_insert ON workforce.employee_documents FOR INSERT
  WITH CHECK (core.has_permission(organization_id, 'hr.documents.manage'));
CREATE POLICY emp_docs_update ON workforce.employee_documents FOR UPDATE
  USING (core.has_permission(organization_id, 'hr.documents.manage'))
  WITH CHECK (core.has_permission(organization_id, 'hr.documents.manage'));

CREATE POLICY hr_settings_select ON workforce.hr_settings FOR SELECT USING (core.is_member(organization_id));
CREATE POLICY hr_settings_insert ON workforce.hr_settings FOR INSERT WITH CHECK (core.has_permission(organization_id, 'hr.settings.manage'));
CREATE POLICY hr_settings_update ON workforce.hr_settings FOR UPDATE
  USING (core.has_permission(organization_id, 'hr.settings.manage')) WITH CHECK (core.has_permission(organization_id, 'hr.settings.manage'));

CREATE POLICY holidays_select ON workforce.holidays FOR SELECT USING (core.is_member(organization_id));
CREATE POLICY holidays_insert ON workforce.holidays FOR INSERT WITH CHECK (core.has_permission(organization_id, 'hr.settings.manage'));
CREATE POLICY holidays_delete ON workforce.holidays FOR DELETE USING (core.has_permission(organization_id, 'hr.settings.manage'));

CREATE POLICY balances_select ON workforce.leave_balances FOR SELECT USING (
  core.has_permission(organization_id, 'leave.read.all') OR core.has_permission(organization_id, 'leave.balances.manage')
  OR workforce.is_own_employee(employee_id) OR workforce.can_approve_leave(employee_id));  -- schvaľovateľ vidí zostatok
CREATE POLICY balances_insert ON workforce.leave_balances FOR INSERT
  WITH CHECK (core.has_permission(organization_id, 'leave.balances.manage'));
CREATE POLICY balances_update ON workforce.leave_balances FOR UPDATE
  USING (core.has_permission(organization_id, 'leave.balances.manage'))
  WITH CHECK (core.has_permission(organization_id, 'leave.balances.manage'));

CREATE POLICY leave_select ON workforce.leave_requests FOR SELECT USING (workforce.can_see_leave(employee_id));
CREATE POLICY leave_insert ON workforce.leave_requests FOR INSERT WITH CHECK (
  (workforce.is_own_employee(employee_id) AND core.has_permission(organization_id, 'leave.request.own'))
  OR core.has_permission(organization_id, 'leave.approve.all'));
CREATE POLICY leave_update ON workforce.leave_requests FOR UPDATE
  USING (workforce.is_own_employee(employee_id) OR workforce.can_approve_leave(employee_id))
  WITH CHECK (workforce.is_own_employee(employee_id) OR workforce.can_approve_leave(employee_id));

GRANT SELECT, INSERT (id, organization_id, employee_id, department, supervisor_id, hire_date, termination_date, employment_status,
                      contract_type, work_fraction, weekly_hours, work_schedule, qualification, phone, email, emergency_contact, note),
  UPDATE (department, supervisor_id, hire_date, termination_date, employment_status, contract_type, work_fraction, weekly_hours,
          work_schedule, qualification, phone, email, emergency_contact, note)
  ON workforce.employee_cards TO authenticated;
GRANT SELECT, INSERT (id, organization_id, employee_id, doc_type, title, doc_number, issuer, issued_on, valid_until, note),
  UPDATE (doc_type, title, doc_number, issuer, issued_on, valid_until, note, record_status)
  ON workforce.employee_documents TO authenticated;
GRANT SELECT, INSERT (id, organization_id, expiry_warning_days), UPDATE (expiry_warning_days) ON workforce.hr_settings TO authenticated;
GRANT SELECT, INSERT (id, organization_id, day, name), DELETE ON workforce.holidays TO authenticated;
GRANT SELECT, INSERT (id, organization_id, employee_id, year, entitlement_days, carried_over_days),
  UPDATE (entitlement_days, carried_over_days) ON workforce.leave_balances TO authenticated;
-- note zámerne chýba v SELECT: čítanie iba cez workforce.leave_note().
GRANT SELECT (id, organization_id, employee_id, leave_type, date_from, date_to, half_day, days, status, decided_by, decided_at,
              rejection_reason, version, created_at, updated_at, created_by, updated_by),
  INSERT (id, organization_id, employee_id, leave_type, date_from, date_to, half_day, note),
  UPDATE (leave_type, date_from, date_to, half_day, note, status)
  ON workforce.leave_requests TO authenticated;

REVOKE ALL ON FUNCTION workforce.working_days(uuid, date, date), workforce.warning_days(uuid), workforce.in_team(uuid, text),
  workforce.can_approve_leave(uuid), workforce.can_see_leave(uuid), workforce.leave_note(uuid),
  workforce.vacation_days(uuid, integer, workforce.leave_status), workforce.decide_leave(uuid, boolean, text),
  workforce.leave_overlaps(uuid) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION workforce.working_days(uuid, date, date), workforce.warning_days(uuid), workforce.in_team(uuid, text),
  workforce.can_approve_leave(uuid), workforce.can_see_leave(uuid), workforce.leave_note(uuid),
  workforce.vacation_days(uuid, integer, workforce.leave_status), workforce.decide_leave(uuid, boolean, text),
  workforce.leave_overlaps(uuid) TO authenticated;
