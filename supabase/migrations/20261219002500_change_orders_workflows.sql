-- =====================================================================
-- Etapa 26: nastaviteľné schvaľovacie postupy a zmenové listy (dodatky k zmluve).
--
-- Zmenový list: návrh (položky naviac / menej práce, predĺženie termínu) -> na schválenie -> schválený;
-- zamietnutie v ktoromkoľvek kroku vráti návrh s dôvodom; storno iba pred schválením.
--  * firma si nastaví postupy: od akej sumy (absolútna hodnota zmeny bez DPH) platí ktorý postup a ktoré roly
--    schvaľujú v akom poradí (napr. do 5 000 € stavbyvedúci, nad 5 000 € stavbyvedúci -> projektový manažér -> vlastník),
--  * pri odoslaní sa postup "zmrazí" do krokov dokladu; neskoršia zmena nastavenia rozpracované doklady neovplyvní,
--  * krok schvaľuje iba používateľ s rolou kroku (alebo vlastník) a s oprávnením schvaľovať zmeny na stavbe,
--  * kto zmenu odoslal, ju neschvaľuje; jeden človek schváli v jednom kole najviac jeden krok (princíp štyroch očí),
--  * schválený zmenový list je uzamknutý; opravuje sa novým (napr. záporným) zmenovým listom,
--  * aktuálna hodnota zmluvy = pôvodná hodnota + schválené zmeny (pôvodná hodnota stavby sa nemení).
-- =====================================================================

CREATE SCHEMA changes;
CREATE SCHEMA workflow;

CREATE TYPE changes.co_status AS ENUM ('draft', 'submitted', 'approved', 'cancelled');
CREATE TYPE workflow.step_status AS ENUM ('waiting', 'pending', 'approved', 'rejected', 'cancelled');

-- ---------------------------------------------------------------------
-- Oprávnenia
-- ---------------------------------------------------------------------
INSERT INTO core.permissions (code, module, description, is_sensitive) VALUES
  ('change.read.assigned',    'changes', 'Vidieť zmenové listy pridelených stavieb', true),
  ('change.read.all',         'changes', 'Vidieť zmenové listy všetkých stavieb', true),
  ('change.write.assigned',   'changes', 'Zadávať zmenové listy pridelených stavieb', false),
  ('change.write.all',        'changes', 'Zadávať zmenové listy všetkých stavieb', false),
  ('change.approve.assigned', 'changes', 'Schvaľovať zmenové listy pridelených stavieb (podľa postupu)', true),
  ('change.approve.all',      'changes', 'Schvaľovať zmenové listy všetkých stavieb (podľa postupu)', true),
  ('workflow.manage',         'changes', 'Nastavovať schvaľovacie postupy firmy', true);

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, p.code FROM core.roles r CROSS JOIN core.permissions p
WHERE r.code = 'owner' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, x.code
FROM core.roles r
JOIN (VALUES
  ('project_manager', 'change.read.assigned'), ('project_manager', 'change.write.assigned'), ('project_manager', 'change.approve.assigned'),
  ('site_manager', 'change.read.assigned'), ('site_manager', 'change.write.assigned'), ('site_manager', 'change.approve.assigned'),
  ('accountant', 'change.read.all'), ('accountant', 'change.approve.all')
) AS x (role_code, code) ON x.role_code = r.code AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- Nastavenie postupov
-- ---------------------------------------------------------------------
CREATE TABLE workflow.workflows (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  entity_type text NOT NULL DEFAULT 'change_order' CHECK (entity_type IN ('change_order')),
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 100),
  min_amount numeric(14,2) NOT NULL DEFAULT 0 CHECK (min_amount >= 0 AND min_amount <= 1000000000),
  is_active boolean NOT NULL DEFAULT true,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  UNIQUE (organization_id, id)
);
-- Pre jednu sumu "od" môže platiť iba jeden aktívny postup.
CREATE UNIQUE INDEX workflows_active_uq ON workflow.workflows (organization_id, entity_type, min_amount) WHERE is_active;

CREATE TABLE workflow.workflow_steps (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  workflow_id uuid NOT NULL,
  position integer NOT NULL CHECK (position BETWEEN 1 AND 10),
  role_code text NOT NULL CHECK (role_code ~ '^[a-z_]{2,50}$'),
  label text NOT NULL CHECK (length(btrim(label)) BETWEEN 2 AND 100),
  FOREIGN KEY (organization_id, workflow_id) REFERENCES workflow.workflows (organization_id, id) ON DELETE CASCADE,
  UNIQUE (workflow_id, position)
);

