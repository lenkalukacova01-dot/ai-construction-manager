-- =====================================================================
-- MVP 3: dodávatelia a subdodávatelia, hodnotenie, objednávky (nákup) s položkami,
-- schvaľovaním, príjmom dodávok (aj na sklad) a väzbou na prijaté faktúry.
--
-- Tok objednávky: návrh -> na schválenie -> schválená (pridelí sa číslo) -> čiastočne / úplne prijatá -> uzavretá;
-- zamietnutie vráti návrh s dôvodom; storno iba bez prijatých dodávok.
--  * sumy: základ riadku = round(množstvo × cena, 2), DPH zo súčtu základov po sadzbách (ako na faktúre),
--  * schvaľovateľ nesmie schváliť vlastnú objednávku (ak to firma výslovne nepovolí),
--  * stavbyvedúci schvaľuje do limitu nastaveného firmou, nad limit iba oprávnenie "bez limitu",
--  * prijaté množstvo nesmie prekročiť objednané; príjem materiálu na sklad vytvorí skladový pohyb,
--  * schválené a prijaté objednávky sú uzamknuté,
--  * subdodávateľ objednávky ani ceny iných dodávateľov nevidí.
-- =====================================================================

CREATE SCHEMA procurement;

CREATE TYPE procurement.supplier_kind AS ENUM ('supplier', 'subcontractor', 'both');
CREATE TYPE procurement.po_status AS ENUM ('draft', 'submitted', 'approved', 'partially_received', 'received', 'closed', 'cancelled');

-- ---------------------------------------------------------------------
-- Oprávnenia
-- ---------------------------------------------------------------------
INSERT INTO core.permissions (code, module, description, is_sensitive) VALUES
  ('supplier.read',               'procurement', 'Vidieť register dodávateľov', false),
  ('supplier.manage',             'procurement', 'Spravovať dodávateľov', false),
  ('purchase.read.assigned',      'procurement', 'Vidieť objednávky pridelených stavieb', true),
  ('purchase.read.all',           'procurement', 'Vidieť všetky objednávky', true),
  ('purchase.write.assigned',     'procurement', 'Zadávať objednávky pre pridelené stavby', false),
  ('purchase.write.all',          'procurement', 'Zadávať objednávky pre všetky stavby', false),
  ('purchase.approve.assigned',   'procurement', 'Schvaľovať objednávky pridelených stavieb (do limitu)', true),
  ('purchase.approve.all',        'procurement', 'Schvaľovať objednávky všetkých stavieb (do limitu)', true),
  ('purchase.approve.unlimited',  'procurement', 'Schvaľovať objednávky nad limit', true),
  ('purchase.receive.assigned',   'procurement', 'Prijímať dodávky na pridelených stavbách', false),
  ('purchase.receive.all',        'procurement', 'Prijímať dodávky na všetkých stavbách', false),
  ('procurement.settings.manage', 'procurement', 'Nastaviť limit schvaľovania objednávok', true);

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, p.code FROM core.roles r CROSS JOIN core.permissions p
WHERE r.code = 'owner' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, x.code
FROM core.roles r
JOIN (VALUES
  ('project_manager', 'supplier.read'), ('project_manager', 'supplier.manage'), ('project_manager', 'purchase.read.assigned'),
  ('project_manager', 'purchase.write.assigned'), ('project_manager', 'purchase.approve.assigned'),
  ('project_manager', 'purchase.approve.unlimited'), ('project_manager', 'purchase.receive.assigned'),
  ('site_manager', 'supplier.read'), ('site_manager', 'purchase.read.assigned'), ('site_manager', 'purchase.write.assigned'),
  ('site_manager', 'purchase.approve.assigned'), ('site_manager', 'purchase.receive.assigned'),
  ('foreman', 'supplier.read'), ('foreman', 'purchase.read.assigned'), ('foreman', 'purchase.write.assigned'),
  ('foreman', 'purchase.receive.assigned'),
  ('warehouse', 'supplier.read'), ('warehouse', 'supplier.manage'), ('warehouse', 'purchase.read.all'),
  ('warehouse', 'purchase.receive.all'),
  ('accountant', 'supplier.read'), ('accountant', 'supplier.manage'), ('accountant', 'purchase.read.all')
) AS x (role_code, code) ON x.role_code = r.code AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- Tabuľky
-- ---------------------------------------------------------------------
CREATE TABLE procurement.settings (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL UNIQUE REFERENCES core.organizations (id) ON DELETE RESTRICT,
  -- Limit (bez DPH, v mene stavby) pre schvaľovateľov bez oprávnenia "bez limitu"; NULL = bez limitu.
  approval_limit numeric(14,2) CHECK (approval_limit IS NULL OR approval_limit >= 0),
  allow_self_approval boolean NOT NULL DEFAULT false,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id)
);

