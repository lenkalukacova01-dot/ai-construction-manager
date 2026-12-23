-- =====================================================================
-- Etapa 39: dochádzkový panel – spoločný Android tablet na stavbe.
--
--  * tablet nie je prihlásený ako používateľ. Má vlastný token, ktorý vie iba to, čo funkcie attendance.panel_*
--    (spúšťa ich výlučne server v role service_role). Do ostatných častí aplikácie sa s ním nedá dostať,
--  * pracovník sa potvrdí PIN kódom (bcrypt, dočasný zámok po chybách); fotografia je voliteľná a vypnutá,
--    kým firma nezapíše účel a právny základ,
--  * udalosti (príchod, odchod, prestávka, presun) sa nikdy neprepisujú. Oprava pôvodnú udalosť iba zneplatní
--    a zapíše, kto, kedy a prečo,
--  * zo smeny vznikne návrh hodín vo workforce.time_entries, ktorý sa schvaľuje rovnako ako doteraz
--    (náklady stavby, mzdové podklady aj uzávierka mesiaca ostávajú na jednom mieste).
-- =====================================================================
CREATE SCHEMA IF NOT EXISTS attendance;

INSERT INTO core.permissions (code, module, description, is_sensitive) VALUES
  ('attendance.correct.assigned', 'workforce', 'Opravovať smeny z tabletu na pridelených stavbách', true),
  ('attendance.correct.all',      'workforce', 'Opravovať smeny z tabletu na všetkých stavbách', true),
  ('attendance.photos.assigned',  'workforce', 'Vidieť fotografie z tabletu na pridelených stavbách', true),
  ('attendance.photos.all',       'workforce', 'Vidieť fotografie z tabletu na všetkých stavbách', true),
  ('attendance.devices.assigned', 'workforce', 'Spravovať tablety a PIN kódy na pridelených stavbách', true),
  ('attendance.devices.all',      'workforce', 'Spravovať tablety a PIN kódy na všetkých stavbách', true),
  ('attendance.settings.manage',  'workforce', 'Nastaviť dochádzkový panel, fotografovanie a pravidlá smien', true);

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, p.code FROM core.roles r CROSS JOIN core.permissions p
WHERE r.code = 'owner' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;
INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, x.code FROM core.roles r
JOIN (VALUES
  ('hr', 'attendance.correct.all'), ('hr', 'attendance.photos.all'), ('hr', 'attendance.devices.all'), ('hr', 'attendance.settings.manage'),
  ('project_manager', 'attendance.correct.assigned'), ('project_manager', 'attendance.photos.assigned'), ('project_manager', 'attendance.devices.assigned'),
  ('site_manager', 'attendance.correct.assigned'), ('site_manager', 'attendance.photos.assigned'), ('site_manager', 'attendance.devices.assigned')
) AS x (role_code, code) ON x.role_code = r.code AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- Tabuľky
-- ---------------------------------------------------------------------
CREATE TABLE attendance.settings (
  organization_id uuid PRIMARY KEY REFERENCES core.organizations (id) ON DELETE RESTRICT,
  photo_enabled boolean NOT NULL DEFAULT false,
  photo_on_transfer boolean NOT NULL DEFAULT false,
  photo_retention_days integer NOT NULL DEFAULT 60 CHECK (photo_retention_days BETWEEN 1 AND 365),
  photo_purpose text CHECK (photo_purpose IS NULL OR length(photo_purpose) <= 1000),
  photo_legal_basis text CHECK (photo_legal_basis IS NULL OR length(photo_legal_basis) <= 1000),
  photo_confirmed_by uuid REFERENCES core.users (id),
  photo_confirmed_at timestamptz,
  privacy_notice text CHECK (privacy_notice IS NULL OR length(privacy_notice) <= 4000),
  rounding_minutes integer NOT NULL DEFAULT 0 CHECK (rounding_minutes IN (0, 5, 10, 15)),
  auto_break_minutes integer NOT NULL DEFAULT 0 CHECK (auto_break_minutes BETWEEN 0 AND 120),
  auto_break_after_hours numeric(4,2) NOT NULL DEFAULT 6 CHECK (auto_break_after_hours BETWEEN 0 AND 24),
  overtime_after_hours numeric(4,2) CHECK (overtime_after_hours BETWEEN 1 AND 24),
  max_shift_hours integer NOT NULL DEFAULT 16 CHECK (max_shift_hours BETWEEN 8 AND 24),
  roster_scope text NOT NULL DEFAULT 'all' CHECK (roster_scope IN ('all', 'assigned')),
  version integer NOT NULL DEFAULT 1,
  updated_at timestamptz NOT NULL DEFAULT now(),
  updated_by uuid REFERENCES core.users (id),
  CHECK (NOT photo_enabled OR (length(btrim(coalesce(photo_purpose, ''))) >= 10 AND length(btrim(coalesce(photo_legal_basis, ''))) >= 10
                               AND photo_confirmed_at IS NOT NULL))
);

CREATE TABLE attendance.devices (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 100),
  is_active boolean NOT NULL DEFAULT true,
  public_key text NOT NULL,
  paired_at timestamptz,
  revoked_at timestamptz,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  UNIQUE (organization_id, id)
);
-- Tajomstvá sú mimo auditovanej tabuľky a nemá k nim prístup nikto okrem serverových funkcií.
CREATE TABLE attendance.device_secrets (
  device_id uuid PRIMARY KEY REFERENCES attendance.devices (id) ON DELETE CASCADE,
  private_key text NOT NULL,                 -- rozšifruje PIN zadaný na tablete bez signálu
  token_hash text UNIQUE,
  code_hash text UNIQUE,
  code_expires_at timestamptz
);
CREATE TABLE attendance.device_status (
  device_id uuid PRIMARY KEY REFERENCES attendance.devices (id) ON DELETE CASCADE,
  last_seen_at timestamptz,
  pending_events integer NOT NULL DEFAULT 0
);

CREATE TABLE attendance.pins (
  employee_id uuid PRIMARY KEY REFERENCES workforce.employees (id) ON DELETE CASCADE,
  pin_hash text NOT NULL,
  failed_count integer NOT NULL DEFAULT 0,
  locked_until timestamptz,
  changed_by_employee boolean NOT NULL DEFAULT false,
  set_at timestamptz NOT NULL DEFAULT now(),
  set_by uuid REFERENCES core.users (id)
);

CREATE TABLE attendance.assignments (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  employee_id uuid NOT NULL,
  project_id uuid NOT NULL,
  valid_from date NOT NULL DEFAULT current_date,
  valid_to date,
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, employee_id) REFERENCES workforce.employees (organization_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  CHECK (valid_to IS NULL OR valid_to >= valid_from)
);
CREATE INDEX attendance_assignments_idx ON attendance.assignments (employee_id, valid_from);