-- ---------------------------------------------------------------------
-- Zmenové listy
-- ---------------------------------------------------------------------
CREATE TABLE changes.change_orders (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  number integer NOT NULL DEFAULT 0,
  title text NOT NULL CHECK (length(btrim(title)) BETWEEN 2 AND 200),
  reason text NOT NULL DEFAULT 'client_request'
    CHECK (reason IN ('client_request', 'design_change', 'unforeseen_conditions', 'contractor_error', 'legislation', 'other')),
  description text CHECK (description IS NULL OR length(description) <= 4000),
  client_reference text CHECK (client_reference IS NULL OR length(client_reference) <= 100),
  days_extension integer NOT NULL DEFAULT 0 CHECK (days_extension BETWEEN -3650 AND 3650),
  status changes.co_status NOT NULL DEFAULT 'draft',
  currency char(3) NOT NULL DEFAULT 'EUR' CHECK (currency ~ '^[A-Z]{3}$'),
  total_net numeric(14,2) NOT NULL DEFAULT 0,
  round integer NOT NULL DEFAULT 0 CHECK (round >= 0),
  workflow_name text,
  submitted_at timestamptz,
  submitted_by uuid REFERENCES core.users (id),
  approved_at timestamptz,
  rejection_reason text CHECK (rejection_reason IS NULL OR length(rejection_reason) <= 500),
  cancelled_at timestamptz,
  cancel_reason text CHECK (cancel_reason IS NULL OR length(cancel_reason) <= 500),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  UNIQUE (organization_id, id),
  UNIQUE (project_id, number),
  CHECK ((status = 'approved') = (approved_at IS NOT NULL)),
  CHECK ((status = 'cancelled') = (cancelled_at IS NOT NULL))
);
CREATE INDEX change_orders_project_idx ON changes.change_orders (project_id, number);

CREATE TABLE changes.change_order_lines (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  change_order_id uuid NOT NULL REFERENCES changes.change_orders (id) ON DELETE CASCADE,
  position integer NOT NULL DEFAULT 0 CHECK (position >= 0),
  description text NOT NULL CHECK (length(btrim(description)) BETWEEN 1 AND 500),
  unit text NOT NULL CHECK (length(btrim(unit)) BETWEEN 1 AND 20),
  -- Záporné množstvo = menej práce (odpočet).
  quantity numeric(14,4) NOT NULL CHECK (quantity <> 0),
  unit_price numeric(14,4) NOT NULL CHECK (unit_price >= 0),
  net_amount numeric(14,2) GENERATED ALWAYS AS (round(quantity * unit_price, 2)) STORED,
  -- Kód položky z nahraného rozpočtu (kódy zostávajú také, aké sú v rozpočte).
  budget_code text CHECK (budget_code IS NULL OR budget_code ~ '^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$'),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id)
);
CREATE INDEX change_order_lines_co_idx ON changes.change_order_lines (change_order_id, position);

-- Kroky schvaľovania konkrétneho dokladu (zmrazené pri odoslaní).
CREATE TABLE workflow.steps (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  project_id uuid NOT NULL,
  entity_type text NOT NULL CHECK (entity_type IN ('change_order')),
  entity_id uuid NOT NULL,
  round integer NOT NULL CHECK (round >= 1),
  position integer NOT NULL CHECK (position >= 1),
  role_code text,                       -- NULL = ktokoľvek s oprávnením schvaľovať (firma nemá nastavený postup)
  label text NOT NULL,
  status workflow.step_status NOT NULL,
  decided_by uuid REFERENCES core.users (id),
  decided_at timestamptz,
  comment text CHECK (comment IS NULL OR length(comment) <= 500),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (entity_type, entity_id, round, position),
  CHECK ((status IN ('approved', 'rejected')) = (decided_by IS NOT NULL AND decided_at IS NOT NULL))
);
CREATE INDEX steps_pending_idx ON workflow.steps (organization_id, status) WHERE status = 'pending';
CREATE INDEX steps_entity_idx ON workflow.steps (entity_id, round, position);