CREATE TABLE procurement.suppliers (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE RESTRICT,
  kind procurement.supplier_kind NOT NULL DEFAULT 'supplier',
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 200),
  ico text CHECK (ico IS NULL OR ico ~ '^[0-9]{8}$'),
  dic text CHECK (dic IS NULL OR dic ~ '^[0-9]{10}$'),
  ic_dph text CHECK (ic_dph IS NULL OR ic_dph ~ '^[A-Z]{2}[0-9A-Z]{2,12}$'),
  address text CHECK (address IS NULL OR length(address) <= 300),
  contact_person text CHECK (contact_person IS NULL OR length(contact_person) <= 200),
  email text CHECK (email IS NULL OR (length(email) <= 254 AND email ~ '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$')),
  phone text CHECK (phone IS NULL OR phone ~ '^[+0-9 ()/-]{5,30}$'),
  iban text CHECK (iban IS NULL OR iban ~ '^[A-Z]{2}[0-9]{2}[A-Z0-9]{10,30}$'),
  trades text CHECK (trades IS NULL OR length(trades) <= 500),
  note text CHECK (note IS NULL OR length(note) <= 2000),
  is_active boolean NOT NULL DEFAULT true,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  UNIQUE (organization_id, id)
);
CREATE UNIQUE INDEX suppliers_ico_uq ON procurement.suppliers (organization_id, ico) WHERE ico IS NOT NULL;
CREATE UNIQUE INDEX suppliers_name_uq ON procurement.suppliers (organization_id, lower(btrim(name))) WHERE ico IS NULL;

CREATE TABLE procurement.supplier_evaluations (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  supplier_id uuid NOT NULL,
  project_id uuid,
  price_score smallint NOT NULL CHECK (price_score BETWEEN 1 AND 5),
  quality_score smallint NOT NULL CHECK (quality_score BETWEEN 1 AND 5),
  deadline_score smallint NOT NULL CHECK (deadline_score BETWEEN 1 AND 5),
  communication_score smallint NOT NULL CHECK (communication_score BETWEEN 1 AND 5),
  comment text CHECK (comment IS NULL OR length(comment) <= 2000),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, supplier_id) REFERENCES procurement.suppliers (organization_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT
);
-- Jeden hodnotiteľ hodnotí dodávateľa na jednej stavbe raz (zmenou sa hodnotenie upraví).
CREATE UNIQUE INDEX supplier_evaluations_uq ON procurement.supplier_evaluations
  (supplier_id, coalesce(project_id, '00000000-0000-0000-0000-000000000000'::uuid), created_by);

CREATE TABLE procurement.number_series (
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE RESTRICT,
  year integer NOT NULL,
  last_no integer NOT NULL DEFAULT 0 CHECK (last_no >= 0),
  PRIMARY KEY (organization_id, year)
);

CREATE TABLE procurement.purchase_orders (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  supplier_id uuid NOT NULL,
  number text,
  title text NOT NULL CHECK (length(btrim(title)) BETWEEN 2 AND 200),
  status procurement.po_status NOT NULL DEFAULT 'draft',
  currency char(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  delivery_date date CHECK (delivery_date IS NULL OR delivery_date BETWEEN DATE '2000-01-01' AND DATE '2100-12-31'),
  delivery_address text CHECK (delivery_address IS NULL OR length(delivery_address) <= 300),
  note text CHECK (note IS NULL OR length(note) <= 2000),
  total_net numeric(14,2) NOT NULL DEFAULT 0,
  total_vat numeric(14,2) NOT NULL DEFAULT 0,
  total_gross numeric(14,2) NOT NULL DEFAULT 0,
  submitted_at timestamptz,
  submitted_by uuid REFERENCES core.users (id),
  approved_at timestamptz,
  approved_by uuid REFERENCES core.users (id),
  rejection_reason text CHECK (rejection_reason IS NULL OR length(rejection_reason) <= 500),
  cancelled_at timestamptz,
  cancel_reason text CHECK (cancel_reason IS NULL OR length(cancel_reason) <= 500),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (organization_id, supplier_id) REFERENCES procurement.suppliers (organization_id, id) ON DELETE RESTRICT,
  UNIQUE (organization_id, id),
  UNIQUE (project_id, id),
  UNIQUE (organization_id, number),                 -- číselný rad je samostatný pre každú firmu
  CHECK (total_gross = total_net + total_vat),
  CHECK ((status IN ('draft', 'submitted', 'cancelled')) OR (number IS NOT NULL AND approved_at IS NOT NULL)),
  CHECK ((status = 'cancelled') = (cancelled_at IS NOT NULL))
);
CREATE INDEX purchase_orders_project_idx ON procurement.purchase_orders (project_id, created_at DESC);
CREATE INDEX purchase_orders_supplier_idx ON procurement.purchase_orders (supplier_id);

CREATE TABLE procurement.purchase_order_lines (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  order_id uuid NOT NULL REFERENCES procurement.purchase_orders (id) ON DELETE CASCADE,
  position integer NOT NULL DEFAULT 0 CHECK (position >= 0),
  material_id uuid,
  description text NOT NULL CHECK (length(btrim(description)) BETWEEN 1 AND 500),
  unit text NOT NULL CHECK (length(btrim(unit)) BETWEEN 1 AND 20),
  quantity numeric(14,4) NOT NULL CHECK (quantity > 0),
  unit_price numeric(14,4) NOT NULL CHECK (unit_price >= 0),
  vat_rate numeric(4,1) NOT NULL DEFAULT 23 CHECK (vat_rate IN (0, 5, 19, 23)),
  net_amount numeric(14,2) GENERATED ALWAYS AS (round(quantity * unit_price, 2)) STORED,
  budget_code text CHECK (budget_code IS NULL OR budget_code ~ '^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$'),
  received_qty numeric(14,4) NOT NULL DEFAULT 0 CHECK (received_qty >= 0),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, material_id) REFERENCES stock.materials (organization_id, id) ON DELETE RESTRICT,
  CHECK (received_qty <= quantity)
);
CREATE INDEX purchase_order_lines_order_idx ON procurement.purchase_order_lines (order_id, position);