CREATE TABLE attendance.transfer_requests (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  employee_id uuid NOT NULL,
  from_project_id uuid,
  to_project_id uuid NOT NULL,
  starts_on date NOT NULL,
  ends_on date,
  reason text CHECK (reason IS NULL OR length(reason) <= 500),
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'cancelled')),
  decided_by uuid REFERENCES core.users (id),
  decided_at timestamptz,
  rejection_reason text CHECK (rejection_reason IS NULL OR length(rejection_reason) <= 500),
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),      -- prázdne = žiadosť podal pracovník na tablete
  FOREIGN KEY (organization_id, employee_id) REFERENCES workforce.employees (organization_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (organization_id, to_project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (organization_id, from_project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  CHECK (ends_on IS NULL OR ends_on >= starts_on),
  CHECK (from_project_id IS DISTINCT FROM to_project_id),
  CHECK (status <> 'rejected' OR rejection_reason IS NOT NULL)
);
CREATE INDEX attendance_transfers_idx ON attendance.transfer_requests (organization_id, status, starts_on);
CREATE UNIQUE INDEX attendance_transfers_one_pending ON attendance.transfer_requests (employee_id, to_project_id) WHERE status = 'pending';

-- Číslo udalosti vytvára tablet, preto opakované odoslanie nič nezdvojí.
CREATE TABLE attendance.events (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL,
  employee_id uuid NOT NULL,
  project_id uuid NOT NULL,
  to_project_id uuid,
  device_id uuid,
  kind text NOT NULL CHECK (kind IN ('in', 'out', 'break_start', 'break_end', 'transfer')),
  occurred_at timestamptz NOT NULL,
  device_time timestamptz,                   -- čas podľa hodín tabletu, iba na kontrolu
  received_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  source text NOT NULL DEFAULT 'panel' CHECK (source IN ('panel', 'correction')),
  is_offline boolean NOT NULL DEFAULT false,
  pin_status text NOT NULL DEFAULT 'ok' CHECK (pin_status IN ('ok', 'wrong', 'unverified', 'none')),
  status text NOT NULL DEFAULT 'valid' CHECK (status IN ('valid', 'review', 'void')),
  review_reason text CHECK (review_reason IN ('pin', 'old', 'forced')),
  issue text CHECK (issue IN ('duplicate_in', 'no_shift', 'break_order')),   -- udalosť nezapadá do smeny
  photo_status text NOT NULL DEFAULT 'none' CHECK (photo_status IN ('none', 'expected', 'missing', 'stored', 'deleted')),
  created_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, employee_id) REFERENCES workforce.employees (organization_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (organization_id, to_project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (organization_id, device_id) REFERENCES attendance.devices (organization_id, id) ON DELETE RESTRICT,
  CHECK ((kind = 'transfer') = (to_project_id IS NOT NULL))
);
CREATE INDEX attendance_events_employee_idx ON attendance.events (employee_id, occurred_at);
CREATE INDEX attendance_events_project_idx ON attendance.events (project_id, occurred_at DESC);

CREATE TABLE attendance.corrections (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  employee_id uuid NOT NULL,
  project_id uuid NOT NULL,
  event_id uuid NOT NULL REFERENCES attendance.events (id),          -- opravená alebo doplnená udalosť
  replaced_by uuid REFERENCES attendance.events (id),
  action text NOT NULL CHECK (action IN ('add', 'void', 'move', 'confirm')),
  old_time timestamptz,
  new_time timestamptz,
  reason text NOT NULL CHECK (length(btrim(reason)) BETWEEN 3 AND 500),
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id)
);
CREATE INDEX attendance_corrections_idx ON attendance.corrections (employee_id, created_at DESC);

-- Smena je vypočítaná z platných udalostí; jej číslo je číslo udalosti, ktorou začala.
CREATE TABLE attendance.shifts (
  id uuid PRIMARY KEY REFERENCES attendance.events (id),
  organization_id uuid NOT NULL,
  employee_id uuid NOT NULL,
  work_date date NOT NULL,
  started_at timestamptz,
  ended_at timestamptz,
  first_at timestamptz NOT NULL,             -- začiatok, alebo odchod, ak príchod chýba
  status text NOT NULL CHECK (status IN ('open', 'closed', 'attention')),
  issue text CHECK (issue IN ('missing_in', 'missing_out', 'duplicate_in', 'locked', 'closed_month', 'over_limit')),
  on_break_since timestamptz,
  current_project_id uuid NOT NULL,
  project_ids uuid[] NOT NULL,
  parts jsonb NOT NULL DEFAULT '[]',         -- [{project_id, minutes}]
  minutes integer NOT NULL DEFAULT 0,
  break_minutes integer NOT NULL DEFAULT 0,
  updated_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (organization_id, employee_id) REFERENCES workforce.employees (organization_id, id) ON DELETE RESTRICT
);
CREATE INDEX attendance_shifts_employee_idx ON attendance.shifts (employee_id, first_at);
CREATE INDEX attendance_shifts_org_idx ON attendance.shifts (organization_id, work_date DESC);

CREATE TABLE attendance.shift_entries (
  time_entry_id uuid PRIMARY KEY REFERENCES workforce.time_entries (id) ON DELETE CASCADE,
  shift_id uuid NOT NULL REFERENCES attendance.shifts (id) ON DELETE CASCADE
);
CREATE INDEX attendance_shift_entries_idx ON attendance.shift_entries (shift_id);

CREATE TABLE attendance.photos (
  event_id uuid PRIMARY KEY REFERENCES attendance.events (id),
  organization_id uuid NOT NULL,
  storage_key text UNIQUE CHECK (storage_key ~ '^org/[0-9a-f-]{36}/attendance/[0-9a-f-]{36}$'),
  size_bytes integer NOT NULL CHECK (size_bytes BETWEEN 1 AND 2097152),
  stored_at timestamptz NOT NULL DEFAULT now(),
  delete_after timestamptz NOT NULL,
  deleted_at timestamptz
);
CREATE INDEX attendance_photos_retention_idx ON attendance.photos (delete_after) WHERE deleted_at IS NULL;
CREATE TABLE attendance.photo_views (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL REFERENCES attendance.events (id),
  viewed_by uuid REFERENCES core.users (id),
  viewed_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX attendance_photo_views_idx ON attendance.photo_views (event_id, viewed_at DESC);

-- Záznamy z režimu bez signálu, ktoré sa nedali zaradiť (napr. zrušený zamestnanec). Nič sa nestratí potichu.
CREATE TABLE attendance.sync_issues (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  device_id uuid NOT NULL REFERENCES attendance.devices (id),
  message text NOT NULL,
  payload jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  resolved_at timestamptz,
  resolved_by uuid REFERENCES core.users (id)
);

-- Vyžiadanie doplnenia žiadosti o neprítomnosť (žiadosť pritom stále čaká na schválenie).
ALTER TABLE workforce.leave_requests
  ADD COLUMN question text CHECK (question IS NULL OR length(btrim(question)) BETWEEN 3 AND 500),
  ADD COLUMN question_at timestamptz,
  ADD COLUMN question_by uuid REFERENCES core.users (id),
  ADD COLUMN answer text CHECK (answer IS NULL OR length(btrim(answer)) BETWEEN 1 AND 1000),
  ADD COLUMN answered_at timestamptz;

CREATE TRIGGER stamp_creator BEFORE INSERT ON attendance.devices FOR EACH ROW EXECUTE FUNCTION core.stamp_creator();
CREATE TRIGGER touch_row BEFORE UPDATE ON attendance.devices FOR EACH ROW EXECUTE FUNCTION core.touch_row();
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON attendance.devices FOR EACH ROW EXECUTE FUNCTION core.audit_row();
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON attendance.assignments FOR EACH ROW EXECUTE FUNCTION core.audit_row();
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON attendance.transfer_requests FOR EACH ROW EXECUTE FUNCTION core.audit_row();
CREATE TRIGGER audit_row AFTER INSERT ON attendance.corrections FOR EACH ROW EXECUTE FUNCTION core.audit_row();
CREATE TRIGGER corrections_immutable BEFORE UPDATE OR DELETE ON attendance.corrections FOR EACH ROW EXECUTE FUNCTION core.forbid_change();

-- Čas, druh, pracovník ani stavba udalosti sa nikdy nemenia a udalosť sa nedá zmazať.
CREATE OR REPLACE FUNCTION attendance.guard_event() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF TG_OP = 'DELETE' OR (NEW.id, NEW.organization_id, NEW.employee_id, NEW.project_id, NEW.to_project_id, NEW.device_id, NEW.kind, NEW.occurred_at,
      NEW.device_time, NEW.received_at, NEW.source, NEW.is_offline, NEW.pin_status, NEW.created_by) IS DISTINCT FROM
     (OLD.id, OLD.organization_id, OLD.employee_id, OLD.project_id, OLD.to_project_id, OLD.device_id, OLD.kind, OLD.occurred_at,
      OLD.device_time, OLD.received_at, OLD.source, OLD.is_offline, OLD.pin_status, OLD.created_by) THEN
    RAISE EXCEPTION 'Záznam z tabletu nie je možné prepísať ani zmazať, iba opraviť s dôvodom.' USING ERRCODE = 'P0403';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_event BEFORE UPDATE OR DELETE ON attendance.events FOR EACH ROW EXECUTE FUNCTION attendance.guard_event();

-- ---------------------------------------------------------------------
-- Pomocné funkcie
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION attendance._settings(p_org uuid) RETURNS attendance.settings
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE s attendance.settings;
BEGIN
  SELECT * INTO s FROM attendance.settings WHERE organization_id = p_org;
  IF NOT FOUND THEN
    INSERT INTO attendance.settings (organization_id) VALUES (p_org) ON CONFLICT DO NOTHING;
    SELECT * INTO s FROM attendance.settings WHERE organization_id = p_org;
  END IF;
  RETURN s;
END $$;

CREATE OR REPLACE FUNCTION attendance._tz(p_org uuid) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT coalesce((SELECT timezone FROM core.organization_settings WHERE organization_id = p_org), 'Europe/Bratislava')
$$;

CREATE OR REPLACE FUNCTION attendance._round(p timestamptz, p_minutes integer) RETURNS timestamptz
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
  SELECT CASE WHEN p_minutes = 0 THEN p ELSE to_timestamp(round(extract(epoch FROM p) / (p_minutes * 60)) * p_minutes * 60) END
$$;

CREATE OR REPLACE FUNCTION attendance._assigned(p_employee uuid, p_project uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (SELECT 1 FROM attendance.assignments a WHERE a.employee_id = p_employee AND a.project_id = p_project
                   AND a.valid_from <= current_date AND (a.valid_to IS NULL OR a.valid_to >= current_date))
      OR EXISTS (SELECT 1 FROM workforce.employees e JOIN core.user_project_assignments a ON a.user_id = e.user_id AND a.record_status = 'active'
                   AND (a.valid_until IS NULL OR a.valid_until >= current_date)
                 WHERE e.id = p_employee AND a.project_id = p_project)
$$;

-- Vedúci smie spravovať PIN a opravy človeka zo svojej stavby.
CREATE OR REPLACE FUNCTION attendance.can_manage_employee(p_employee uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (SELECT 1 FROM workforce.employees e WHERE e.id = p_employee
                 AND (core.has_permission(e.organization_id, 'attendance.devices.all') OR workforce.in_team(e.id, 'attendance.devices')))
$$;

-- K tímu patria aj ľudia bez účtu, pridelení na stavbu cez dochádzkový panel.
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
  OR EXISTS (
    SELECT 1 FROM attendance.assignments a
    WHERE a.employee_id = p_employee AND (a.valid_to IS NULL OR a.valid_to >= current_date)
      AND core.has_project_permission(a.project_id, p_base))
$$;

CREATE OR REPLACE FUNCTION attendance._notify(p_org uuid, p_project uuid, p_permission text, p_except uuid, p_kind text, p_title text, p_body text,
                                              p_link text, p_dedup text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE u uuid; v_prev text; v_ok boolean;
BEGIN
  FOR u IN SELECT * FROM core._members(p_org, p_except) LOOP
    v_prev := core._act_as(u); v_ok := core.has_project_permission(p_project, p_permission); PERFORM core._act_restore(v_prev);
    IF v_ok THEN PERFORM core.inbox_add(p_org, u, p_kind, p_title, p_body, p_link, p_dedup || ':' || u); END IF;
  END LOOP;
END $$;

-- ---------------------------------------------------------------------
-- Výpočet smien
-- ---------------------------------------------------------------------
-- Hodiny zo smeny ako odoslané záznamy dochádzky. Vráti dôvod, ak ich nemožno zapísať.
CREATE OR REPLACE FUNCTION attendance._sync_entries(p_shift uuid) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  s attendance.shifts; cfg attendance.settings; r record;
  v_type workforce.work_type; v_prior integer; v_limit integer; v_regular integer; v_id uuid; v_out text;
  v_want text[] := '{}'; v_have text[]; w text;
BEGIN
  SELECT * INTO s FROM attendance.shifts WHERE id = p_shift;
  cfg := attendance._settings(s.organization_id);
  IF s.status = 'closed' THEN
    v_type := CASE WHEN EXISTS (SELECT 1 FROM workforce.holidays h WHERE h.organization_id = s.organization_id AND h.day = s.work_date) THEN 'holiday'
                   WHEN extract(isodow FROM s.work_date) >= 6 THEN 'weekend' ELSE 'regular' END;
    SELECT coalesce(sum(o.minutes), 0) INTO v_prior FROM attendance.shifts o
      WHERE o.employee_id = s.employee_id AND o.work_date = s.work_date AND o.first_at < s.first_at AND o.status = 'closed';
    v_limit := greatest(0, coalesce((cfg.overtime_after_hours * 60)::integer, 100000) - v_prior);
    FOR r IN SELECT * FROM jsonb_to_recordset(s.parts) AS x (project_id uuid, minutes integer) LOOP
      v_regular := CASE WHEN v_type = 'regular' THEN least(r.minutes, v_limit) ELSE r.minutes END;
      v_limit := v_limit - v_regular;
      IF round(v_regular / 60.0, 2) > 0 THEN v_want := v_want || (r.project_id || '|' || v_type || '|' || round(v_regular / 60.0, 2)); END IF;
      IF round((r.minutes - v_regular) / 60.0, 2) > 0 THEN v_want := v_want || (r.project_id || '|overtime|' || round((r.minutes - v_regular) / 60.0, 2)); END IF;
    END LOOP;
  END IF;
  SELECT coalesce(array_agg(t.project_id || '|' || t.work_type || '|' || t.hours), '{}') INTO v_have
    FROM attendance.shift_entries l JOIN workforce.time_entries t ON t.id = l.time_entry_id WHERE l.shift_id = s.id AND t.work_date = s.work_date;
  IF v_want <@ v_have AND v_have <@ v_want AND cardinality(v_want) = (SELECT count(*) FROM attendance.shift_entries WHERE shift_id = s.id) THEN
    RETURN NULL;
  END IF;
  IF EXISTS (SELECT 1 FROM attendance.shift_entries l JOIN workforce.time_entries t ON t.id = l.time_entry_id
             WHERE l.shift_id = s.id AND t.status = 'approved') THEN
    RETURN 'locked';
  END IF;
  BEGIN
    PERFORM set_config('app.attendance_flow', 'on', true);
    DELETE FROM workforce.time_entries t USING attendance.shift_entries l WHERE l.shift_id = s.id AND t.id = l.time_entry_id;
    FOREACH w IN ARRAY v_want LOOP
      INSERT INTO workforce.time_entries (organization_id, project_id, employee_id, work_date, hours, work_type, note, status, submitted_at)
      VALUES (s.organization_id, split_part(w, '|', 1)::uuid, s.employee_id, s.work_date, split_part(w, '|', 3)::numeric,
              split_part(w, '|', 2)::workforce.work_type, 'Z dochádzkového panela', 'submitted', now()) RETURNING id INTO v_id;
      INSERT INTO attendance.shift_entries (time_entry_id, shift_id) VALUES (v_id, s.id);
    END LOOP;
  EXCEPTION WHEN SQLSTATE 'P0422' THEN v_out := 'over_limit';
            WHEN SQLSTATE 'P0409' THEN v_out := 'closed_month';
  END;
  PERFORM set_config('app.attendance_flow', '', true);
  RETURN v_out;
END $$;

-- Uloží jednu vypočítanú smenu. Úseky: seg_* polia (stavba, od, do, práca/prestávka).
CREATE OR REPLACE FUNCTION attendance._save_shift(p_org uuid, p_employee uuid, p_id uuid, p_start timestamptz, p_end timestamptz, p_issue text,
  p_break timestamptz, p_current uuid, p_projects uuid[], p_from timestamptz[], p_to timestamptz[], p_work boolean[]) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  cfg attendance.settings := attendance._settings(p_org);
  n attendance.shifts; o attendance.shifts; v_issue text; v_cut integer; v_order uuid[] := '{}'; v_min integer[] := '{}'; v_best integer; i integer; k integer; m integer;
BEGIN
  n.id := p_id; n.organization_id := p_org; n.employee_id := p_employee; n.started_at := p_start; n.ended_at := p_end;
  n.first_at := coalesce(p_start, p_end); n.work_date := (n.first_at AT TIME ZONE attendance._tz(p_org))::date;
  n.issue := p_issue; n.on_break_since := p_break; n.current_project_id := p_current; n.break_minutes := 0;
  n.status := CASE WHEN p_issue IS NOT NULL THEN 'attention' WHEN p_end IS NULL THEN 'open' ELSE 'closed' END;
  IF p_start IS NOT NULL AND p_end IS NOT NULL THEN
    FOR i IN 1 .. coalesce(cardinality(p_projects), 0) LOOP
      m := greatest(0, round(extract(epoch FROM attendance._round(p_to[i], cfg.rounding_minutes) - attendance._round(p_from[i], cfg.rounding_minutes)) / 60))::integer;
      IF NOT p_work[i] THEN n.break_minutes := n.break_minutes + m; CONTINUE; END IF;
      k := array_position(v_order, p_projects[i]);
      IF k IS NULL THEN v_order := v_order || p_projects[i]; v_min := v_min || m; ELSE v_min[k] := v_min[k] + m; END IF;
    END LOOP;
    -- Automatická prestávka: odpočíta sa iba časť, ktorú si pracovník nezaznamenal sám, a to z najdlhšieho úseku.
    IF cfg.auto_break_minutes > n.break_minutes AND (SELECT sum(x) FROM unnest(v_min) x) > cfg.auto_break_after_hours * 60 THEN
      v_cut := cfg.auto_break_minutes - n.break_minutes;
      v_best := array_position(v_min, (SELECT max(x) FROM unnest(v_min) x));
      v_cut := least(v_cut, v_min[v_best]);
      v_min[v_best] := v_min[v_best] - v_cut; n.break_minutes := n.break_minutes + v_cut;
    END IF;
  END IF;
  n.minutes := coalesce((SELECT sum(x) FROM unnest(v_min) x), 0);
  n.parts := coalesce((SELECT jsonb_agg(jsonb_build_object('project_id', q.p, 'minutes', q.m) ORDER BY q.ord)
                       FROM unnest(v_order, v_min) WITH ORDINALITY AS q (p, m, ord)), '[]');
  n.project_ids := (SELECT array_agg(DISTINCT x) FROM unnest(p_projects || p_current) x);
  SELECT * INTO o FROM attendance.shifts WHERE id = p_id;
  IF FOUND THEN
    UPDATE attendance.shifts SET work_date = n.work_date, started_at = n.started_at, ended_at = n.ended_at, first_at = n.first_at, status = n.status, issue = n.issue,
      on_break_since = n.on_break_since, current_project_id = n.current_project_id, project_ids = n.project_ids, parts = n.parts, minutes = n.minutes,
      break_minutes = n.break_minutes, updated_at = now()
    WHERE id = p_id AND (work_date, started_at, ended_at, first_at, status, issue, on_break_since, current_project_id, project_ids, parts, minutes, break_minutes)
      IS DISTINCT FROM (n.work_date, n.started_at, n.ended_at, n.first_at, n.status, n.issue, n.on_break_since, n.current_project_id, n.project_ids, n.parts, n.minutes, n.break_minutes);
  ELSE
    n.updated_at := now();
    INSERT INTO attendance.shifts VALUES (n.*);
  END IF;
  v_issue := attendance._sync_entries(p_id);
  IF v_issue IS NOT NULL THEN
    UPDATE attendance.shifts SET status = 'attention', issue = v_issue, updated_at = now() WHERE id = p_id;
  END IF;
END $$;

-- Prepočíta smeny pracovníka od okamihu p_from (vrátane smeny, ktorá vtedy bežala).
CREATE OR REPLACE FUNCTION attendance._recompute(p_employee uuid, p_from timestamptz) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  v_org uuid; v_max interval; v_start timestamptz; e attendance.events; v_seen uuid[] := '{}'; v_issue text; r record;
  c_id uuid; c_start timestamptz; c_issue text; c_project uuid; c_break timestamptz; c_seg timestamptz;
  a_p uuid[]; a_f timestamptz[]; a_t timestamptz[]; a_w boolean[];
BEGIN
  SELECT organization_id INTO v_org FROM workforce.employees WHERE id = p_employee;
  v_max := make_interval(hours => (attendance._settings(v_org)).max_shift_hours);
  SELECT coalesce(max(first_at), p_from) INTO v_start FROM attendance.shifts WHERE employee_id = p_employee AND first_at < p_from;
  FOR e IN SELECT * FROM attendance.events WHERE employee_id = p_employee AND status = 'valid' AND occurred_at >= v_start
           ORDER BY occurred_at, received_at, id LOOP
    v_issue := NULL;
    -- Smena bez odchodu dlhšia ako maximum sa ukončí ako nedoriešená.
    IF c_id IS NOT NULL AND e.occurred_at - c_start > v_max THEN
      PERFORM attendance._save_shift(v_org, p_employee, c_id, c_start, NULL, 'missing_out', NULL, c_project, a_p, a_f, a_t, a_w);
      v_seen := v_seen || c_id; c_id := NULL;
    END IF;
    IF e.kind = 'in' THEN
      IF c_id IS NOT NULL THEN v_issue := 'duplicate_in'; c_issue := 'duplicate_in';
      ELSE
        c_id := e.id; c_start := e.occurred_at; c_issue := NULL; c_project := e.project_id; c_break := NULL; c_seg := e.occurred_at;
        a_p := '{}'; a_f := '{}'; a_t := '{}'; a_w := '{}';
      END IF;
    ELSIF e.kind = 'out' THEN
      IF c_id IS NULL THEN
        PERFORM attendance._save_shift(v_org, p_employee, e.id, NULL, e.occurred_at, 'missing_in', NULL, e.project_id, '{}', '{}', '{}', '{}');
        v_seen := v_seen || e.id;
      ELSE
        PERFORM attendance._save_shift(v_org, p_employee, c_id, c_start, e.occurred_at, c_issue, NULL, c_project,
                                       a_p || c_project, a_f || c_seg, a_t || e.occurred_at, a_w || (c_break IS NULL));
        v_seen := v_seen || c_id; c_id := NULL;
      END IF;
    ELSIF c_id IS NULL THEN v_issue := 'no_shift';
    ELSIF (e.kind = 'break_start' AND c_break IS NOT NULL) OR (e.kind = 'break_end' AND c_break IS NULL) THEN v_issue := 'break_order';
    ELSE
      a_p := a_p || c_project; a_f := a_f || c_seg; a_t := a_t || e.occurred_at; a_w := a_w || (c_break IS NULL); c_seg := e.occurred_at;
      IF e.kind = 'transfer' THEN c_project := e.to_project_id; END IF;
      c_break := CASE WHEN e.kind = 'break_start' THEN e.occurred_at END;
    END IF;
    IF e.issue IS DISTINCT FROM v_issue THEN UPDATE attendance.events SET issue = v_issue WHERE id = e.id; END IF;
  END LOOP;
  IF c_id IS NOT NULL THEN
    PERFORM attendance._save_shift(v_org, p_employee, c_id, c_start, NULL, CASE WHEN now() - c_start > v_max THEN 'missing_out' ELSE c_issue END,
                                   c_break, c_project, a_p, a_f, a_t, a_w);
    v_seen := v_seen || c_id;
  END IF;
  -- Smeny, ktoré po oprave už neexistujú.
  FOR r IN SELECT id FROM attendance.shifts WHERE employee_id = p_employee AND first_at >= v_start AND id <> ALL (v_seen) LOOP
    UPDATE attendance.shifts SET status = 'attention', issue = NULL, parts = '[]', minutes = 0 WHERE id = r.id;
    v_issue := attendance._sync_entries(r.id);
    IF v_issue IS NULL THEN DELETE FROM attendance.shifts WHERE id = r.id;
    ELSE UPDATE attendance.shifts SET issue = v_issue, updated_at = now() WHERE id = r.id; END IF;
  END LOOP;
END $$;

-- Stav pracovníka práve teraz.
CREATE OR REPLACE FUNCTION attendance._open_shift(p_employee uuid) RETURNS attendance.shifts
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT s.* FROM attendance.shifts s
  WHERE s.employee_id = p_employee AND s.ended_at IS NULL AND (s.issue IS NULL OR s.issue = 'duplicate_in')
    AND s.started_at > now() - make_interval(hours => coalesce((SELECT max_shift_hours FROM attendance.settings WHERE organization_id = s.organization_id), 16))
  ORDER BY s.started_at DESC LIMIT 1
$$;

-- Hodiny vypočítané z tabletu sa menia iba opravou smeny; poznámku a položku rozpočtu možno doplniť.
CREATE OR REPLACE FUNCTION attendance.guard_linked_entry() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF coalesce(current_setting('app.attendance_flow', true), '') = 'on'
     OR NOT EXISTS (SELECT 1 FROM attendance.shift_entries WHERE time_entry_id = OLD.id) THEN
    RETURN coalesce(NEW, OLD);
  END IF;
  IF TG_OP = 'DELETE' OR (NEW.hours, NEW.work_date, NEW.work_type) IS DISTINCT FROM (OLD.hours, OLD.work_date, OLD.work_type) THEN
    RAISE EXCEPTION 'Tieto hodiny vznikli z dochádzkového panela. Opravte príchod alebo odchod v časti Smeny.' USING ERRCODE = 'P0409';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_linked_entry BEFORE UPDATE OR DELETE ON workforce.time_entries FOR EACH ROW EXECUTE FUNCTION attendance.guard_linked_entry();
-- Beží až po guard_time_entry, ktorý by upravený záznam vrátil do návrhu.
CREATE OR REPLACE FUNCTION attendance.keep_submitted() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF OLD.status = 'submitted' AND NEW.status = 'draft' AND EXISTS (SELECT 1 FROM attendance.shift_entries WHERE time_entry_id = OLD.id) THEN
    NEW.status := 'submitted'; NEW.submitted_at := OLD.submitted_at;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER zz_keep_submitted BEFORE UPDATE ON workforce.time_entries FOR EACH ROW EXECUTE FUNCTION attendance.keep_submitted();

-- ---------------------------------------------------------------------
-- Tablet (iba service_role)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION attendance._device(p_token_hash text) RETURNS attendance.devices
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE d attendance.devices;
BEGIN
  SELECT x.* INTO d FROM attendance.device_secrets s JOIN attendance.devices x ON x.id = s.device_id
    JOIN core.organizations o ON o.id = x.organization_id AND o.record_status = 'active'
    WHERE s.token_hash = p_token_hash AND x.is_active;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Tablet nie je spárovaný alebo bol odpojený. Požiadajte vedúceho o nový párovací kód.' USING ERRCODE = 'P0401';
  END IF;
  UPDATE attendance.device_status SET last_seen_at = now() WHERE device_id = d.id;
  RETURN d;
END $$;

CREATE OR REPLACE FUNCTION attendance.panel_pair(p_code_hash text, p_token_hash text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_id uuid;
BEGIN
  UPDATE attendance.device_secrets s SET token_hash = p_token_hash, code_hash = NULL, code_expires_at = NULL
    FROM attendance.devices d WHERE d.id = s.device_id AND d.is_active AND s.code_hash = p_code_hash AND s.code_expires_at > now()
    RETURNING s.device_id INTO v_id;
  IF v_id IS NULL THEN
    RAISE EXCEPTION 'Párovací kód neplatí alebo vypršal. Vytvorte nový v časti Dochádzka, Tablety.' USING ERRCODE = 'P0404';
  END IF;
  UPDATE attendance.devices SET paired_at = now() WHERE id = v_id;
  RETURN jsonb_build_object('device_id', v_id);
END $$;

CREATE OR REPLACE FUNCTION attendance.panel_state(p_token_hash text, p_pending integer DEFAULT 0) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE d attendance.devices := attendance._device(p_token_hash); s attendance.settings := attendance._settings(d.organization_id);
BEGIN
  UPDATE attendance.device_status SET pending_events = greatest(0, p_pending) WHERE device_id = d.id;
  RETURN jsonb_build_object(
    'device_id', d.id, 'device_name', d.name, 'public_key', d.public_key, 'server_time', clock_timestamp(),
    'timezone', attendance._tz(d.organization_id),
    'organization', (SELECT name FROM core.organizations WHERE id = d.organization_id),
    'project', (SELECT jsonb_build_object('id', p.id, 'name', p.name, 'number', p.project_number) FROM projects.projects p WHERE p.id = d.project_id),
    'projects', (SELECT coalesce(jsonb_agg(jsonb_build_object('id', p.id, 'name', p.name, 'number', p.project_number, 'address', p.site_address,
                         'manager', nullif(btrim(u.full_name), '')) ORDER BY p.name), '[]')
                 FROM projects.projects p LEFT JOIN core.users u ON u.id = coalesce(p.site_manager_id, p.project_manager_id) WHERE p.organization_id = d.organization_id AND p.status NOT IN ('archived', 'completed')),
    'photo', s.photo_enabled, 'photo_on_transfer', s.photo_enabled AND s.photo_on_transfer, 'photo_retention_days', s.photo_retention_days,
    'photo_purpose', CASE WHEN s.photo_enabled THEN s.photo_purpose END, 'privacy_notice', s.privacy_notice,
    'employees', (
      SELECT coalesce(jsonb_agg(jsonb_build_object('id', q.id, 'first_name', q.first_name, 'last_name', q.last_name, 'assigned', q.assigned,
               'state', CASE WHEN q.sh IS NULL THEN 'out' WHEN q.br IS NOT NULL THEN 'break' ELSE 'in' END,
               'since', coalesce(q.br, q.st), 'project_id', q.cp, 'has_pin', q.has_pin)
               ORDER BY q.assigned DESC, q.last_name, q.first_name), '[]')
      FROM (SELECT e.id, e.first_name, e.last_name, o.id AS sh, o.on_break_since AS br, o.started_at AS st, o.current_project_id AS cp,
                   attendance._assigned(e.id, d.project_id) AS assigned, EXISTS (SELECT 1 FROM attendance.pins p WHERE p.employee_id = e.id) AS has_pin
            FROM workforce.employees e LEFT JOIN LATERAL attendance._open_shift(e.id) o ON true
            WHERE e.organization_id = d.organization_id AND e.is_active) q
      WHERE s.roster_scope = 'all' OR q.assigned OR q.cp = d.project_id));
END $$;

-- Overí PIN. Výsledok vracia ako stav, nie výnimku, aby sa počet chybných pokusov vždy uložil.
CREATE OR REPLACE FUNCTION attendance._check_pin(p_employee uuid, p_pin text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE x attendance.pins; v_until timestamptz;
BEGIN
  SELECT * INTO x FROM attendance.pins WHERE employee_id = p_employee FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('status', 'no_pin', 'message', 'Nemáte ešte PIN kód. Vydá vám ho vedúci stavby alebo HR.');
  END IF;
  IF x.locked_until > now() THEN
    RETURN jsonb_build_object('status', 'locked', 'locked_until', x.locked_until,
      'message', 'PIN je po viacerých chybách dočasne zablokovaný. Skúste to neskôr alebo požiadajte vedúceho o nový PIN.');
  END IF;
  IF p_pin ~ '^[0-9]{4,6}$' AND x.pin_hash = extensions.crypt(p_pin, x.pin_hash) THEN
    IF x.failed_count > 0 OR x.locked_until IS NOT NULL THEN
      UPDATE attendance.pins SET failed_count = 0, locked_until = NULL WHERE employee_id = p_employee;
    END IF;
    RETURN jsonb_build_object('status', 'ok');
  END IF;
  v_until := CASE WHEN x.failed_count + 1 >= 15 THEN now() + interval '1 day' WHEN (x.failed_count + 1) % 5 = 0 THEN now() + interval '5 minutes' END;
  UPDATE attendance.pins SET failed_count = failed_count + 1, locked_until = v_until WHERE employee_id = p_employee;
  RETURN jsonb_build_object('status', CASE WHEN v_until IS NULL THEN 'wrong_pin' ELSE 'locked' END, 'locked_until', v_until,
    'message', CASE WHEN v_until IS NULL THEN 'Nesprávny PIN.' ELSE 'Priveľa nesprávnych pokusov, PIN je dočasne zablokovaný.' END);
END $$;

-- Pracovník sa smie potvrdiť iba na tablete svojej firmy.
CREATE OR REPLACE FUNCTION attendance._auth(d attendance.devices, p_employee uuid, p_pin text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM workforce.employees WHERE id = p_employee AND organization_id = d.organization_id AND is_active) THEN
    RAISE EXCEPTION 'Pracovník sa v zozname nenašiel. Obnovte zoznam.' USING ERRCODE = 'P0404';
  END IF;
  RETURN attendance._check_pin(p_employee, p_pin);
END $$;

CREATE OR REPLACE FUNCTION attendance.panel_key(p_token_hash text) RETURNS text
LANGUAGE sql SECURITY DEFINER SET search_path = '' AS $$
  SELECT s.private_key FROM attendance.device_secrets s JOIN attendance.devices d ON d.id = s.device_id WHERE s.token_hash = p_token_hash AND d.is_active
$$;

CREATE OR REPLACE FUNCTION attendance._event_result(p_event uuid, p_extra jsonb DEFAULT '{}') RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT jsonb_build_object('status', 'ok', 'event_id', e.id, 'kind', e.kind, 'occurred_at', e.occurred_at, 'photo', e.photo_status = 'expected',
    'project_name', (SELECT name FROM projects.projects WHERE id = coalesce(e.to_project_id, e.project_id)),
    'review', e.status = 'review',
    'minutes', (SELECT s.minutes FROM attendance.shifts s WHERE s.employee_id = e.employee_id AND s.ended_at = e.occurred_at AND s.status = 'closed')) || p_extra
  FROM attendance.events e WHERE e.id = p_event
$$;

-- Príchod, odchod, prestávka alebo presun.
-- p: id, employee_id, kind, pin, to_project_id, project_id, device_time, occurred_at, sent_at, offline, pin_failed, force, photo ('expected' | 'missing')
CREATE OR REPLACE FUNCTION attendance.panel_event(p_token_hash text, p jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  d attendance.devices := attendance._device(p_token_hash); s attendance.settings := attendance._settings(d.organization_id);
  v_id uuid := (p ->> 'id')::uuid; v_emp uuid := (p ->> 'employee_id')::uuid; v_kind text := p ->> 'kind';
  v_offline boolean := coalesce((p ->> 'offline')::boolean, false); v_force boolean := coalesce((p ->> 'force')::boolean, false);
  v_project uuid := d.project_id; v_to uuid := (p ->> 'to_project_id')::uuid; v_at timestamptz := clock_timestamp();
  e attendance.events; o attendance.shifts; v_auth jsonb; v_pin text := 'ok'; v_status text := 'valid'; v_review text; v_extra jsonb := '{}'; v_missed date; v_photo text;
BEGIN
  SELECT * INTO e FROM attendance.events WHERE id = v_id;
  IF FOUND THEN
    IF e.device_id IS DISTINCT FROM d.id OR e.employee_id <> v_emp OR e.kind <> v_kind THEN
      RAISE EXCEPTION 'Číslo záznamu už patrí inému záznamu.' USING ERRCODE = 'P0409';
    END IF;
    RETURN CASE WHEN v_offline THEN jsonb_build_object('status', 'stored', 'event_id', v_id, 'photo', e.photo_status = 'expected')
                ELSE attendance._event_result(v_id) END;
  END IF;
  IF v_offline THEN
    -- Záznam bez signálu sa nikdy nezahodí potichu: čo sa nedá zaradiť, uvidí vedúci.
    v_project := coalesce((p ->> 'project_id')::uuid, d.project_id);
    IF NOT EXISTS (SELECT 1 FROM workforce.employees WHERE id = v_emp AND organization_id = d.organization_id)
       OR NOT EXISTS (SELECT 1 FROM projects.projects WHERE id = v_project AND organization_id = d.organization_id)
       OR (v_kind = 'transfer' AND NOT EXISTS (SELECT 1 FROM projects.projects WHERE id = v_to AND organization_id = d.organization_id)) THEN
      INSERT INTO attendance.sync_issues (id, organization_id, project_id, device_id, message, payload)
      VALUES (v_id, d.organization_id, d.project_id, d.id, 'Pracovník alebo stavba zo záznamu už neexistuje.', p - 'pin') ON CONFLICT DO NOTHING;
      RETURN jsonb_build_object('status', 'stored', 'event_id', v_id, 'photo', false);
    END IF;
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('attendance:' || v_emp, 0));

  IF v_offline THEN
    v_auth := CASE WHEN p ->> 'pin' IS NULL THEN '{"status":"unverified"}'::jsonb ELSE attendance._check_pin(v_emp, p ->> 'pin') END;
    v_pin := CASE v_auth ->> 'status' WHEN 'ok' THEN 'ok' WHEN 'wrong_pin' THEN 'wrong' WHEN 'no_pin' THEN 'none' ELSE 'unverified' END;
    -- Rozdiel hodín tabletu a servera sa odčíta; budúci čas nie je možný.
    v_at := least(clock_timestamp(), (p ->> 'occurred_at')::timestamptz + (clock_timestamp() - (p ->> 'sent_at')::timestamptz));
    IF v_pin <> 'ok' THEN v_status := 'review'; v_review := 'pin';
    ELSIF v_at < now() - interval '7 days' THEN v_status := 'review'; v_review := 'old'; END IF;
  ELSE
    v_auth := attendance._auth(d, v_emp, p ->> 'pin');
    IF v_auth ->> 'status' <> 'ok' THEN RETURN v_auth; END IF;
    o := attendance._open_shift(v_emp);
    IF v_kind = 'in' AND o.id IS NOT NULL THEN
      RETURN jsonb_build_object('status', 'refused', 'code', 'already_in', 'since', o.started_at, 'other_project', o.current_project_id <> d.project_id,
        'message', 'Príchod už máte zapísaný (' || to_char(o.started_at AT TIME ZONE attendance._tz(d.organization_id), 'HH24:MI') || ', '
                   || (SELECT name FROM projects.projects WHERE id = o.current_project_id) || ').');
    ELSIF v_kind <> 'in' AND o.id IS NULL THEN
      IF v_kind <> 'out' THEN
        RETURN jsonb_build_object('status', 'refused', 'code', 'not_in', 'message', 'Najprv zapíšte príchod.');
      ELSIF NOT v_force THEN
        RETURN jsonb_build_object('status', 'refused', 'code', 'confirm_out', 'message', 'Dnes nemáte zapísaný príchod. Odchod sa zapíše a vedúci doplní čas príchodu.');
      END IF;
    ELSIF v_kind = 'break_start' AND o.on_break_since IS NOT NULL THEN
      RETURN jsonb_build_object('status', 'refused', 'code', 'on_break', 'message', 'Prestávka už beží.');
    ELSIF v_kind = 'break_end' AND o.on_break_since IS NULL THEN
      RETURN jsonb_build_object('status', 'refused', 'code', 'not_on_break', 'message', 'Žiadna prestávka nebeží.');
    ELSIF v_kind = 'transfer' THEN
      v_project := o.current_project_id;
      IF v_to = v_project OR NOT EXISTS (SELECT 1 FROM projects.projects WHERE id = v_to AND organization_id = d.organization_id AND status NOT IN ('archived', 'completed')) THEN
        RETURN jsonb_build_object('status', 'refused', 'code', 'same_project', 'message', 'Vyberte inú stavbu, ako na ktorej práve ste.');
      END IF;
    END IF;
    IF v_kind = 'in' THEN
      SELECT max(work_date) INTO v_missed FROM attendance.shifts WHERE employee_id = v_emp AND ended_at IS NULL AND first_at > now() - interval '7 days';
      IF v_missed IS NOT NULL THEN v_extra := jsonb_build_object('missing_out', v_missed); END IF;
    END IF;
  END IF;

  v_photo := CASE WHEN NOT s.photo_enabled OR v_kind NOT IN ('in', 'out', 'transfer') OR (v_kind = 'transfer' AND NOT s.photo_on_transfer) THEN 'none'
                  WHEN p ->> 'photo' = 'expected' THEN 'expected' ELSE 'missing' END;
  INSERT INTO attendance.events (id, organization_id, employee_id, project_id, to_project_id, device_id, kind, occurred_at, device_time, is_offline, pin_status, status, review_reason, photo_status)
  VALUES (v_id, d.organization_id, v_emp, v_project, CASE WHEN v_kind = 'transfer' THEN v_to END, d.id, v_kind, v_at,
          coalesce((p ->> 'device_time')::timestamptz, (p ->> 'occurred_at')::timestamptz), v_offline, v_pin, v_status, v_review, v_photo);
  IF v_status = 'valid' THEN PERFORM attendance._recompute(v_emp, v_at); END IF;
  IF v_offline THEN RETURN jsonb_build_object('status', 'stored', 'event_id', v_id, 'photo', v_photo = 'expected'); END IF;
  RETURN attendance._event_result(v_id, v_extra);
END $$;

-- Fotografia príde až po zápise udalosti, aby jej zlyhanie nikdy nezdržalo dochádzku.
CREATE OR REPLACE FUNCTION attendance.panel_photo_key(p_token_hash text, p_event uuid) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE d attendance.devices := attendance._device(p_token_hash); e attendance.events;
BEGIN
  SELECT * INTO e FROM attendance.events WHERE id = p_event AND device_id = d.id;
  IF NOT FOUND THEN RAISE EXCEPTION 'Záznam k fotografii neexistuje.' USING ERRCODE = 'P0404'; END IF;
  RETURN CASE WHEN e.photo_status = 'expected' THEN 'org/' || d.organization_id || '/attendance/' || e.id END;
END $$;
CREATE OR REPLACE FUNCTION attendance.panel_photo_done(p_token_hash text, p_event uuid, p_size integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_key text := attendance.panel_photo_key(p_token_hash, p_event); d attendance.devices := attendance._device(p_token_hash);
BEGIN
  IF v_key IS NULL THEN RETURN; END IF;
  INSERT INTO attendance.photos (event_id, organization_id, storage_key, size_bytes, delete_after)
  VALUES (p_event, d.organization_id, v_key, p_size, now() + make_interval(days => (attendance._settings(d.organization_id)).photo_retention_days));
  UPDATE attendance.events SET photo_status = 'stored' WHERE id = p_event;
END $$;

-- Moja dochádzka, žiadosti a zostatok dovolenky. Vracia výlučne údaje pracovníka, ktorý zadal PIN.
CREATE OR REPLACE FUNCTION attendance.panel_my(p_token_hash text, p_employee uuid, p_pin text, p_month date DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  d attendance.devices := attendance._device(p_token_hash); v_auth jsonb := attendance._auth(d, p_employee, p_pin); o attendance.shifts;
  v_today date := (now() AT TIME ZONE attendance._tz(d.organization_id))::date; v_month date := date_trunc('month', coalesce(p_month, v_today))::date;
  v_year integer := extract(year FROM v_today);
BEGIN
  IF v_auth ->> 'status' <> 'ok' THEN RETURN v_auth; END IF;
  o := attendance._open_shift(p_employee);
  RETURN jsonb_build_object('status', 'ok', 'month', to_char(v_month, 'YYYY-MM'),
    'state', CASE WHEN o.id IS NULL THEN 'out' WHEN o.on_break_since IS NOT NULL THEN 'break' ELSE 'in' END,
    'since', coalesce(o.on_break_since, o.started_at), 'project_id', o.current_project_id,
    'shifts', (SELECT coalesce(jsonb_agg(jsonb_build_object('id', s.id, 'work_date', s.work_date, 'started_at', s.started_at, 'ended_at', s.ended_at,
                 'status', s.status, 'issue', s.issue, 'minutes', s.minutes, 'break_minutes', s.break_minutes,
                 'projects', (SELECT string_agg(p.name, ', ' ORDER BY p.name) FROM projects.projects p WHERE p.id = ANY (s.project_ids))) ORDER BY s.first_at DESC), '[]')
               FROM attendance.shifts s WHERE s.employee_id = p_employee AND s.work_date >= v_month AND s.work_date < v_month + interval '1 month'),
    'review', (SELECT count(*) FROM attendance.events e WHERE e.employee_id = p_employee AND e.status = 'review'),
    'leaves', (SELECT coalesce(jsonb_agg(jsonb_build_object('id', r.id, 'leave_type', r.leave_type, 'date_from', r.date_from, 'date_to', r.date_to, 'half_day', r.half_day,
                 'days', r.days, 'status', r.status, 'rejection_reason', r.rejection_reason, 'question', r.question, 'answer', r.answer, 'decided_at', r.decided_at,
                 'decided_by', (SELECT u.full_name FROM core.users u WHERE u.id = r.decided_by)) ORDER BY r.date_from DESC), '[]')
               FROM workforce.leave_requests r WHERE r.employee_id = p_employee AND r.date_to >= make_date(v_year, 1, 1)),
    'transfers', (SELECT coalesce(jsonb_agg(jsonb_build_object('id', t.id, 'to_project', p.name, 'starts_on', t.starts_on, 'ends_on', t.ends_on, 'status', t.status,
                    'rejection_reason', t.rejection_reason) ORDER BY t.created_at DESC), '[]')
                  FROM attendance.transfer_requests t JOIN projects.projects p ON p.id = t.to_project_id
                  WHERE t.employee_id = p_employee AND (t.status = 'pending' OR t.created_at > now() - interval '60 days')),
    'holidays', (SELECT coalesce(jsonb_agg(jsonb_build_object('day', h.day, 'name', h.name) ORDER BY h.day), '[]') FROM workforce.holidays h
                 WHERE h.organization_id = d.organization_id AND h.day >= v_today - 31 AND h.day < v_today + 550),
    'vacation', (SELECT jsonb_build_object('year', v_year, 'entitlement', b.entitlement_days + b.carried_over_days,
                   'used', (SELECT coalesce(sum(r.days), 0) FROM workforce.leave_requests r WHERE r.employee_id = p_employee AND r.leave_type = 'vacation'
                            AND r.status = 'approved' AND extract(year FROM r.date_from) = v_year),
                   'pending', (SELECT coalesce(sum(r.days), 0) FROM workforce.leave_requests r WHERE r.employee_id = p_employee AND r.leave_type = 'vacation'
                               AND r.status = 'pending' AND extract(year FROM r.date_from) = v_year))
                 FROM workforce.leave_balances b WHERE b.employee_id = p_employee AND b.year = v_year));
END $$;

-- Žiadosti z tabletu. p: action (leave | leave_cancel | leave_answer | transfer | transfer_cancel | pin), ostatné podľa akcie
CREATE OR REPLACE FUNCTION attendance.panel_action(p_token_hash text, p_employee uuid, p_pin text, p jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  d attendance.devices := attendance._device(p_token_hash); v_auth jsonb := attendance._auth(d, p_employee, p_pin); a text := p ->> 'action';
  v_id uuid := (p ->> 'id')::uuid; r workforce.leave_requests; v_new text := p ->> 'new_pin'; v_from uuid; v_to uuid; v_name text;
  v_today date := (now() AT TIME ZONE attendance._tz(d.organization_id))::date;
BEGIN
  IF v_auth ->> 'status' <> 'ok' THEN RETURN v_auth; END IF;
  SELECT first_name || ' ' || last_name INTO v_name FROM workforce.employees WHERE id = p_employee;
  IF a = 'leave' THEN
    -- Opakované odoslanie tej istej žiadosti nič nezdvojí.
    IF EXISTS (SELECT 1 FROM workforce.leave_requests WHERE id = v_id AND employee_id = p_employee) THEN RETURN v_auth; END IF;
    INSERT INTO workforce.leave_requests (id, organization_id, employee_id, leave_type, date_from, date_to, half_day, note)
    VALUES (v_id, d.organization_id, p_employee, (p ->> 'leave_type')::workforce.leave_type, (p ->> 'date_from')::date, (p ->> 'date_to')::date,
            coalesce((p ->> 'half_day')::boolean, false), nullif(btrim(coalesce(p ->> 'note', '')), ''));
  ELSIF a IN ('leave_cancel', 'leave_answer') THEN
    SELECT * INTO r FROM workforce.leave_requests WHERE id = v_id AND employee_id = p_employee FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Žiadosť sa nenašla.' USING ERRCODE = 'P0404'; END IF;
    IF r.status <> 'pending' THEN RAISE EXCEPTION 'O žiadosti už bolo rozhodnuté.' USING ERRCODE = 'P0409'; END IF;
    IF a = 'leave_cancel' THEN
      PERFORM set_config('app.leave_flow', 'on', true);
      UPDATE workforce.leave_requests SET status = 'cancelled' WHERE id = v_id;
      PERFORM set_config('app.leave_flow', 'off', true);
    ELSE
      PERFORM workforce._answer_leave(v_id, p ->> 'answer');
    END IF;
  ELSIF a = 'transfer' THEN
    v_to := (p ->> 'to_project_id')::uuid;
    IF NOT EXISTS (SELECT 1 FROM projects.projects WHERE id = v_to AND organization_id = d.organization_id AND status NOT IN ('archived', 'completed')) THEN
      RAISE EXCEPTION 'Vybraná stavba nie je dostupná.' USING ERRCODE = 'P0422';
    END IF;
    IF (p ->> 'starts_on')::date < v_today THEN RAISE EXCEPTION 'Preloženie môže začať najskôr dnes.' USING ERRCODE = 'P0422'; END IF;
    IF EXISTS (SELECT 1 FROM attendance.transfer_requests WHERE id = v_id AND employee_id = p_employee) THEN RETURN v_auth; END IF;
    SELECT x.project_id INTO v_from FROM attendance.assignments x WHERE x.employee_id = p_employee AND x.valid_from <= v_today AND (x.valid_to IS NULL OR x.valid_to >= v_today)
      ORDER BY x.valid_from DESC LIMIT 1;
    v_from := coalesce(v_from, d.project_id);
    IF v_from = v_to THEN RAISE EXCEPTION 'Na túto stavbu ste už pridelený.' USING ERRCODE = 'P0422'; END IF;
    INSERT INTO attendance.transfer_requests (id, organization_id, employee_id, from_project_id, to_project_id, starts_on, ends_on, reason)
    VALUES (v_id, d.organization_id, p_employee, v_from, v_to, (p ->> 'starts_on')::date, (p ->> 'ends_on')::date, nullif(btrim(coalesce(p ->> 'reason', '')), ''));
    PERFORM attendance._notify(d.organization_id, v_to, 'attendance.approve', (SELECT user_id FROM workforce.employees WHERE id = p_employee), 'attendance_transfer',
      'Žiadosť o preloženie: ' || v_name, v_name || ' žiada o preloženie na stavbu ' || (SELECT name FROM projects.projects WHERE id = v_to) || ' od '
      || to_char((p ->> 'starts_on')::date, 'DD.MM.YYYY') || '.', '/attendance/transfers', 'attendance_transfer:' || v_id);
  ELSIF a = 'transfer_cancel' THEN
    UPDATE attendance.transfer_requests SET status = 'cancelled' WHERE id = v_id AND employee_id = p_employee AND status = 'pending';
    IF NOT FOUND THEN RAISE EXCEPTION 'O žiadosti už bolo rozhodnuté.' USING ERRCODE = 'P0409'; END IF;
  ELSIF a = 'pin' THEN
    IF v_new !~ '^[0-9]{4,6}$' OR v_new ~ '^(.)\1*$' OR position(v_new IN '01234567890') > 0 OR position(v_new IN '09876543210') > 0 THEN
      RAISE EXCEPTION 'Nový PIN musí mať 4 až 6 číslic a nesmie byť jednoduchý (1234, 0000…).' USING ERRCODE = 'P0422';
    END IF;
    UPDATE attendance.pins SET pin_hash = extensions.crypt(v_new, extensions.gen_salt('bf', 8)), changed_by_employee = true, set_at = now(), set_by = NULL
      WHERE employee_id = p_employee;
  ELSE
    RAISE EXCEPTION 'Neznáma akcia.' USING ERRCODE = 'P0422';
  END IF;
  RETURN v_auth;
END $$;

-- ---------------------------------------------------------------------
-- Žiadosti o neprítomnosť: vyžiadanie doplnenia
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION workforce._answer_leave(p_id uuid, p_answer text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE r workforce.leave_requests; v_name text; v_prev text; v_ok boolean;
BEGIN
  SELECT * INTO r FROM workforce.leave_requests WHERE id = p_id FOR UPDATE;
  IF r.status <> 'pending' OR r.question IS NULL OR r.answer IS NOT NULL THEN RAISE EXCEPTION 'Žiadosť nečaká na doplnenie.' USING ERRCODE = 'P0409'; END IF;
  IF length(btrim(coalesce(p_answer, ''))) = 0 THEN RAISE EXCEPTION 'Napíšte odpoveď.' USING ERRCODE = 'P0422'; END IF;
  UPDATE workforce.leave_requests SET answer = btrim(p_answer), answered_at = now() WHERE id = p_id;
  SELECT first_name || ' ' || last_name INTO v_name FROM workforce.employees WHERE id = r.employee_id;
  v_prev := core._act_as(r.question_by); v_ok := workforce.can_approve_leave(r.employee_id); PERFORM core._act_restore(v_prev);
  IF v_ok THEN
    PERFORM core.inbox_add(r.organization_id, r.question_by, 'leave_request', 'Doplnená žiadosť: ' || v_name, 'Pracovník odpovedal na vašu otázku k žiadosti.',
                           '/leave', 'leave_answer:' || p_id || ':' || extract(epoch FROM clock_timestamp()));
  END IF;
END $$;
CREATE OR REPLACE FUNCTION workforce.answer_leave(p_id uuid, p_answer text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM workforce.leave_requests r WHERE r.id = p_id AND workforce.is_own_employee(r.employee_id)) THEN
    RAISE EXCEPTION 'Žiadosť neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  PERFORM workforce._answer_leave(p_id, p_answer);
END $$;
CREATE OR REPLACE FUNCTION workforce.ask_leave(p_id uuid, p_question text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE r workforce.leave_requests;
BEGIN
  SELECT * INTO r FROM workforce.leave_requests WHERE id = p_id FOR UPDATE;
  IF NOT FOUND OR NOT workforce.can_approve_leave(r.employee_id) THEN
    RAISE EXCEPTION 'Žiadosť neexistuje alebo na ňu nemáte oprávnenie.' USING ERRCODE = 'P0404';
  END IF;
  IF r.status <> 'pending' THEN RAISE EXCEPTION 'Žiadosť už bola spracovaná.' USING ERRCODE = 'P0409'; END IF;
  IF length(btrim(coalesce(p_question, ''))) < 3 THEN RAISE EXCEPTION 'Napíšte, čo má pracovník doplniť.' USING ERRCODE = 'P0422'; END IF;
  UPDATE workforce.leave_requests SET question = btrim(p_question), question_at = now(), question_by = auth.uid(), answer = NULL, answered_at = NULL WHERE id = p_id;
  PERFORM core.inbox_add(r.organization_id, (SELECT user_id FROM workforce.employees WHERE id = r.employee_id), 'leave_decision', 'Doplňte svoju žiadosť',
                         btrim(p_question), '/leave', 'leave_question:' || p_id || ':' || extract(epoch FROM clock_timestamp()));
END $$;
-- Odpoveď môže obsahovať citlivé údaje: iba žiadateľ, HR a ten, kto o žiadosti rozhoduje.
CREATE OR REPLACE FUNCTION workforce.leave_answer(p_id uuid) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT r.answer FROM workforce.leave_requests r
  WHERE r.id = p_id AND (workforce.is_own_employee(r.employee_id) OR core.has_permission(r.organization_id, 'leave.read.all') OR workforce.can_approve_leave(r.employee_id))
$$;

-- ---------------------------------------------------------------------
-- Kancelária
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION attendance.get_settings(p_org uuid) RETURNS SETOF attendance.settings
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NOT core.is_member(p_org) THEN RAISE EXCEPTION 'Firma neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404'; END IF;
  RETURN NEXT attendance._settings(p_org);
END $$;

CREATE OR REPLACE FUNCTION attendance.save_settings(p_org uuid, p jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE o attendance.settings; n attendance.settings;
BEGIN
  IF NOT core.has_permission(p_org, 'attendance.settings.manage') THEN
    RAISE EXCEPTION 'Nastavenie dochádzkového panela môže meniť vlastník alebo HR.' USING ERRCODE = 'P0403';
  END IF;
  o := attendance._settings(p_org);
  n := jsonb_populate_record(o, p - 'organization_id' - 'photo_confirmed_by' - 'photo_confirmed_at' - 'version' - 'updated_at' - 'updated_by');
  IF n.photo_enabled AND (length(btrim(coalesce(n.photo_purpose, ''))) < 10 OR length(btrim(coalesce(n.photo_legal_basis, ''))) < 10) THEN
    RAISE EXCEPTION 'Pred zapnutím fotografovania napíšte účel a právny základ.' USING ERRCODE = 'P0422';
  END IF;
  IF n.photo_enabled AND (NOT o.photo_enabled OR (n.photo_purpose, n.photo_legal_basis) IS DISTINCT FROM (o.photo_purpose, o.photo_legal_basis)) THEN
    IF NOT coalesce((p ->> 'photo_confirm')::boolean, false) THEN
      RAISE EXCEPTION 'Potvrďte, že firma má fotografovanie právne posúdené a pracovníci boli informovaní.' USING ERRCODE = 'P0422';
    END IF;
    n.photo_confirmed_by := auth.uid(); n.photo_confirmed_at := now();
  END IF;
  UPDATE attendance.settings SET photo_enabled = n.photo_enabled, photo_on_transfer = n.photo_on_transfer, photo_retention_days = n.photo_retention_days,
    photo_purpose = n.photo_purpose, photo_legal_basis = n.photo_legal_basis, photo_confirmed_by = n.photo_confirmed_by, photo_confirmed_at = n.photo_confirmed_at,
    privacy_notice = n.privacy_notice, rounding_minutes = n.rounding_minutes, auto_break_minutes = n.auto_break_minutes, auto_break_after_hours = n.auto_break_after_hours,
    overtime_after_hours = n.overtime_after_hours, max_shift_hours = n.max_shift_hours, roster_scope = n.roster_scope, updated_by = auth.uid(), updated_at = now(), version = version + 1
  WHERE organization_id = p_org;
  -- Skrátenie lehoty platí aj pre už uložené fotografie; predĺženie nie.
  UPDATE attendance.photos SET delete_after = least(delete_after, stored_at + make_interval(days => n.photo_retention_days))
    WHERE organization_id = p_org AND deleted_at IS NULL;
END $$;
CREATE TRIGGER audit_row AFTER UPDATE ON attendance.settings FOR EACH ROW EXECUTE FUNCTION core.audit_row();

-- Tablet: vytvorenie, nový párovací kód, premenovanie, iná stavba, odpojenie.
CREATE OR REPLACE FUNCTION attendance.create_device(p_project uuid, p_name text, p_public text, p_private text, p_code_hash text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_id uuid;
BEGIN
  IF NOT core.has_project_permission(p_project, 'attendance.devices') THEN
    RAISE EXCEPTION 'Na pridanie tabletu na túto stavbu nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  INSERT INTO attendance.devices (organization_id, project_id, name, public_key)
  SELECT p.organization_id, p.id, btrim(p_name), p_public FROM projects.projects p WHERE p.id = p_project RETURNING id INTO v_id;
  INSERT INTO attendance.device_secrets (device_id, private_key, code_hash, code_expires_at) VALUES (v_id, p_private, p_code_hash, now() + interval '15 minutes');
  INSERT INTO attendance.device_status (device_id) VALUES (v_id);
  RETURN v_id;
END $$;
CREATE OR REPLACE FUNCTION attendance.update_device(p_device uuid, p jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE d attendance.devices; v_project uuid := (p ->> 'project_id')::uuid;
BEGIN
  SELECT * INTO d FROM attendance.devices WHERE id = p_device FOR UPDATE;
  IF NOT FOUND OR NOT core.has_project_permission(d.project_id, 'attendance.devices') THEN
    RAISE EXCEPTION 'Tablet neexistuje alebo naň nemáte oprávnenie.' USING ERRCODE = 'P0404';
  END IF;
  IF v_project IS NOT NULL AND v_project <> d.project_id AND (NOT core.has_project_permission(v_project, 'attendance.devices')
      OR NOT EXISTS (SELECT 1 FROM projects.projects WHERE id = v_project AND organization_id = d.organization_id)) THEN
    RAISE EXCEPTION 'Na presun tabletu na túto stavbu nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF p ? 'code_hash' THEN
    -- Nový kód: starý tablet prestane fungovať, až keď sa kód použije.
    UPDATE attendance.device_secrets SET code_hash = p ->> 'code_hash', code_expires_at = now() + interval '15 minutes' WHERE device_id = p_device;
    UPDATE attendance.devices SET is_active = true, revoked_at = NULL WHERE id = p_device AND NOT is_active;
  END IF;
  IF coalesce((p ->> 'revoke')::boolean, false) THEN
    UPDATE attendance.device_secrets SET token_hash = NULL, code_hash = NULL, code_expires_at = NULL WHERE device_id = p_device;
    UPDATE attendance.devices SET is_active = false, revoked_at = now(), paired_at = NULL WHERE id = p_device;
  END IF;
  UPDATE attendance.devices SET name = coalesce(btrim(p ->> 'name'), name), project_id = coalesce(v_project, project_id)
    WHERE id = p_device AND (p ? 'name' OR v_project IS NOT NULL);
END $$;

-- PIN uvidí ten, kto ho vydal, iba raz.
CREATE OR REPLACE FUNCTION attendance.set_pin(p_employee uuid, p_pin text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NOT attendance.can_manage_employee(p_employee) THEN
    RAISE EXCEPTION 'Na vydanie PIN kódu tomuto pracovníkovi nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  INSERT INTO attendance.pins (employee_id, pin_hash, set_by) VALUES (p_employee, extensions.crypt(p_pin, extensions.gen_salt('bf', 8)), auth.uid())
  ON CONFLICT (employee_id) DO UPDATE SET pin_hash = excluded.pin_hash, set_by = excluded.set_by, set_at = now(), failed_count = 0, locked_until = NULL, changed_by_employee = false;
END $$;
CREATE OR REPLACE FUNCTION attendance.pin_status(p_org uuid) RETURNS TABLE (employee_id uuid, set_at timestamptz, locked_until timestamptz, changed_by_employee boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT x.employee_id, x.set_at, CASE WHEN x.locked_until > now() THEN x.locked_until END, x.changed_by_employee
  FROM attendance.pins x JOIN workforce.employees e ON e.id = x.employee_id WHERE e.organization_id = p_org AND attendance.can_manage_employee(e.id)
$$;

-- Oprava smeny. Pôvodná udalosť ostáva uložená ako zneplatnená.
CREATE OR REPLACE FUNCTION attendance.correct(p jsonb) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  a text := p ->> 'action'; e attendance.events; n attendance.events; v_emp uuid; v_project uuid; v_org uuid; v_reason text := btrim(coalesce(p ->> 'reason', ''));
  v_at timestamptz := (p ->> 'occurred_at')::timestamptz; v_from timestamptz; v_tz text;
BEGIN
  IF length(v_reason) < 3 THEN RAISE EXCEPTION 'Napíšte dôvod opravy.' USING ERRCODE = 'P0422'; END IF;
  IF a = 'add' THEN
    v_emp := (p ->> 'employee_id')::uuid; v_project := (p ->> 'project_id')::uuid;
    SELECT organization_id INTO v_org FROM workforce.employees WHERE id = v_emp;
    IF NOT EXISTS (SELECT 1 FROM projects.projects WHERE id = v_project AND organization_id = v_org) THEN
      RAISE EXCEPTION 'Pracovník alebo stavba neexistuje.' USING ERRCODE = 'P0404';
    END IF;
  ELSE
    SELECT * INTO e FROM attendance.events WHERE id = (p ->> 'event_id')::uuid;
    IF NOT FOUND THEN RAISE EXCEPTION 'Záznam neexistuje.' USING ERRCODE = 'P0404'; END IF;
    v_emp := e.employee_id; v_project := e.project_id; v_org := e.organization_id;
  END IF;
  IF NOT core.has_project_permission(v_project, 'attendance.correct') THEN RAISE EXCEPTION 'Na opravu tejto smeny nemáte oprávnenie.' USING ERRCODE = 'P0403'; END IF;
  IF workforce.is_own_employee(v_emp) THEN RAISE EXCEPTION 'Vlastnú dochádzku nemôžete opraviť.' USING ERRCODE = 'P0403'; END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('attendance:' || v_emp, 0));
  IF e.id IS NOT NULL THEN
    SELECT * INTO e FROM attendance.events WHERE id = e.id FOR UPDATE;
    IF e.status = 'void' THEN RAISE EXCEPTION 'Tento záznam už bol opravený. Obnovte stránku.' USING ERRCODE = 'P0409'; END IF;
    IF a = 'confirm' AND e.status <> 'review' THEN RAISE EXCEPTION 'Tento záznam nečaká na kontrolu.' USING ERRCODE = 'P0409'; END IF;
  END IF;
  v_tz := attendance._tz(v_org);
  IF a IN ('add', 'move') THEN
    IF v_at IS NULL OR v_at > now() THEN RAISE EXCEPTION 'Zadajte čas, ktorý už nastal.' USING ERRCODE = 'P0422'; END IF;
    IF v_at < now() - interval '1 year' THEN RAISE EXCEPTION 'Čas je príliš starý.' USING ERRCODE = 'P0422'; END IF;
  END IF;
  IF workforce.is_closed(v_org, (coalesce(e.occurred_at, v_at) AT TIME ZONE v_tz)::date) OR workforce.is_closed(v_org, (coalesce(v_at, e.occurred_at) AT TIME ZONE v_tz)::date) THEN
    RAISE EXCEPTION 'Mesiac dochádzky je uzavretý. Zmeny nie sú možné.' USING ERRCODE = 'P0409';
  END IF;
  IF a IN ('add', 'move') THEN
    n.id := extensions.gen_random_uuid(); n.organization_id := v_org; n.employee_id := v_emp; n.project_id := v_project;
    n.kind := CASE WHEN a = 'move' THEN e.kind ELSE p ->> 'kind' END;
    n.to_project_id := CASE WHEN a = 'move' THEN e.to_project_id WHEN n.kind = 'transfer' THEN (p ->> 'to_project_id')::uuid END;
    INSERT INTO attendance.events (id, organization_id, employee_id, project_id, to_project_id, kind, occurred_at, source, pin_status, created_by)
    VALUES (n.id, n.organization_id, n.employee_id, n.project_id, n.to_project_id, n.kind, v_at, 'correction', 'none', auth.uid());
  ELSIF a NOT IN ('void', 'confirm') THEN
    RAISE EXCEPTION 'Neznámy druh opravy.' USING ERRCODE = 'P0422';
  END IF;
  IF a IN ('void', 'move') THEN UPDATE attendance.events SET status = 'void', issue = NULL WHERE id = e.id;
  ELSIF a = 'confirm' THEN UPDATE attendance.events SET status = 'valid' WHERE id = e.id; END IF;
  INSERT INTO attendance.corrections (organization_id, employee_id, project_id, event_id, replaced_by, action, old_time, new_time, reason, created_by)
  VALUES (v_org, v_emp, v_project, coalesce(e.id, n.id), CASE WHEN a = 'move' THEN n.id END, a, e.occurred_at, CASE WHEN a IN ('add', 'move') THEN v_at END, v_reason, auth.uid());
  v_from := least(e.occurred_at, v_at);
  PERFORM attendance._recompute(v_emp, v_from);
  IF EXISTS (SELECT 1 FROM attendance.shifts WHERE employee_id = v_emp AND issue = 'locked' AND updated_at = now()) THEN
    RAISE EXCEPTION 'Hodiny z tejto smeny sú už schválené. Najprv ich v Dochádzke vráťte na opravu.' USING ERRCODE = 'P0409';
  END IF;
  RETURN coalesce(n.id, e.id);
END $$;

CREATE OR REPLACE FUNCTION attendance.recalculate(p_shift uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE s attendance.shifts;
BEGIN
  SELECT * INTO s FROM attendance.shifts WHERE id = p_shift;
  IF NOT FOUND OR NOT core.has_project_permission(s.current_project_id, 'attendance.correct') THEN
    RAISE EXCEPTION 'Smena neexistuje alebo na ňu nemáte oprávnenie.' USING ERRCODE = 'P0404';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('attendance:' || s.employee_id, 0));
  PERFORM attendance._recompute(s.employee_id, s.first_at);
END $$;

-- Pridelenie na stavbu; doterajšie pridelenia sa ukončia dňom pred začiatkom.
CREATE OR REPLACE FUNCTION attendance._assign(p_org uuid, p_employee uuid, p_project uuid, p_from date, p_to date) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE x attendance.assignments;
BEGIN
  FOR x IN SELECT * FROM attendance.assignments WHERE employee_id = p_employee AND (valid_to IS NULL OR valid_to >= p_from) AND (p_to IS NULL OR valid_from <= p_to) FOR UPDATE LOOP
    IF x.valid_from >= p_from THEN DELETE FROM attendance.assignments WHERE id = x.id;
    ELSE UPDATE attendance.assignments SET valid_to = p_from - 1 WHERE id = x.id; END IF;
    -- Dočasné preloženie: po ňom sa pracovník vráti na pôvodnú stavbu.
    IF p_to IS NOT NULL AND (x.valid_to IS NULL OR x.valid_to > p_to) THEN
      INSERT INTO attendance.assignments (organization_id, employee_id, project_id, valid_from, valid_to, created_by) VALUES (p_org, p_employee, x.project_id, p_to + 1, x.valid_to, auth.uid());
    END IF;
  END LOOP;
  INSERT INTO attendance.assignments (organization_id, employee_id, project_id, valid_from, valid_to, created_by) VALUES (p_org, p_employee, p_project, p_from, p_to, auth.uid());
END $$;

CREATE OR REPLACE FUNCTION attendance.create_transfer(p_employee uuid, p_to uuid, p_from date, p_until date, p_reason text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_org uuid; v_id uuid; v_old uuid; v_direct boolean;
BEGIN
  SELECT e.organization_id INTO v_org FROM workforce.employees e JOIN projects.projects p ON p.id = p_to AND p.organization_id = e.organization_id WHERE e.id = p_employee AND e.is_active;
  IF v_org IS NULL THEN RAISE EXCEPTION 'Pracovník alebo stavba neexistuje.' USING ERRCODE = 'P0404'; END IF;
  v_direct := core.has_project_permission(p_to, 'attendance.approve') AND NOT workforce.is_own_employee(p_employee);
  IF NOT v_direct AND NOT workforce.in_team(p_employee, 'attendance.approve') THEN
    RAISE EXCEPTION 'Na preloženie tohto pracovníka nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  SELECT x.project_id INTO v_old FROM attendance.assignments x WHERE x.employee_id = p_employee AND x.valid_from <= p_from AND (x.valid_to IS NULL OR x.valid_to >= p_from) ORDER BY x.valid_from DESC LIMIT 1;
  IF v_old = p_to THEN RAISE EXCEPTION 'Pracovník je na túto stavbu už pridelený.' USING ERRCODE = 'P0422'; END IF;
  INSERT INTO attendance.transfer_requests (organization_id, employee_id, from_project_id, to_project_id, starts_on, ends_on, reason, status, decided_by, decided_at, created_by)
  VALUES (v_org, p_employee, v_old, p_to, p_from, p_until, nullif(btrim(coalesce(p_reason, '')), ''), CASE WHEN v_direct THEN 'approved' ELSE 'pending' END,
          CASE WHEN v_direct THEN auth.uid() END, CASE WHEN v_direct THEN now() END, auth.uid()) RETURNING id INTO v_id;
  IF v_direct THEN PERFORM attendance._assign(v_org, p_employee, p_to, p_from, p_until);
  ELSE
    PERFORM attendance._notify(v_org, p_to, 'attendance.approve', auth.uid(), 'attendance_transfer', 'Žiadosť o preloženie pracovníka',
      (SELECT first_name || ' ' || last_name FROM workforce.employees WHERE id = p_employee) || ' má prejsť na vašu stavbu od ' || to_char(p_from, 'DD.MM.YYYY') || '.',
      '/attendance/transfers', 'attendance_transfer:' || v_id);
  END IF;
  RETURN v_id;
END $$;
CREATE OR REPLACE FUNCTION attendance.decide_transfer(p_id uuid, p_approve boolean, p_reason text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE t attendance.transfer_requests; v_user uuid;
BEGIN
  SELECT * INTO t FROM attendance.transfer_requests WHERE id = p_id FOR UPDATE;
  IF NOT FOUND OR NOT core.has_project_permission(t.to_project_id, 'attendance.approve') THEN
    RAISE EXCEPTION 'Žiadosť neexistuje alebo o nej nemôžete rozhodnúť.' USING ERRCODE = 'P0404';
  END IF;
  IF workforce.is_own_employee(t.employee_id) THEN RAISE EXCEPTION 'O vlastnej žiadosti nemôžete rozhodnúť.' USING ERRCODE = 'P0403'; END IF;
  IF t.status <> 'pending' THEN RAISE EXCEPTION 'Žiadosť už bola spracovaná.' USING ERRCODE = 'P0409'; END IF;
  IF NOT p_approve AND length(btrim(coalesce(p_reason, ''))) < 3 THEN RAISE EXCEPTION 'Pri zamietnutí uveďte dôvod.' USING ERRCODE = 'P0422'; END IF;
  UPDATE attendance.transfer_requests SET status = CASE WHEN p_approve THEN 'approved' ELSE 'rejected' END, decided_by = auth.uid(), decided_at = now(),
    rejection_reason = CASE WHEN p_approve THEN NULL ELSE btrim(p_reason) END WHERE id = p_id;
  IF p_approve THEN PERFORM attendance._assign(t.organization_id, t.employee_id, t.to_project_id, t.starts_on, t.ends_on); END IF;
  SELECT user_id INTO v_user FROM workforce.employees WHERE id = t.employee_id;
  PERFORM core.inbox_add(t.organization_id, v_user, 'attendance_transfer', CASE WHEN p_approve THEN 'Preloženie schválené' ELSE 'Preloženie zamietnuté' END,
    (SELECT name FROM projects.projects WHERE id = t.to_project_id) || ', od ' || to_char(t.starts_on, 'DD.MM.YYYY') || CASE WHEN p_approve THEN '.' ELSE '. Dôvod: ' || btrim(p_reason) END,
    '/attendance', 'attendance_transfer_done:' || p_id);
END $$;

-- Zobrazenie fotografie: overí oprávnenie a každé zobrazenie zapíše.
CREATE OR REPLACE FUNCTION attendance.open_photo(p_event uuid) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE e attendance.events; f attendance.photos;
BEGIN
  SELECT * INTO e FROM attendance.events WHERE id = p_event;
  IF NOT FOUND OR NOT (core.has_project_permission(e.project_id, 'attendance.photos') OR workforce.is_own_employee(e.employee_id)) THEN
    RAISE EXCEPTION 'Fotografia neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  SELECT * INTO f FROM attendance.photos WHERE event_id = p_event;
  IF NOT FOUND OR f.deleted_at IS NOT NULL OR f.delete_after < now() THEN RAISE EXCEPTION 'Fotografia už bola po uplynutí lehoty zmazaná.' USING ERRCODE = 'P0410'; END IF;
  INSERT INTO attendance.photo_views (organization_id, event_id, viewed_by) VALUES (e.organization_id, p_event, auth.uid());
  RETURN f.storage_key;
END $$;

CREATE OR REPLACE FUNCTION attendance.resolve_sync_issue(p_id uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  UPDATE attendance.sync_issues SET resolved_at = now(), resolved_by = auth.uid()
    WHERE id = p_id AND resolved_at IS NULL AND core.has_project_permission(project_id, 'attendance.correct');
  IF NOT FOUND THEN RAISE EXCEPTION 'Záznam neexistuje alebo už je vybavený.' USING ERRCODE = 'P0404'; END IF;
END $$;

-- Mená bez ostatných údajov zamestnanca, pre toho, kto vidí ich dochádzku.
CREATE OR REPLACE FUNCTION attendance.employee_name(p_employee uuid) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT e.last_name || ' ' || e.first_name FROM workforce.employees e WHERE e.id = p_employee AND core.is_member(e.organization_id)
$$;

-- ---------------------------------------------------------------------
-- Denná úloha
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION attendance.run_daily() RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE s attendance.shifts; n integer := 0;
BEGIN
  FOR s IN SELECT x.* FROM attendance.shifts x WHERE x.ended_at IS NULL AND x.status = 'open' AND x.started_at < now() - interval '8 hours' ORDER BY x.employee_id, x.first_at LOOP
    PERFORM pg_advisory_xact_lock(hashtextextended('attendance:' || s.employee_id, 0));
    PERFORM attendance._recompute(s.employee_id, s.first_at);
  END LOOP;
  FOR s IN SELECT x.* FROM attendance.shifts x WHERE x.status = 'attention' AND x.updated_at > now() - interval '3 days' LOOP
    PERFORM attendance._notify(s.organization_id, s.current_project_id, 'attendance.correct', NULL, 'attendance_issue',
      'Smena na doplnenie: ' || (SELECT first_name || ' ' || last_name FROM workforce.employees WHERE id = s.employee_id),
      to_char(s.work_date, 'DD.MM.YYYY') || ': ' || CASE s.issue WHEN 'missing_out' THEN 'chýba odchod.' WHEN 'missing_in' THEN 'chýba príchod.' ELSE 'smenu treba skontrolovať.' END,
      '/attendance/shifts?attention=1', 'attendance_issue:' || s.id || ':' || coalesce(s.issue, ''));
    n := n + 1;
  END LOOP;
  RETURN n;
END $$;
CREATE OR REPLACE FUNCTION attendance.expired_photos(p_limit integer) RETURNS TABLE (event_id uuid, storage_key text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT f.event_id, f.storage_key FROM attendance.photos f WHERE f.deleted_at IS NULL AND f.delete_after < now() ORDER BY f.delete_after LIMIT p_limit
$$;
CREATE OR REPLACE FUNCTION attendance.photos_deleted(p_events uuid[]) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  UPDATE attendance.photos SET deleted_at = now(), storage_key = NULL WHERE event_id = ANY (p_events);
  UPDATE attendance.events SET photo_status = 'deleted' WHERE id = ANY (p_events);
END $$;

-- ---------------------------------------------------------------------
-- RLS a práva
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION attendance.can_see(p_employee uuid, p_projects uuid[]) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT workforce.is_own_employee(p_employee) OR EXISTS (SELECT 1 FROM unnest(p_projects) x WHERE core.has_project_permission(x, 'attendance.read'))
$$;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['settings', 'devices', 'device_secrets', 'device_status', 'pins', 'assignments', 'transfer_requests', 'events', 'corrections', 'shifts',
                           'shift_entries', 'photos', 'photo_views', 'sync_issues'] LOOP
    EXECUTE format('ALTER TABLE attendance.%I ENABLE ROW LEVEL SECURITY', t);
  END LOOP;
END $$;
CREATE POLICY devices_select ON attendance.devices FOR SELECT USING (core.has_project_permission(project_id, 'attendance.read'));
CREATE POLICY device_status_select ON attendance.device_status FOR SELECT USING (EXISTS (SELECT 1 FROM attendance.devices d WHERE d.id = device_id));
CREATE POLICY assignments_select ON attendance.assignments FOR SELECT USING (attendance.can_see(employee_id, ARRAY[project_id]));
CREATE POLICY transfers_select ON attendance.transfer_requests FOR SELECT USING (attendance.can_see(employee_id, ARRAY[to_project_id, from_project_id]));
CREATE POLICY events_select ON attendance.events FOR SELECT USING (attendance.can_see(employee_id, ARRAY[project_id, to_project_id]));
CREATE POLICY corrections_select ON attendance.corrections FOR SELECT USING (attendance.can_see(employee_id, ARRAY[project_id]));
CREATE POLICY shifts_select ON attendance.shifts FOR SELECT USING (attendance.can_see(employee_id, project_ids));
CREATE POLICY shift_entries_select ON attendance.shift_entries FOR SELECT USING (EXISTS (SELECT 1 FROM attendance.shifts s WHERE s.id = shift_id));
CREATE POLICY photo_views_select ON attendance.photo_views FOR SELECT USING (core.has_permission(organization_id, 'attendance.photos.all'));
CREATE POLICY sync_issues_select ON attendance.sync_issues FOR SELECT USING (core.has_project_permission(project_id, 'attendance.correct'));

REVOKE ALL ON ALL TABLES IN SCHEMA attendance FROM anon, authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA attendance FROM PUBLIC, anon, authenticated;
GRANT USAGE ON SCHEMA attendance TO authenticated, service_role;
GRANT SELECT ON attendance.devices, attendance.device_status, attendance.assignments, attendance.transfer_requests, attendance.events, attendance.corrections,
  attendance.shifts, attendance.shift_entries, attendance.photo_views, attendance.sync_issues TO authenticated;
GRANT EXECUTE ON FUNCTION attendance.can_see(uuid, uuid[]), attendance.can_manage_employee(uuid), attendance.get_settings(uuid), attendance.save_settings(uuid, jsonb),
  attendance.create_device(uuid, text, text, text, text), attendance.update_device(uuid, jsonb), attendance.set_pin(uuid, text), attendance.pin_status(uuid),
  attendance.correct(jsonb), attendance.recalculate(uuid), attendance.create_transfer(uuid, uuid, date, date, text), attendance.decide_transfer(uuid, boolean, text),
  attendance.open_photo(uuid), attendance.resolve_sync_issue(uuid), attendance.employee_name(uuid) TO authenticated;
GRANT EXECUTE ON FUNCTION attendance.panel_pair(text, text), attendance.panel_state(text, integer), attendance.panel_key(text), attendance.panel_event(text, jsonb),
  attendance.panel_photo_key(text, uuid), attendance.panel_photo_done(text, uuid, integer), attendance.panel_my(text, uuid, text, date),
  attendance.panel_action(text, uuid, text, jsonb), attendance.run_daily(), attendance.expired_photos(integer), attendance.photos_deleted(uuid[]) TO service_role;

GRANT SELECT (question, question_at, answered_at) ON workforce.leave_requests TO authenticated;
REVOKE ALL ON FUNCTION workforce._answer_leave(uuid, text), workforce.answer_leave(uuid, text), workforce.ask_leave(uuid, text), workforce.leave_answer(uuid) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION workforce.answer_leave(uuid, text), workforce.ask_leave(uuid, text), workforce.leave_answer(uuid) TO authenticated;

INSERT INTO core.schema_version (version) VALUES ('20261219003900') ON CONFLICT DO NOTHING;