-- ---------------------------------------------------------------------
-- Spúšťače
-- ---------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['workflow.workflows', 'changes.change_orders', 'changes.change_order_lines'] LOOP
    EXECUTE format('CREATE TRIGGER stamp_creator BEFORE INSERT ON %s FOR EACH ROW EXECUTE FUNCTION core.stamp_creator()', t);
    EXECUTE format('CREATE TRIGGER touch_row BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
    EXECUTE format('CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.audit_row()', t);
  END LOOP;
END $$;
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON workflow.workflow_steps FOR EACH ROW EXECUTE FUNCTION core.audit_row();
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE ON workflow.steps FOR EACH ROW EXECUTE FUNCTION core.audit_row();

CREATE OR REPLACE FUNCTION changes.flow_on() RETURNS boolean
LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT coalesce(current_setting('app.co_flow', true), '') = 'on'
$$;

CREATE OR REPLACE FUNCTION changes.recalc(p_co uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v numeric(14,2);
BEGIN
  SELECT coalesce(sum(net_amount), 0) INTO v FROM changes.change_order_lines WHERE change_order_id = p_co;
  PERFORM set_config('app.co_flow', 'on', true);
  UPDATE changes.change_orders SET total_net = v WHERE id = p_co AND total_net IS DISTINCT FROM v;
  PERFORM set_config('app.co_flow', '', true);
END $$;

CREATE OR REPLACE FUNCTION changes.guard_co() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.status <> 'draft' OR OLD.round > 0 THEN
      RAISE EXCEPTION 'Zmazať možno iba návrh, ktorý ešte nebol odoslaný. Inak zmenový list stornujte.' USING ERRCODE = 'P0409';
    END IF;
    RETURN OLD;
  END IF;
  IF TG_OP = 'INSERT' THEN
    NEW.status := 'draft'; NEW.total_net := 0; NEW.round := 0; NEW.workflow_name := NULL;
    NEW.submitted_at := NULL; NEW.submitted_by := NULL; NEW.approved_at := NULL; NEW.rejection_reason := NULL;
    NEW.cancelled_at := NULL; NEW.cancel_reason := NULL;
    SELECT p.currency INTO NEW.currency FROM projects.projects p WHERE p.id = NEW.project_id;
    -- Poradové číslo v rámci stavby (ZL-01, ZL-02 …); súbežné vloženia serializuje zámok stavby.
    PERFORM 1 FROM projects.projects p WHERE p.id = NEW.project_id FOR UPDATE;
    SELECT coalesce(max(c.number), 0) + 1 INTO NEW.number FROM changes.change_orders c WHERE c.project_id = NEW.project_id;
    RETURN NEW;
  END IF;
  IF NOT changes.flow_on() THEN
    IF OLD.status <> 'draft' THEN
      RAISE EXCEPTION 'Odoslaný, schválený alebo stornovaný zmenový list je uzamknutý.' USING ERRCODE = 'P0409';
    END IF;
    IF (NEW.status, NEW.number, NEW.total_net, NEW.round, NEW.submitted_at, NEW.approved_at, NEW.cancelled_at, NEW.project_id,
        NEW.currency, NEW.rejection_reason, NEW.workflow_name)
       IS DISTINCT FROM
       (OLD.status, OLD.number, OLD.total_net, OLD.round, OLD.submitted_at, OLD.approved_at, OLD.cancelled_at, OLD.project_id,
        OLD.currency, OLD.rejection_reason, OLD.workflow_name) THEN
      RAISE EXCEPTION 'Stav, číslo a suma zmenového listu sa menia iba schvaľovacím postupom.' USING ERRCODE = 'P0403';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_co BEFORE INSERT OR UPDATE OR DELETE ON changes.change_orders
  FOR EACH ROW EXECUTE FUNCTION changes.guard_co();

CREATE OR REPLACE FUNCTION changes.guard_line() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE co changes.change_orders;
BEGIN
  SELECT * INTO co FROM changes.change_orders WHERE id = coalesce(NEW.change_order_id, OLD.change_order_id);
  IF TG_OP = 'INSERT' THEN
    NEW.organization_id := co.organization_id;
  END IF;
  IF TG_OP = 'UPDATE' AND NEW.change_order_id <> OLD.change_order_id THEN
    RAISE EXCEPTION 'Položku nemožno presunúť do iného zmenového listu.' USING ERRCODE = 'P0422';
  END IF;
  -- Pri mazaní celého návrhu (kaskáda) už hlavička neexistuje.
  IF co.id IS NOT NULL AND co.status <> 'draft' AND NOT changes.flow_on() THEN
    RAISE EXCEPTION 'Položky možno meniť iba v návrhu zmenového listu.' USING ERRCODE = 'P0409';
  END IF;
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;
CREATE TRIGGER guard_line BEFORE INSERT OR UPDATE OR DELETE ON changes.change_order_lines
  FOR EACH ROW EXECUTE FUNCTION changes.guard_line();

CREATE OR REPLACE FUNCTION changes.after_line() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM changes.change_orders WHERE id = coalesce(NEW.change_order_id, OLD.change_order_id)) THEN
    PERFORM changes.recalc(coalesce(NEW.change_order_id, OLD.change_order_id));
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER after_line AFTER INSERT OR UPDATE OF quantity, unit_price OR DELETE ON changes.change_order_lines
  FOR EACH ROW EXECUTE FUNCTION changes.after_line();

-- Rola kroku musí existovať (systémová alebo vlastná rola firmy).
CREATE OR REPLACE FUNCTION workflow.guard_step_role() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM core.roles r WHERE r.code = NEW.role_code
                 AND (r.organization_id IS NULL OR r.organization_id = NEW.organization_id)) THEN
    RAISE EXCEPTION 'Rola „%“ neexistuje.', NEW.role_code USING ERRCODE = 'P0422';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_role BEFORE INSERT OR UPDATE ON workflow.workflow_steps FOR EACH ROW EXECUTE FUNCTION workflow.guard_step_role();