CREATE TABLE procurement.receipts (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  order_id uuid NOT NULL REFERENCES procurement.purchase_orders (id) ON DELETE RESTRICT,
  line_id uuid NOT NULL REFERENCES procurement.purchase_order_lines (id) ON DELETE RESTRICT,
  quantity numeric(14,4) NOT NULL CHECK (quantity > 0),
  received_on date NOT NULL,
  delivery_note text CHECK (delivery_note IS NULL OR length(delivery_note) <= 100),
  warehouse_id uuid,
  stock_movement_id uuid REFERENCES stock.movements (id),
  note text CHECK (note IS NULL OR length(note) <= 1000),
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, warehouse_id) REFERENCES stock.warehouses (organization_id, id) ON DELETE RESTRICT
);
CREATE INDEX receipts_order_idx ON procurement.receipts (order_id, received_on);

-- Prijatá faktúra môže odkazovať na objednávku (porovnanie faktúry s objednávkou).
ALTER TABLE finance.invoices ADD COLUMN purchase_order_id uuid;
ALTER TABLE finance.invoices ADD CONSTRAINT invoices_purchase_order_fk
  FOREIGN KEY (project_id, purchase_order_id) REFERENCES procurement.purchase_orders (project_id, id) ON DELETE RESTRICT;
ALTER TABLE finance.invoices ADD CONSTRAINT invoices_po_received_only CHECK (purchase_order_id IS NULL OR direction = 'received');
CREATE INDEX invoices_purchase_order_idx ON finance.invoices (purchase_order_id) WHERE purchase_order_id IS NOT NULL;
GRANT INSERT (purchase_order_id), UPDATE (purchase_order_id), SELECT (purchase_order_id) ON finance.invoices TO authenticated;