-- ---------------------------------------------------------------------
-- Nastavenie postupov (iba cez funkciu, aby sa postup a jeho kroky uložili naraz)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION workflow.save_workflow(p_org uuid, p_id uuid, p_entity text, p_name text, p_min_amount numeric,
                                                  p_steps jsonb, p_version integer) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE w workflow.workflows; v_id uuid; s jsonb; i integer := 0;
BEGIN
  IF NOT core.has_permission(p_org, 'workflow.manage') THEN
    RAISE EXCEPTION 'Schvaľovacie postupy môže nastavovať iba správca firmy.' USING ERRCODE = 'P0403';
  END IF;
  IF p_steps IS NULL OR jsonb_typeof(p_steps) <> 'array' OR jsonb_array_length(p_steps) NOT BETWEEN 1 AND 10 THEN
    RAISE EXCEPTION 'Postup musí mať 1 až 10 krokov.' USING ERRCODE = 'P0422';
  END IF;
  IF p_id IS NULL THEN
    INSERT INTO workflow.workflows (organization_id, entity_type, name, min_amount)
    VALUES (p_org, coalesce(p_entity, 'change_order'), btrim(p_name), coalesce(p_min_amount, 0)) RETURNING id INTO v_id;
  ELSE
    SELECT * INTO w FROM workflow.workflows WHERE id = p_id AND organization_id = p_org FOR UPDATE;
    IF w.id IS NULL THEN
      RAISE EXCEPTION 'Postup neexistuje.' USING ERRCODE = 'P0404';
    END IF;
    IF p_version IS NOT NULL AND w.version <> p_version THEN
      RAISE EXCEPTION 'Postup medzitým zmenil iný používateľ. Načítajte ho znova.' USING ERRCODE = 'P0409';
    END IF;
    UPDATE workflow.workflows SET name = btrim(p_name), min_amount = coalesce(p_min_amount, 0) WHERE id = p_id;
    DELETE FROM workflow.workflow_steps WHERE workflow_id = p_id;
    v_id := p_id;
  END IF;
  FOR s IN SELECT * FROM jsonb_array_elements(p_steps) LOOP
    i := i + 1;
    INSERT INTO workflow.workflow_steps (organization_id, workflow_id, position, role_code, label)
    VALUES (p_org, v_id, i, s ->> 'role_code',
            coalesce(nullif(btrim(s ->> 'label'), ''), (SELECT r.name FROM core.roles r WHERE r.code = s ->> 'role_code'
                                                         AND (r.organization_id IS NULL OR r.organization_id = p_org) LIMIT 1),
                     s ->> 'role_code'));
  END LOOP;
  RETURN v_id;
END $$;

CREATE OR REPLACE FUNCTION workflow.set_active(p_id uuid, p_active boolean) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE w workflow.workflows;
BEGIN
  SELECT * INTO w FROM workflow.workflows WHERE id = p_id;
  IF w.id IS NULL OR NOT core.has_permission(w.organization_id, 'workflow.manage') THEN
    RAISE EXCEPTION 'Postup neexistuje alebo ho nemôžete meniť.' USING ERRCODE = 'P0404';
  END IF;
  UPDATE workflow.workflows SET is_active = p_active WHERE id = p_id;
END $$;