-- ---------------------------------------------------------------------
-- Spúšťače
-- ---------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['procurement.settings', 'procurement.suppliers', 'procurement.supplier_evaluations',
                           'procurement.purchase_orders', 'procurement.purchase_order_lines'] LOOP
    EXECUTE format('CREATE TRIGGER stamp_creator BEFORE INSERT ON %s FOR EACH ROW EXECUTE FUNCTION core.stamp_creator()', t);
    EXECUTE format('CREATE TRIGGER touch_row BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
    EXECUTE format('CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.audit_row()', t);
  END LOOP;
END $$;
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON procurement.receipts FOR EACH ROW EXECUTE FUNCTION core.audit_row();

CREATE OR REPLACE FUNCTION procurement.flow_on() RETURNS boolean
LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT coalesce(current_setting('app.po_flow', true), '') = 'on'
$$;

CREATE OR REPLACE FUNCTION procurement.recalc(p_order uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_net numeric(14,2); v_vat numeric(14,2);
BEGIN
  SELECT coalesce(sum(n), 0), coalesce(sum(round(n * r / 100, 2)), 0) INTO v_net, v_vat
  FROM (SELECT vat_rate AS r, sum(net_amount) AS n FROM procurement.purchase_order_lines WHERE order_id = p_order GROUP BY vat_rate) s;
  PERFORM set_config('app.po_flow', 'on', true);
  UPDATE procurement.purchase_orders SET total_net = v_net, total_vat = v_vat, total_gross = v_net + v_vat
   WHERE id = p_order AND (total_net, total_vat) IS DISTINCT FROM (v_net, v_vat);
  PERFORM set_config('app.po_flow', '', true);
END $$;

CREATE OR REPLACE FUNCTION procurement.guard_order() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.status <> 'draft' THEN
      RAISE EXCEPTION 'Zmazať možno iba návrh objednávky. Odoslanú objednávku stornujte.' USING ERRCODE = 'P0409';
    END IF;
    RETURN OLD;
  END IF;
  IF TG_OP = 'INSERT' THEN
    NEW.status := 'draft'; NEW.number := NULL; NEW.total_net := 0; NEW.total_vat := 0; NEW.total_gross := 0;
    NEW.submitted_at := NULL; NEW.submitted_by := NULL; NEW.approved_at := NULL; NEW.approved_by := NULL;
    NEW.rejection_reason := NULL; NEW.cancelled_at := NULL; NEW.cancel_reason := NULL;
    -- Mena objednávky = mena stavby.
    SELECT p.currency INTO NEW.currency FROM projects.projects p WHERE p.id = NEW.project_id;
    IF NOT EXISTS (SELECT 1 FROM procurement.suppliers s WHERE s.id = NEW.supplier_id AND s.is_active) THEN
      RAISE EXCEPTION 'Dodávateľ je neaktívny.' USING ERRCODE = 'P0422';
    END IF;
    RETURN NEW;
  END IF;
  IF NOT procurement.flow_on() THEN
    IF OLD.status <> 'draft' THEN
      RAISE EXCEPTION 'Odoslaná alebo schválená objednávka je uzamknutá.' USING ERRCODE = 'P0409';
    END IF;
    IF (NEW.status, NEW.number, NEW.total_net, NEW.total_vat, NEW.total_gross, NEW.submitted_at, NEW.approved_at, NEW.approved_by,
        NEW.cancelled_at, NEW.project_id, NEW.currency, NEW.rejection_reason)
       IS DISTINCT FROM
       (OLD.status, OLD.number, OLD.total_net, OLD.total_vat, OLD.total_gross, OLD.submitted_at, OLD.approved_at, OLD.approved_by,
        OLD.cancelled_at, OLD.project_id, OLD.currency, OLD.rejection_reason) THEN
      RAISE EXCEPTION 'Stav, číslo a sumy objednávky sa menia iba schvaľovacím postupom.' USING ERRCODE = 'P0403';
    END IF;
    IF NEW.supplier_id <> OLD.supplier_id AND NOT EXISTS (SELECT 1 FROM procurement.suppliers s WHERE s.id = NEW.supplier_id AND s.is_active) THEN
      RAISE EXCEPTION 'Dodávateľ je neaktívny.' USING ERRCODE = 'P0422';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_order BEFORE INSERT OR UPDATE OR DELETE ON procurement.purchase_orders
  FOR EACH ROW EXECUTE FUNCTION procurement.guard_order();

CREATE OR REPLACE FUNCTION procurement.guard_line() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE po procurement.purchase_orders; v_order uuid := coalesce(NEW.order_id, OLD.order_id);
BEGIN
  SELECT * INTO po FROM procurement.purchase_orders WHERE id = v_order;
  IF TG_OP = 'INSERT' THEN
    NEW.organization_id := po.organization_id;
    NEW.received_qty := 0;
    NEW.created_by := auth.uid(); NEW.updated_by := auth.uid();
  END IF;
  IF TG_OP = 'UPDATE' AND NEW.order_id <> OLD.order_id THEN
    RAISE EXCEPTION 'Položku nemožno presunúť do inej objednávky.' USING ERRCODE = 'P0422';
  END IF;
  IF NOT procurement.flow_on() THEN
    IF po.status <> 'draft' THEN
      RAISE EXCEPTION 'Položky možno meniť iba v návrhu objednávky.' USING ERRCODE = 'P0409';
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.received_qty <> OLD.received_qty THEN
      RAISE EXCEPTION 'Prijaté množstvo sa mení iba príjmom dodávky.' USING ERRCODE = 'P0403';
    END IF;
  END IF;
  IF TG_OP = 'UPDATE' THEN
    NEW.updated_by := auth.uid();
  END IF;
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;
CREATE TRIGGER guard_line BEFORE INSERT OR UPDATE OR DELETE ON procurement.purchase_order_lines
  FOR EACH ROW EXECUTE FUNCTION procurement.guard_line();

CREATE OR REPLACE FUNCTION procurement.after_line() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  PERFORM procurement.recalc(coalesce(NEW.order_id, OLD.order_id));
  RETURN NULL;
END $$;
CREATE TRIGGER after_line AFTER INSERT OR UPDATE OF quantity, unit_price, vat_rate OR DELETE ON procurement.purchase_order_lines
  FOR EACH ROW EXECUTE FUNCTION procurement.after_line();

-- Faktúra smie odkazovať iba na schválenú (nie stornovanú) objednávku tej istej stavby.
CREATE OR REPLACE FUNCTION finance.guard_invoice_po() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NEW.purchase_order_id IS NOT NULL AND (TG_OP = 'INSERT' OR NEW.purchase_order_id IS DISTINCT FROM OLD.purchase_order_id) THEN
    IF NOT EXISTS (SELECT 1 FROM procurement.purchase_orders o WHERE o.id = NEW.purchase_order_id
                   AND o.status IN ('approved', 'partially_received', 'received', 'closed')) THEN
      RAISE EXCEPTION 'Faktúru možno priradiť iba k schválenej objednávke.' USING ERRCODE = 'P0422';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_invoice_po BEFORE INSERT OR UPDATE OF purchase_order_id ON finance.invoices
  FOR EACH ROW EXECUTE FUNCTION finance.guard_invoice_po();

-- ---------------------------------------------------------------------
-- Schvaľovací postup
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION procurement._lock(p_id uuid, p_version integer) RETURNS procurement.purchase_orders
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE po procurement.purchase_orders;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  SELECT * INTO po FROM procurement.purchase_orders WHERE id = p_id FOR UPDATE;
  IF po.id IS NULL OR NOT core.has_project_permission(po.project_id, 'purchase.read') THEN
    RAISE EXCEPTION 'Objednávka neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF p_version IS NOT NULL AND po.version <> p_version THEN
    RAISE EXCEPTION 'Objednávku medzitým zmenil iný používateľ. Načítajte ju znova.' USING ERRCODE = 'P0409';
  END IF;
  RETURN po;
END $$;

CREATE OR REPLACE FUNCTION procurement.submit_order(p_id uuid, p_version integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE po procurement.purchase_orders := procurement._lock(p_id, p_version);
BEGIN
  IF NOT core.has_project_permission(po.project_id, 'purchase.write') THEN
    RAISE EXCEPTION 'Na zadávanie objednávok tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF po.status <> 'draft' THEN
    RAISE EXCEPTION 'Odoslať možno iba návrh objednávky.' USING ERRCODE = 'P0409';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM procurement.purchase_order_lines WHERE order_id = p_id) THEN
    RAISE EXCEPTION 'Objednávka nemá žiadne položky.' USING ERRCODE = 'P0422';
  END IF;
  PERFORM set_config('app.po_flow', 'on', true);
  UPDATE procurement.purchase_orders SET status = 'submitted', submitted_at = now(), submitted_by = auth.uid(), rejection_reason = NULL
   WHERE id = p_id;
  PERFORM set_config('app.po_flow', '', true);
END $$;

CREATE OR REPLACE FUNCTION procurement.can_approve(p_id uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (
    SELECT 1 FROM procurement.purchase_orders o
    LEFT JOIN procurement.settings s ON s.organization_id = o.organization_id
    WHERE o.id = p_id AND o.status = 'submitted'
      AND core.has_project_permission(o.project_id, 'purchase.approve')
      AND (coalesce(s.allow_self_approval, false) OR o.submitted_by IS DISTINCT FROM auth.uid())
      AND (s.approval_limit IS NULL OR o.total_net <= s.approval_limit
           OR core.has_permission(o.organization_id, 'purchase.approve.unlimited', o.project_id)))
$$;

CREATE OR REPLACE FUNCTION procurement.decide_order(p_id uuid, p_approve boolean, p_reason text, p_version integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  po procurement.purchase_orders := procurement._lock(p_id, p_version);
  s procurement.settings;
  v_no integer; v_year integer := extract(year FROM current_date)::integer;
BEGIN
  IF NOT core.has_project_permission(po.project_id, 'purchase.approve') THEN
    RAISE EXCEPTION 'Na schvaľovanie objednávok tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF po.status <> 'submitted' THEN
    RAISE EXCEPTION 'Objednávka nečaká na schválenie.' USING ERRCODE = 'P0409';
  END IF;
  SELECT * INTO s FROM procurement.settings WHERE organization_id = po.organization_id;
  IF NOT coalesce(s.allow_self_approval, false) AND po.submitted_by = auth.uid() THEN
    RAISE EXCEPTION 'Vlastnú objednávku nemôžete schváliť ani zamietnuť. Požiadajte iného schvaľovateľa.' USING ERRCODE = 'P0403';
  END IF;
  IF NOT p_approve THEN
    IF p_reason IS NULL OR length(btrim(p_reason)) < 3 THEN
      RAISE EXCEPTION 'Pri zamietnutí uveďte dôvod.' USING ERRCODE = 'P0422';
    END IF;
    PERFORM set_config('app.po_flow', 'on', true);
    UPDATE procurement.purchase_orders SET status = 'draft', rejection_reason = btrim(p_reason), submitted_at = NULL, submitted_by = NULL
     WHERE id = p_id;
    PERFORM set_config('app.po_flow', '', true);
    RETURN;
  END IF;
  IF s.approval_limit IS NOT NULL AND po.total_net > s.approval_limit
     AND NOT core.has_permission(po.organization_id, 'purchase.approve.unlimited', po.project_id) THEN
    RAISE EXCEPTION 'Objednávka prekračuje váš limit schvaľovania (% bez DPH). Schváliť ju musí oprávnená osoba.', s.approval_limit
      USING ERRCODE = 'P0403';
  END IF;
  INSERT INTO procurement.number_series (organization_id, year, last_no) VALUES (po.organization_id, v_year, 0)
  ON CONFLICT DO NOTHING;
  UPDATE procurement.number_series SET last_no = last_no + 1
   WHERE organization_id = po.organization_id AND year = v_year RETURNING last_no INTO v_no;
  PERFORM set_config('app.po_flow', 'on', true);
  UPDATE procurement.purchase_orders
     SET status = 'approved', approved_at = now(), approved_by = auth.uid(), rejection_reason = NULL,
         number = 'OBJ-' || v_year || '-' || lpad(v_no::text, 4, '0')
   WHERE id = p_id;
  PERFORM set_config('app.po_flow', '', true);
END $$;

CREATE OR REPLACE FUNCTION procurement.cancel_order(p_id uuid, p_reason text, p_version integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE po procurement.purchase_orders := procurement._lock(p_id, p_version);
BEGIN
  IF po.status IN ('cancelled', 'closed', 'received', 'partially_received') THEN
    RAISE EXCEPTION 'Objednávku s prijatou dodávkou alebo uzavretú nemožno stornovať.' USING ERRCODE = 'P0409';
  END IF;
  IF po.status = 'approved' AND NOT core.has_project_permission(po.project_id, 'purchase.approve') THEN
    RAISE EXCEPTION 'Schválenú objednávku môže stornovať iba schvaľovateľ.' USING ERRCODE = 'P0403';
  END IF;
  IF po.status IN ('draft', 'submitted') AND NOT core.has_project_permission(po.project_id, 'purchase.write') THEN
    RAISE EXCEPTION 'Na úpravu objednávok tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF EXISTS (SELECT 1 FROM finance.invoices i WHERE i.purchase_order_id = p_id AND i.status <> 'cancelled') THEN
    RAISE EXCEPTION 'K objednávke je priradená faktúra. Najprv zrušte väzbu alebo faktúru.' USING ERRCODE = 'P0409';
  END IF;
  IF p_reason IS NULL OR length(btrim(p_reason)) < 3 THEN
    RAISE EXCEPTION 'Uveďte dôvod storna.' USING ERRCODE = 'P0422';
  END IF;
  PERFORM set_config('app.po_flow', 'on', true);
  UPDATE procurement.purchase_orders SET status = 'cancelled', cancelled_at = now(), cancel_reason = btrim(p_reason) WHERE id = p_id;
  PERFORM set_config('app.po_flow', '', true);
END $$;

-- Príjem dodávky na položku. S materiálom a skladom vytvorí skladový príjem za cenu z objednávky.
CREATE OR REPLACE FUNCTION procurement.receive_line(p_line uuid, p_qty numeric, p_date date, p_warehouse uuid,
                                                    p_delivery_note text, p_note text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE l procurement.purchase_order_lines; po procurement.purchase_orders; v_sup text; v_mov uuid; v_id uuid;
BEGIN
  SELECT * INTO l FROM procurement.purchase_order_lines WHERE id = p_line FOR UPDATE;
  IF l.id IS NULL THEN
    RAISE EXCEPTION 'Položka objednávky neexistuje.' USING ERRCODE = 'P0404';
  END IF;
  po := procurement._lock(l.order_id, NULL);
  IF NOT core.has_project_permission(po.project_id, 'purchase.receive') THEN
    RAISE EXCEPTION 'Na príjem dodávok tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF po.status NOT IN ('approved', 'partially_received') THEN
    RAISE EXCEPTION 'Dodávku možno prijať iba na schválenú objednávku.' USING ERRCODE = 'P0409';
  END IF;
  IF p_qty IS NULL OR p_qty <= 0 THEN
    RAISE EXCEPTION 'Prijaté množstvo musí byť kladné.' USING ERRCODE = 'P0422';
  END IF;
  IF l.received_qty + p_qty > l.quantity THEN
    RAISE EXCEPTION 'Prijaté množstvo by prekročilo objednané (zostáva %).', l.quantity - l.received_qty USING ERRCODE = 'P0422';
  END IF;
  IF p_date IS NULL OR p_date > current_date THEN
    RAISE EXCEPTION 'Dátum príjmu nemôže byť v budúcnosti.' USING ERRCODE = 'P0422';
  END IF;
  IF p_warehouse IS NOT NULL THEN
    IF l.material_id IS NULL THEN
      RAISE EXCEPTION 'Na sklad možno prijať iba položku so skladovým materiálom.' USING ERRCODE = 'P0422';
    END IF;
    SELECT name INTO v_sup FROM procurement.suppliers WHERE id = po.supplier_id;
    -- stock.receive overí oprávnenie na skladový príjem a menu skladu.
    v_mov := stock.receive(p_warehouse, l.material_id, p_qty, l.unit_price, p_date, v_sup, coalesce(p_delivery_note, po.number), po.number);
  END IF;
  INSERT INTO procurement.receipts (organization_id, order_id, line_id, quantity, received_on, delivery_note, warehouse_id,
                                    stock_movement_id, note, created_by)
  VALUES (po.organization_id, po.id, l.id, p_qty, p_date, p_delivery_note, p_warehouse, v_mov, p_note, auth.uid())
  RETURNING id INTO v_id;
  PERFORM set_config('app.po_flow', 'on', true);
  UPDATE procurement.purchase_order_lines SET received_qty = received_qty + p_qty WHERE id = l.id;
  UPDATE procurement.purchase_orders SET status = CASE
      WHEN NOT EXISTS (SELECT 1 FROM procurement.purchase_order_lines x WHERE x.order_id = po.id AND x.received_qty < x.quantity)
      THEN 'received'::procurement.po_status ELSE 'partially_received'::procurement.po_status END
   WHERE id = po.id;
  PERFORM set_config('app.po_flow', '', true);
  RETURN v_id;
END $$;

CREATE OR REPLACE FUNCTION procurement.close_order(p_id uuid, p_version integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE po procurement.purchase_orders := procurement._lock(p_id, p_version);
BEGIN
  IF NOT core.has_project_permission(po.project_id, 'purchase.approve') THEN
    RAISE EXCEPTION 'Uzavrieť objednávku môže iba schvaľovateľ.' USING ERRCODE = 'P0403';
  END IF;
  IF po.status NOT IN ('approved', 'partially_received', 'received') THEN
    RAISE EXCEPTION 'Uzavrieť možno iba schválenú objednávku.' USING ERRCODE = 'P0409';
  END IF;
  PERFORM set_config('app.po_flow', 'on', true);
  UPDATE procurement.purchase_orders SET status = 'closed' WHERE id = p_id;
  PERFORM set_config('app.po_flow', '', true);
END $$;

-- ---------------------------------------------------------------------
-- RLS a práva
-- ---------------------------------------------------------------------
ALTER TABLE procurement.settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE procurement.suppliers ENABLE ROW LEVEL SECURITY;
ALTER TABLE procurement.supplier_evaluations ENABLE ROW LEVEL SECURITY;
ALTER TABLE procurement.number_series ENABLE ROW LEVEL SECURITY;
ALTER TABLE procurement.purchase_orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE procurement.purchase_order_lines ENABLE ROW LEVEL SECURITY;
ALTER TABLE procurement.receipts ENABLE ROW LEVEL SECURITY;

CREATE POLICY settings_select ON procurement.settings FOR SELECT USING (core.is_member(organization_id));
CREATE POLICY settings_insert ON procurement.settings FOR INSERT WITH CHECK (core.has_permission(organization_id, 'procurement.settings.manage'));
CREATE POLICY settings_update ON procurement.settings FOR UPDATE
  USING (core.has_permission(organization_id, 'procurement.settings.manage'))
  WITH CHECK (core.has_permission(organization_id, 'procurement.settings.manage'));

CREATE POLICY suppliers_select ON procurement.suppliers FOR SELECT USING (core.has_permission(organization_id, 'supplier.read'));
CREATE POLICY suppliers_insert ON procurement.suppliers FOR INSERT WITH CHECK (core.has_permission(organization_id, 'supplier.manage'));
CREATE POLICY suppliers_update ON procurement.suppliers FOR UPDATE
  USING (core.has_permission(organization_id, 'supplier.manage')) WITH CHECK (core.has_permission(organization_id, 'supplier.manage'));

CREATE POLICY evaluations_select ON procurement.supplier_evaluations FOR SELECT USING (core.has_permission(organization_id, 'supplier.read'));
CREATE POLICY evaluations_insert ON procurement.supplier_evaluations FOR INSERT WITH CHECK (
  core.has_permission(organization_id, 'supplier.read')
  AND (project_id IS NULL AND core.has_permission(organization_id, 'supplier.manage')
       OR project_id IS NOT NULL AND core.has_project_permission(project_id, 'purchase.write')));
CREATE POLICY evaluations_update ON procurement.supplier_evaluations FOR UPDATE
  USING (created_by = auth.uid()) WITH CHECK (created_by = auth.uid());

CREATE POLICY orders_select ON procurement.purchase_orders FOR SELECT USING (core.has_project_permission(project_id, 'purchase.read'));
CREATE POLICY orders_insert ON procurement.purchase_orders FOR INSERT WITH CHECK (core.has_project_permission(project_id, 'purchase.write'));
CREATE POLICY orders_update ON procurement.purchase_orders FOR UPDATE
  USING (core.has_project_permission(project_id, 'purchase.write')) WITH CHECK (core.has_project_permission(project_id, 'purchase.write'));
CREATE POLICY orders_delete ON procurement.purchase_orders FOR DELETE USING (core.has_project_permission(project_id, 'purchase.write'));

CREATE POLICY lines_select ON procurement.purchase_order_lines FOR SELECT USING (
  EXISTS (SELECT 1 FROM procurement.purchase_orders o WHERE o.id = order_id AND core.has_project_permission(o.project_id, 'purchase.read')));
CREATE POLICY lines_write ON procurement.purchase_order_lines FOR ALL USING (
  EXISTS (SELECT 1 FROM procurement.purchase_orders o WHERE o.id = order_id AND core.has_project_permission(o.project_id, 'purchase.write')))
  WITH CHECK (
  EXISTS (SELECT 1 FROM procurement.purchase_orders o WHERE o.id = order_id AND core.has_project_permission(o.project_id, 'purchase.write')));

CREATE POLICY receipts_select ON procurement.receipts FOR SELECT USING (
  EXISTS (SELECT 1 FROM procurement.purchase_orders o WHERE o.id = order_id AND core.has_project_permission(o.project_id, 'purchase.read')));

REVOKE ALL ON ALL TABLES IN SCHEMA procurement FROM anon, authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA procurement FROM PUBLIC, anon;
GRANT USAGE ON SCHEMA procurement TO authenticated, service_role;
GRANT SELECT, INSERT (id, organization_id, approval_limit, allow_self_approval), UPDATE (approval_limit, allow_self_approval)
  ON procurement.settings TO authenticated;
GRANT SELECT, INSERT (id, organization_id, kind, name, ico, dic, ic_dph, address, contact_person, email, phone, iban, trades, note),
  UPDATE (kind, name, ico, dic, ic_dph, address, contact_person, email, phone, iban, trades, note, is_active)
  ON procurement.suppliers TO authenticated;
GRANT SELECT, INSERT (id, organization_id, supplier_id, project_id, price_score, quality_score, deadline_score, communication_score, comment),
  UPDATE (price_score, quality_score, deadline_score, communication_score, comment)
  ON procurement.supplier_evaluations TO authenticated;
GRANT SELECT, INSERT (id, organization_id, project_id, supplier_id, title, delivery_date, delivery_address, note),
  UPDATE (supplier_id, title, delivery_date, delivery_address, note), DELETE
  ON procurement.purchase_orders TO authenticated;
GRANT SELECT, INSERT (id, organization_id, order_id, position, material_id, description, unit, quantity, unit_price, vat_rate, budget_code),
  UPDATE (position, material_id, description, unit, quantity, unit_price, vat_rate, budget_code), DELETE
  ON procurement.purchase_order_lines TO authenticated;
GRANT SELECT ON procurement.receipts TO authenticated;

GRANT EXECUTE ON FUNCTION procurement.flow_on(), procurement.submit_order(uuid, integer), procurement.can_approve(uuid),
  procurement.decide_order(uuid, boolean, text, integer), procurement.cancel_order(uuid, text, integer),
  procurement.receive_line(uuid, numeric, date, uuid, text, text), procurement.close_order(uuid, integer) TO authenticated;