-- ---------------------------------------------------------------------
-- Schvaľovanie
-- ---------------------------------------------------------------------
-- Používatelia, ktorí môžu rozhodnúť krok (na upozornenia): rola kroku alebo vlastník,
-- s oprávnením schvaľovať zmeny v celej firme alebo na pridelenej stavbe.
CREATE OR REPLACE FUNCTION workflow.candidates(p_org uuid, p_project uuid, p_role text) RETURNS SETOF uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT DISTINCT ur.user_id
  FROM core.user_roles ur
  JOIN core.roles r ON r.id = ur.role_id
  JOIN core.role_permissions rp ON rp.role_id = ur.role_id
  WHERE ur.organization_id = p_org AND ur.status = 'active' AND ur.record_status = 'active'
    AND (p_role IS NULL OR r.code = p_role OR r.code = 'owner')
    AND (rp.permission_code = 'change.approve.all'
         OR (rp.permission_code = 'change.approve.assigned' AND EXISTS (
               SELECT 1 FROM core.user_project_assignments a WHERE a.project_id = p_project AND a.user_id = ur.user_id
                 AND a.record_status = 'active' AND (a.valid_until IS NULL OR a.valid_until >= current_date))))
$$;

CREATE OR REPLACE FUNCTION workflow.can_decide(p_step uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (
    SELECT 1 FROM workflow.steps s
    JOIN changes.change_orders c ON c.id = s.entity_id AND s.entity_type = 'change_order'
    WHERE s.id = p_step AND s.status = 'pending' AND c.status = 'submitted' AND s.round = c.round
      AND core.has_project_permission(s.project_id, 'change.approve')
      AND (s.role_code IS NULL OR EXISTS (
            SELECT 1 FROM core.user_roles ur JOIN core.roles r ON r.id = ur.role_id
            WHERE ur.organization_id = s.organization_id AND ur.user_id = auth.uid() AND ur.status = 'active'
              AND ur.record_status = 'active' AND r.code IN (s.role_code, 'owner')))
      AND c.submitted_by IS DISTINCT FROM auth.uid()
      AND NOT EXISTS (SELECT 1 FROM workflow.steps o WHERE o.entity_id = s.entity_id AND o.round = s.round
                        AND o.decided_by = auth.uid()))
$$;

CREATE OR REPLACE FUNCTION changes._lock(p_id uuid, p_version integer) RETURNS changes.change_orders
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE co changes.change_orders;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  SELECT * INTO co FROM changes.change_orders WHERE id = p_id FOR UPDATE;
  IF co.id IS NULL OR NOT core.has_project_permission(co.project_id, 'change.read') THEN
    RAISE EXCEPTION 'Zmenový list neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF p_version IS NOT NULL AND co.version <> p_version THEN
    RAISE EXCEPTION 'Zmenový list medzitým zmenil iný používateľ. Načítajte ho znova.' USING ERRCODE = 'P0409';
  END IF;
  RETURN co;
END $$;

CREATE OR REPLACE FUNCTION changes._label(co changes.change_orders) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT 'ZL-' || lpad(co.number::text, 2, '0') || ' ' || co.title || ' (' || p.project_number || ')'
  FROM projects.projects p WHERE p.id = co.project_id
$$;

CREATE OR REPLACE FUNCTION changes._notify_step(co changes.change_orders, p_position integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE s workflow.steps; u uuid;
BEGIN
  SELECT * INTO s FROM workflow.steps WHERE entity_id = co.id AND round = co.round AND position = p_position;
  FOR u IN SELECT * FROM workflow.candidates(co.organization_id, co.project_id, s.role_code) LOOP
    IF u IS DISTINCT FROM co.submitted_by AND NOT EXISTS (
         SELECT 1 FROM workflow.steps o WHERE o.entity_id = co.id AND o.round = co.round AND o.decided_by = u) THEN
      PERFORM core.enqueue_email(co.organization_id, u, 'approval_request', 'Na schválenie: ' || changes._label(co),
        'Zmenový list čaká na vaše schválenie (krok ' || s.position || ': ' || s.label || '). Zmena bez DPH: '
        || to_char(co.total_net, 'FM999G999G990D00') || ' ' || co.currency
        || CASE WHEN co.days_extension <> 0 THEN ', termín ' || to_char(co.days_extension, 'SG9999') || ' dní' ELSE '' END || '.',
        '/projects/' || co.project_id || '/changes/' || co.id, 'co-step-' || s.id || '-' || u);
    END IF;
  END LOOP;
END $$;

CREATE OR REPLACE FUNCTION changes.submit(p_id uuid, p_version integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE co changes.change_orders := changes._lock(p_id, p_version); w workflow.workflows; v_round integer;
BEGIN
  IF NOT core.has_project_permission(co.project_id, 'change.write') THEN
    RAISE EXCEPTION 'Na zadávanie zmenových listov tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF co.status <> 'draft' THEN
    RAISE EXCEPTION 'Odoslať možno iba návrh zmenového listu.' USING ERRCODE = 'P0409';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM changes.change_order_lines WHERE change_order_id = p_id) AND co.days_extension = 0 THEN
    RAISE EXCEPTION 'Zmenový list nemá položky ani zmenu termínu.' USING ERRCODE = 'P0422';
  END IF;
  -- Platí aktívny postup s najvyššou hranicou, ktorú zmena dosahuje.
  SELECT * INTO w FROM workflow.workflows
   WHERE organization_id = co.organization_id AND entity_type = 'change_order' AND is_active AND min_amount <= abs(co.total_net)
   ORDER BY min_amount DESC LIMIT 1;
  v_round := co.round + 1;
  IF w.id IS NULL THEN
    INSERT INTO workflow.steps (organization_id, project_id, entity_type, entity_id, round, position, role_code, label, status)
    VALUES (co.organization_id, co.project_id, 'change_order', co.id, v_round, 1, NULL, 'Schválenie', 'pending');
  ELSE
    INSERT INTO workflow.steps (organization_id, project_id, entity_type, entity_id, round, position, role_code, label, status)
    SELECT co.organization_id, co.project_id, 'change_order', co.id, v_round, ws.position, ws.role_code, ws.label,
           CASE WHEN ws.position = 1 THEN 'pending' ELSE 'waiting' END::workflow.step_status
    FROM workflow.workflow_steps ws WHERE ws.workflow_id = w.id ORDER BY ws.position;
  END IF;
  PERFORM set_config('app.co_flow', 'on', true);
  UPDATE changes.change_orders SET status = 'submitted', round = v_round, submitted_at = now(), submitted_by = auth.uid(),
         rejection_reason = NULL, workflow_name = coalesce(w.name, 'Bez nastaveného postupu')
   WHERE id = p_id RETURNING * INTO co;
  PERFORM set_config('app.co_flow', '', true);
  PERFORM changes._notify_step(co, 1);
END $$;

CREATE OR REPLACE FUNCTION changes.decide(p_id uuid, p_approve boolean, p_comment text, p_version integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE co changes.change_orders := changes._lock(p_id, p_version); s workflow.steps; v_next integer;
BEGIN
  IF co.status <> 'submitted' THEN
    RAISE EXCEPTION 'Zmenový list nečaká na schválenie.' USING ERRCODE = 'P0409';
  END IF;
  SELECT * INTO s FROM workflow.steps WHERE entity_id = co.id AND round = co.round AND status = 'pending' FOR UPDATE;
  IF NOT core.has_project_permission(co.project_id, 'change.approve') THEN
    RAISE EXCEPTION 'Na schvaľovanie zmenových listov tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF co.submitted_by = auth.uid() THEN
    RAISE EXCEPTION 'Zmenový list, ktorý ste odoslali, nemôžete sami schváliť ani zamietnuť.' USING ERRCODE = 'P0403';
  END IF;
  IF EXISTS (SELECT 1 FROM workflow.steps o WHERE o.entity_id = co.id AND o.round = co.round AND o.decided_by = auth.uid()) THEN
    RAISE EXCEPTION 'V tomto kole ste už jeden krok schválili. Ďalší krok musí schváliť iná osoba.' USING ERRCODE = 'P0403';
  END IF;
  IF NOT workflow.can_decide(s.id) THEN
    RAISE EXCEPTION 'Aktuálny krok „%“ schvaľuje iná rola.', s.label USING ERRCODE = 'P0403';
  END IF;
  IF NOT p_approve THEN
    IF p_comment IS NULL OR length(btrim(p_comment)) < 3 THEN
      RAISE EXCEPTION 'Pri zamietnutí uveďte dôvod.' USING ERRCODE = 'P0422';
    END IF;
    UPDATE workflow.steps SET status = 'rejected', decided_by = auth.uid(), decided_at = now(), comment = btrim(p_comment) WHERE id = s.id;
    UPDATE workflow.steps SET status = 'cancelled' WHERE entity_id = co.id AND round = co.round AND status = 'waiting';
    PERFORM set_config('app.co_flow', 'on', true);
    UPDATE changes.change_orders SET status = 'draft', rejection_reason = btrim(p_comment) WHERE id = p_id;
    PERFORM set_config('app.co_flow', '', true);
    PERFORM core.enqueue_email(co.organization_id, co.submitted_by, 'approval_decision', 'Zamietnuté: ' || changes._label(co),
      'Zmenový list bol zamietnutý v kroku „' || s.label || '“. Dôvod: ' || btrim(p_comment),
      '/projects/' || co.project_id || '/changes/' || co.id, 'co-dec-' || s.id);
    RETURN;
  END IF;
  UPDATE workflow.steps SET status = 'approved', decided_by = auth.uid(), decided_at = now(), comment = nullif(btrim(coalesce(p_comment, '')), '')
   WHERE id = s.id;
  SELECT min(position) INTO v_next FROM workflow.steps WHERE entity_id = co.id AND round = co.round AND status = 'waiting';
  IF v_next IS NOT NULL THEN
    UPDATE workflow.steps SET status = 'pending' WHERE entity_id = co.id AND round = co.round AND position = v_next;
    PERFORM changes._notify_step(co, v_next);
    RETURN;
  END IF;
  PERFORM set_config('app.co_flow', 'on', true);
  UPDATE changes.change_orders SET status = 'approved', approved_at = now() WHERE id = p_id;
  PERFORM set_config('app.co_flow', '', true);
  PERFORM core.enqueue_email(co.organization_id, co.submitted_by, 'approval_decision', 'Schválené: ' || changes._label(co),
    'Zmenový list bol schválený vo všetkých krokoch.', '/projects/' || co.project_id || '/changes/' || co.id, 'co-dec-' || s.id);
END $$;

CREATE OR REPLACE FUNCTION changes.cancel(p_id uuid, p_reason text, p_version integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE co changes.change_orders := changes._lock(p_id, p_version);
BEGIN
  IF NOT core.has_project_permission(co.project_id, 'change.write') THEN
    RAISE EXCEPTION 'Na úpravu zmenových listov tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF co.status = 'approved' THEN
    RAISE EXCEPTION 'Schválený zmenový list nemožno stornovať. Opravu urobte novým zmenovým listom.' USING ERRCODE = 'P0409';
  END IF;
  IF co.status = 'cancelled' THEN
    RAISE EXCEPTION 'Zmenový list je už stornovaný.' USING ERRCODE = 'P0409';
  END IF;
  IF p_reason IS NULL OR length(btrim(p_reason)) < 3 THEN
    RAISE EXCEPTION 'Uveďte dôvod storna.' USING ERRCODE = 'P0422';
  END IF;
  UPDATE workflow.steps SET status = 'cancelled' WHERE entity_id = co.id AND round = co.round AND status IN ('pending', 'waiting');
  PERFORM set_config('app.co_flow', 'on', true);
  UPDATE changes.change_orders SET status = 'cancelled', cancelled_at = now(), cancel_reason = btrim(p_reason) WHERE id = p_id;
  PERFORM set_config('app.co_flow', '', true);
END $$;

-- Súhrn zmien stavby. Pôvodnú hodnotu zmluvy vidí iba ten, kto smie vidieť controlling.
CREATE OR REPLACE FUNCTION changes.project_summary(p_project uuid)
RETURNS TABLE (contract_value numeric, approved_net numeric, pending_net numeric, approved_count integer, pending_count integer,
               draft_count integer, approved_days integer, current_value numeric, original_end date, revised_end date, currency text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT CASE WHEN core.has_project_permission(p.id, 'controlling.read') THEN p.contract_value END,
         coalesce(sum(c.total_net) FILTER (WHERE c.status = 'approved'), 0),
         coalesce(sum(c.total_net) FILTER (WHERE c.status = 'submitted'), 0),
         (count(*) FILTER (WHERE c.status = 'approved'))::int,
         (count(*) FILTER (WHERE c.status = 'submitted'))::int,
         (count(*) FILTER (WHERE c.status = 'draft'))::int,
         coalesce(sum(c.days_extension) FILTER (WHERE c.status = 'approved'), 0)::int,
         CASE WHEN core.has_project_permission(p.id, 'controlling.read') AND p.contract_value IS NOT NULL
              THEN p.contract_value + coalesce(sum(c.total_net) FILTER (WHERE c.status = 'approved'), 0) END,
         p.end_date,
         p.end_date + coalesce(sum(c.days_extension) FILTER (WHERE c.status = 'approved'), 0)::int,
         p.currency::text
  FROM projects.projects p
  LEFT JOIN changes.change_orders c ON c.project_id = p.id
  WHERE p.id = p_project AND core.has_project_permission(p.id, 'change.read')
  GROUP BY p.id
$$;

-- Moje schvaľovania: kroky, ktoré môžem rozhodnúť teraz.
CREATE OR REPLACE FUNCTION workflow.my_pending(p_org uuid)
RETURNS TABLE (step_id uuid, entity_type text, entity_id uuid, project_id uuid, project_number text, project_name text,
               number integer, title text, total_net numeric, currency text, days_extension integer, step_label text,
               step_position integer, steps_total integer, submitted_at timestamptz, submitted_by_name text, version integer)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT s.id, s.entity_type, c.id, p.id, p.project_number, p.name, c.number, c.title, c.total_net, c.currency::text, c.days_extension,
         s.label, s.position,
         (SELECT count(*)::int FROM workflow.steps x WHERE x.entity_id = c.id AND x.round = c.round),
         c.submitted_at, u.full_name, c.version
  FROM workflow.steps s
  JOIN changes.change_orders c ON c.id = s.entity_id AND s.entity_type = 'change_order'
  JOIN projects.projects p ON p.id = c.project_id
  LEFT JOIN core.users u ON u.id = c.submitted_by
  WHERE s.organization_id = p_org AND s.status = 'pending' AND workflow.can_decide(s.id)
  ORDER BY c.submitted_at
$$;

-- ---------------------------------------------------------------------
-- Upozornenia: nové druhy
-- ---------------------------------------------------------------------
ALTER TABLE core.email_outbox DROP CONSTRAINT email_outbox_kind_check;
ALTER TABLE core.email_outbox ADD CONSTRAINT email_outbox_kind_check
  CHECK (kind IN ('leave_request', 'leave_decision', 'hr_expiry', 'purchase_request', 'purchase_decision', 'quality_issue',
                  'safety_report', 'markup_share', 'chat_message', 'approval_request', 'approval_decision'));

-- ---------------------------------------------------------------------
-- RLS a práva
-- ---------------------------------------------------------------------
ALTER TABLE workflow.workflows ENABLE ROW LEVEL SECURITY;
ALTER TABLE workflow.workflow_steps ENABLE ROW LEVEL SECURITY;
ALTER TABLE workflow.steps ENABLE ROW LEVEL SECURITY;
ALTER TABLE changes.change_orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE changes.change_order_lines ENABLE ROW LEVEL SECURITY;

CREATE POLICY workflows_select ON workflow.workflows FOR SELECT USING (core.is_member(organization_id));
CREATE POLICY workflow_steps_select ON workflow.workflow_steps FOR SELECT USING (core.is_member(organization_id));
CREATE POLICY steps_select ON workflow.steps FOR SELECT USING (core.has_project_permission(project_id, 'change.read'));

CREATE POLICY co_select ON changes.change_orders FOR SELECT USING (core.has_project_permission(project_id, 'change.read'));
CREATE POLICY co_insert ON changes.change_orders FOR INSERT WITH CHECK (core.has_project_permission(project_id, 'change.write'));
CREATE POLICY co_update ON changes.change_orders FOR UPDATE
  USING (core.has_project_permission(project_id, 'change.write')) WITH CHECK (core.has_project_permission(project_id, 'change.write'));
CREATE POLICY co_delete ON changes.change_orders FOR DELETE USING (core.has_project_permission(project_id, 'change.write'));

CREATE POLICY col_select ON changes.change_order_lines FOR SELECT USING (
  EXISTS (SELECT 1 FROM changes.change_orders c WHERE c.id = change_order_id AND core.has_project_permission(c.project_id, 'change.read')));
CREATE POLICY col_write ON changes.change_order_lines FOR ALL USING (
  EXISTS (SELECT 1 FROM changes.change_orders c WHERE c.id = change_order_id AND core.has_project_permission(c.project_id, 'change.write')))
  WITH CHECK (
  EXISTS (SELECT 1 FROM changes.change_orders c WHERE c.id = change_order_id AND core.has_project_permission(c.project_id, 'change.write')));

REVOKE ALL ON ALL TABLES IN SCHEMA changes, workflow FROM anon, authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA changes, workflow FROM PUBLIC, anon;
GRANT USAGE ON SCHEMA changes, workflow TO authenticated, service_role;
GRANT SELECT ON workflow.workflows, workflow.workflow_steps, workflow.steps TO authenticated;
GRANT SELECT, INSERT (id, organization_id, project_id, title, reason, description, client_reference, days_extension),
  UPDATE (title, reason, description, client_reference, days_extension), DELETE
  ON changes.change_orders TO authenticated;
GRANT SELECT, INSERT (id, organization_id, change_order_id, position, description, unit, quantity, unit_price, budget_code),
  UPDATE (position, description, unit, quantity, unit_price, budget_code), DELETE
  ON changes.change_order_lines TO authenticated;

GRANT EXECUTE ON FUNCTION changes.flow_on(), changes.submit(uuid, integer), changes.decide(uuid, boolean, text, integer),
  changes.cancel(uuid, text, integer), changes.project_summary(uuid),
  workflow.save_workflow(uuid, uuid, text, text, numeric, jsonb, integer), workflow.set_active(uuid, boolean),
  workflow.can_decide(uuid), workflow.my_pending(uuid) TO authenticated;
