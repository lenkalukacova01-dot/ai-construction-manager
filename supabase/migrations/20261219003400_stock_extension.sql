-- =====================================================================
-- Etapa 33: rozšírený sklad – pozície, QR kódy, presuny, vrátenie, odpis, schvaľovanie, výpožičky, inventúry.
--
--  * stav skladu a hodnota ostávajú v stock.balances; stock.location_balances delí množstvo na pozície
--    (rozdiel je „bez pozície“) a mení ho výhradne trigger nad pohybmi,
--  * každá operácia z aplikácie aj z mobilu je stock.requests s UUID od klienta: opakované odoslanie nič nezdvojí,
--  * významné a citlivé výdaje čakajú na schválenie osobou s oprávnením stock.approve,
--  * presun je dvojica pohybov bez nákladu; výpožička je presun do skladu typu „custody“ na meno osoby,
--  * inventúra nemení stav; rozdiely zapíše až schválenie ako opravné pohyby.
-- =====================================================================
INSERT INTO core.permissions (code, module, description, is_sensitive) VALUES
  ('stock.transfer', 'stock', 'Presúvať materiál, vypožičať náradie, navrhnúť odpis a reklamáciu', false),
  ('stock.count',    'stock', 'Počítať materiál v inventúre', false),
  ('stock.approve',  'stock', 'Schvaľovať inventúrne rozdiely, odpisy a významné výdaje', true);
INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, x.code FROM core.roles r JOIN (VALUES
  ('owner', 'stock.transfer'), ('owner', 'stock.count'), ('owner', 'stock.approve'),
  ('warehouse', 'stock.transfer'), ('warehouse', 'stock.count'),
  ('accountant', 'stock.count'), ('accountant', 'stock.approve'),
  ('project_manager', 'stock.transfer'), ('project_manager', 'stock.count'),
  ('site_manager', 'stock.transfer'), ('site_manager', 'stock.count'),
  ('foreman', 'stock.count')
) AS x (role_code, code) ON x.role_code = r.code AND r.organization_id IS NULL ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- Tabuľky
-- ---------------------------------------------------------------------
CREATE TABLE stock.settings (
  id uuid NOT NULL UNIQUE DEFAULT extensions.gen_random_uuid(),
  organization_id uuid PRIMARY KEY REFERENCES core.organizations (id) ON DELETE CASCADE,
  approval_value numeric(14,2) DEFAULT 1000 CHECK (approval_value > 0),
  approve_writeoff boolean NOT NULL DEFAULT true,
  approve_complaint boolean NOT NULL DEFAULT true,
  separate_approver boolean NOT NULL DEFAULT false,
  inventory_diff_value numeric(14,2) NOT NULL DEFAULT 100 CHECK (inventory_diff_value >= 0),
  unusual_factor numeric(5,2) NOT NULL DEFAULT 4 CHECK (unusual_factor >= 1.5),
  unused_days integer NOT NULL DEFAULT 180 CHECK (unused_days BETWEEN 14 AND 3650),
  confirm_days integer DEFAULT 3 CHECK (confirm_days BETWEEN 0 AND 90),
  horizon_days integer NOT NULL DEFAULT 30 CHECK (horizon_days BETWEEN 7 AND 180),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id), updated_by uuid REFERENCES core.users (id)
);
INSERT INTO stock.settings (organization_id) SELECT id FROM core.organizations;

ALTER TABLE stock.warehouses
  ADD COLUMN kind text NOT NULL DEFAULT 'main' CHECK (kind IN ('main', 'site', 'container', 'yard', 'external', 'custody')),
  ADD COLUMN gps_lat double precision CHECK (gps_lat BETWEEN -90 AND 90),
  ADD COLUMN gps_lng double precision CHECK (gps_lng BETWEEN -180 AND 180),
  ADD COLUMN keeper_employee_id uuid,
  ADD CHECK ((gps_lat IS NULL) = (gps_lng IS NULL)),
  ADD FOREIGN KEY (organization_id, keeper_employee_id) REFERENCES workforce.employees (organization_id, id);
CREATE UNIQUE INDEX warehouses_custody_uq ON stock.warehouses (organization_id) WHERE kind = 'custody';

CREATE TABLE stock.zones (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  warehouse_id uuid NOT NULL,
  code text NOT NULL CHECK (code ~ '^[A-Za-z0-9][A-Za-z0-9._/-]{0,19}$'),
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 100),
  is_active boolean NOT NULL DEFAULT true,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id), updated_by uuid REFERENCES core.users (id),
  UNIQUE (organization_id, warehouse_id, id),
  FOREIGN KEY (organization_id, warehouse_id) REFERENCES stock.warehouses (organization_id, id)
);
CREATE UNIQUE INDEX zones_code_uq ON stock.zones (organization_id, warehouse_id, lower(code));

CREATE TABLE stock.locations (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  warehouse_id uuid NOT NULL,
  zone_id uuid,
  rack text CHECK (length(rack) BETWEEN 1 AND 40),
  code text NOT NULL CHECK (code ~ '^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$'),
  note text CHECK (length(note) <= 300),
  is_active boolean NOT NULL DEFAULT true,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id), updated_by uuid REFERENCES core.users (id),
  UNIQUE (organization_id, id),
  UNIQUE (organization_id, warehouse_id, id),
  FOREIGN KEY (organization_id, warehouse_id) REFERENCES stock.warehouses (organization_id, id),
  FOREIGN KEY (organization_id, warehouse_id, zone_id) REFERENCES stock.zones (organization_id, warehouse_id, id)
);
CREATE UNIQUE INDEX locations_code_uq ON stock.locations (organization_id, warehouse_id, lower(code));

ALTER TABLE stock.materials
  ADD COLUMN item_type text NOT NULL DEFAULT 'consumable' CHECK (item_type IN ('consumable', 'tool', 'small_asset', 'packaging')),
  ADD COLUMN category text CHECK (length(btrim(category)) BETWEEN 1 AND 100),
  ADD COLUMN manufacturer text CHECK (length(manufacturer) <= 200),
  ADD COLUMN catalog_number text CHECK (length(catalog_number) <= 100),
  ADD COLUMN serial_number text CHECK (length(serial_number) <= 100),
  ADD COLUMN purchase_price numeric(14,4) CHECK (purchase_price >= 0),
  ADD COLUMN supplier_id uuid,
  ADD COLUMN project_id uuid,
  ADD COLUMN default_location_id uuid,
  ADD COLUMN technical_params text CHECK (length(technical_params) <= 4000),
  ADD COLUMN note text CHECK (length(note) <= 2000),
  ADD COLUMN requires_approval boolean NOT NULL DEFAULT false,
  ADD FOREIGN KEY (organization_id, supplier_id) REFERENCES procurement.suppliers (organization_id, id),
  ADD FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id),
  ADD FOREIGN KEY (organization_id, default_location_id) REFERENCES stock.locations (organization_id, id);

CREATE TABLE stock.location_balances (
  organization_id uuid NOT NULL,
  warehouse_id uuid NOT NULL,
  location_id uuid NOT NULL,
  material_id uuid NOT NULL,
  quantity numeric(14,4) NOT NULL DEFAULT 0 CHECK (quantity >= 0),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (location_id, material_id),
  FOREIGN KEY (organization_id, warehouse_id, location_id) REFERENCES stock.locations (organization_id, warehouse_id, id),
  FOREIGN KEY (organization_id, material_id) REFERENCES stock.materials (organization_id, id)
);
CREATE INDEX location_balances_wm_idx ON stock.location_balances (warehouse_id, material_id);

-- QR kód obsahuje iba tento náhodný token. Pri premenovaní ani presune sa nemení.
CREATE TABLE stock.qr_codes (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  token text NOT NULL UNIQUE DEFAULT encode(extensions.gen_random_bytes(12), 'hex') CHECK (token ~ '^[0-9a-f]{24}$'),
  material_id uuid UNIQUE,
  location_id uuid UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK ((material_id IS NULL) <> (location_id IS NULL)),
  FOREIGN KEY (organization_id, material_id) REFERENCES stock.materials (organization_id, id),
  FOREIGN KEY (organization_id, location_id) REFERENCES stock.locations (organization_id, id)
);
INSERT INTO stock.qr_codes (organization_id, material_id) SELECT organization_id, id FROM stock.materials;

CREATE TABLE stock.requests (
  id uuid PRIMARY KEY,                       -- určuje klient (ochrana proti dvojitému odoslaniu)
  organization_id uuid NOT NULL REFERENCES core.organizations (id),
  kind text NOT NULL CHECK (kind IN ('receive', 'issue', 'transfer', 'return', 'writeoff', 'complaint', 'lend', 'lend_return')),
  warehouse_id uuid NOT NULL,
  material_id uuid NOT NULL,
  project_id uuid,
  quantity numeric(14,4) NOT NULL CHECK (quantity > 0),
  payload jsonb NOT NULL,
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'done', 'rejected', 'cancelled')),
  approval_reason text,
  doc_no text,
  source text NOT NULL DEFAULT 'web' CHECK (source IN ('web', 'scan', 'offline')),
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL REFERENCES core.users (id),
  decided_at timestamptz,
  decided_by uuid REFERENCES core.users (id),
  decision_note text CHECK (length(decision_note) <= 500),
  UNIQUE (organization_id, id),
  FOREIGN KEY (organization_id, warehouse_id) REFERENCES stock.warehouses (organization_id, id),
  FOREIGN KEY (organization_id, material_id) REFERENCES stock.materials (organization_id, id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id)
);
CREATE INDEX requests_idx ON stock.requests (organization_id, status, created_at DESC);

CREATE TABLE stock.inventories (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  warehouse_id uuid NOT NULL,
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 200),
  kind text NOT NULL DEFAULT 'regular' CHECK (kind IN ('regular', 'extraordinary')),
  scope text NOT NULL DEFAULT 'full' CHECK (scope IN ('full', 'category', 'items', 'zone', 'location')),
  scope_category text,
  scope_materials uuid[],
  scope_zone_id uuid,
  scope_location_id uuid,
  starts_on date NOT NULL,
  deadline date NOT NULL,
  blind boolean NOT NULL DEFAULT false,
  repeat_months integer CHECK (repeat_months BETWEEN 1 AND 60),
  note text CHECK (length(note) <= 2000),
  status text NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'counting', 'review', 'approved', 'cancelled')),
  started_at timestamptz, submitted_at timestamptz, submitted_by uuid REFERENCES core.users (id),
  decided_at timestamptz, decided_by uuid REFERENCES core.users (id), decision_note text CHECK (length(decision_note) <= 1000),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id), updated_by uuid REFERENCES core.users (id),
  CHECK (deadline >= starts_on),
  CHECK ((scope = 'category') = (scope_category IS NOT NULL) AND (scope = 'items') = (scope_materials IS NOT NULL)
         AND (scope = 'zone') = (scope_zone_id IS NOT NULL) AND (scope = 'location') = (scope_location_id IS NOT NULL)),
  UNIQUE (organization_id, id),
  FOREIGN KEY (organization_id, warehouse_id) REFERENCES stock.warehouses (organization_id, id),
  FOREIGN KEY (organization_id, warehouse_id, scope_zone_id) REFERENCES stock.zones (organization_id, warehouse_id, id),
  FOREIGN KEY (organization_id, warehouse_id, scope_location_id) REFERENCES stock.locations (organization_id, warehouse_id, id)
);
CREATE INDEX inventories_idx ON stock.inventories (organization_id, status, deadline);
CREATE TABLE stock.inventory_workers (
  organization_id uuid NOT NULL,
  inventory_id uuid NOT NULL,
  employee_id uuid NOT NULL,
  PRIMARY KEY (inventory_id, employee_id),
  FOREIGN KEY (organization_id, inventory_id) REFERENCES stock.inventories (organization_id, id),
  FOREIGN KEY (organization_id, employee_id) REFERENCES workforce.employees (organization_id, id)
);
CREATE TABLE stock.inventory_lines (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  inventory_id uuid NOT NULL,
  material_id uuid NOT NULL,
  location_id uuid,
  expected_start numeric(14,4) NOT NULL,
  counted numeric(14,4) CHECK (counted >= 0),
  counted_at timestamptz,
  counted_by uuid REFERENCES core.users (id),
  recount boolean NOT NULL DEFAULT false,
  diff numeric(14,4), diff_value numeric(14,2),        -- výsledok zapísaný pri schválení
  movement_id uuid,
  UNIQUE NULLS NOT DISTINCT (inventory_id, material_id, location_id),
  FOREIGN KEY (organization_id, inventory_id) REFERENCES stock.inventories (organization_id, id),
  FOREIGN KEY (organization_id, material_id) REFERENCES stock.materials (organization_id, id),
  FOREIGN KEY (organization_id, location_id) REFERENCES stock.locations (organization_id, id)
);
-- Každé napočítanie ostáva v histórii.
CREATE TABLE stock.inventory_counts (
  id uuid PRIMARY KEY,                       -- určuje klient
  organization_id uuid NOT NULL REFERENCES core.organizations (id),
  line_id uuid NOT NULL REFERENCES stock.inventory_lines (id),
  mode text NOT NULL CHECK (mode IN ('set', 'add')),
  quantity numeric(14,4) NOT NULL CHECK (quantity >= 0),
  counted_at timestamptz NOT NULL,
  superseded boolean NOT NULL DEFAULT false,
  note text CHECK (length(note) <= 500),
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL REFERENCES core.users (id)
);
CREATE INDEX inventory_counts_line_idx ON stock.inventory_counts (line_id, counted_at);

ALTER TABLE stock.movements
  ADD COLUMN location_id uuid,
  ADD COLUMN reason text CHECK (length(reason) <= 500),
  ADD COLUMN person_employee_id uuid,
  ADD COLUMN vehicle_id uuid,
  ADD COLUMN trip_id uuid,
  ADD COLUMN transfer_id uuid,
  ADD COLUMN request_id uuid,
  ADD COLUMN inventory_id uuid,
  ADD COLUMN doc_no text CHECK (length(doc_no) <= 40),
  ADD COLUMN quantity_before numeric(14,4),
  ADD COLUMN quantity_after numeric(14,4),
  ADD COLUMN occurred_at timestamptz,
  ADD COLUMN confirmed_at timestamptz,
  ADD COLUMN confirmed_by uuid REFERENCES core.users (id),
  ADD FOREIGN KEY (organization_id, warehouse_id, location_id) REFERENCES stock.locations (organization_id, warehouse_id, id),
  ADD FOREIGN KEY (organization_id, person_employee_id) REFERENCES workforce.employees (organization_id, id),
  ADD FOREIGN KEY (organization_id, vehicle_id) REFERENCES fleet.vehicles (organization_id, id),
  ADD FOREIGN KEY (organization_id, trip_id) REFERENCES fleet.trips (organization_id, id),
  ADD FOREIGN KEY (organization_id, request_id) REFERENCES stock.requests (organization_id, id),
  ADD FOREIGN KEY (organization_id, inventory_id) REFERENCES stock.inventories (organization_id, id);
CREATE INDEX movements_request_idx ON stock.movements (request_id) WHERE request_id IS NOT NULL;
CREATE INDEX movements_inventory_idx ON stock.movements (inventory_id) WHERE inventory_id IS NOT NULL;
CREATE INDEX movements_trip_idx ON stock.movements (trip_id) WHERE trip_id IS NOT NULL;
CREATE INDEX movements_person_idx ON stock.movements (organization_id, person_employee_id) WHERE person_employee_id IS NOT NULL;
ALTER TABLE stock.inventory_lines ADD FOREIGN KEY (movement_id) REFERENCES stock.movements (id);

CREATE TABLE stock.counters (
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  prefix text NOT NULL, year integer NOT NULL, last_no integer NOT NULL DEFAULT 0,
  PRIMARY KEY (organization_id, prefix, year)
);

-- Plánovaná potreba materiálu stavby; termín sa berie z činnosti harmonogramu, ak je pripojená.
CREATE TABLE stock.needs (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  material_id uuid NOT NULL,
  activity_id uuid,
  quantity numeric(14,4) NOT NULL CHECK (quantity > 0),
  needed_on date,
  note text CHECK (length(note) <= 500),
  record_status core.record_status NOT NULL DEFAULT 'active',
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id), updated_by uuid REFERENCES core.users (id),
  CHECK (activity_id IS NOT NULL OR needed_on IS NOT NULL),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id),
  FOREIGN KEY (organization_id, material_id) REFERENCES stock.materials (organization_id, id),
  FOREIGN KEY (project_id, activity_id) REFERENCES schedule.activities (project_id, id)
);
CREATE INDEX needs_idx ON stock.needs (organization_id, material_id) WHERE record_status = 'active';

CREATE TABLE stock.files (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  material_id uuid NOT NULL,
  kind text NOT NULL CHECK (kind IN ('photo', 'document', 'movement')),
  request_id uuid,
  title text CHECK (length(title) <= 200),
  storage_key text NOT NULL UNIQUE CHECK (storage_key ~ '^org/[0-9a-f-]{36}/stock/[0-9a-f-]{36}/[0-9a-f-]{36}$'),
  file_name text NOT NULL CHECK (length(file_name) BETWEEN 1 AND 255),
  mime_type text NOT NULL CHECK (mime_type IN ('application/pdf', 'image/jpeg', 'image/png', 'image/webp', 'image/heic')),
  size_bytes bigint NOT NULL CHECK (size_bytes > 0 AND size_bytes <= 26214400),
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'ready', 'failed')),
  record_status core.record_status NOT NULL DEFAULT 'active',
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  CHECK ((kind = 'movement') = (request_id IS NOT NULL)),
  FOREIGN KEY (organization_id, material_id) REFERENCES stock.materials (organization_id, id),
  FOREIGN KEY (organization_id, request_id) REFERENCES stock.requests (organization_id, id)
);
CREATE INDEX files_material_idx ON stock.files (material_id, created_at DESC);

-- ---------------------------------------------------------------------
-- Triggre
-- ---------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['settings', 'zones', 'locations', 'inventories', 'needs'] LOOP
    EXECUTE format('CREATE TRIGGER stamp_creator BEFORE INSERT ON stock.%I FOR EACH ROW EXECUTE FUNCTION core.stamp_creator()', t);
    EXECUTE format('CREATE TRIGGER touch_row BEFORE UPDATE ON stock.%I FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['settings', 'zones', 'locations', 'inventories', 'needs', 'qr_codes', 'requests', 'inventory_lines', 'inventory_counts', 'files'] LOOP
    EXECUTE format('CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON stock.%I FOR EACH ROW EXECUTE FUNCTION core.audit_row()', t);
  END LOOP;
END $$;

CREATE OR REPLACE FUNCTION stock.new_org() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  INSERT INTO stock.settings (organization_id) VALUES (NEW.id) ON CONFLICT DO NOTHING;
  RETURN NULL;
END $$;
CREATE TRIGGER stock_settings AFTER INSERT ON core.organizations FOR EACH ROW EXECUTE FUNCTION stock.new_org();

CREATE OR REPLACE FUNCTION stock.make_qr() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF TG_TABLE_NAME = 'materials' THEN INSERT INTO stock.qr_codes (organization_id, material_id) VALUES (NEW.organization_id, NEW.id);
  ELSE INSERT INTO stock.qr_codes (organization_id, location_id) VALUES (NEW.organization_id, NEW.id); END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER make_qr AFTER INSERT ON stock.materials FOR EACH ROW EXECUTE FUNCTION stock.make_qr();
CREATE TRIGGER make_qr AFTER INSERT ON stock.locations FOR EACH ROW EXECUTE FUNCTION stock.make_qr();

CREATE OR REPLACE FUNCTION stock.guard_place() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NEW.organization_id <> OLD.organization_id OR NEW.warehouse_id <> OLD.warehouse_id THEN
    RAISE EXCEPTION 'Zónu ani pozíciu nie je možné presunúť do iného skladu.' USING ERRCODE = 'P0422'; END IF;
  IF OLD.is_active AND NOT NEW.is_active THEN
    IF TG_TABLE_NAME = 'locations' AND EXISTS (SELECT 1 FROM stock.location_balances b WHERE b.location_id = NEW.id AND b.quantity > 0) THEN
      RAISE EXCEPTION 'Na pozícii je materiál. Najprv ho presuňte.' USING ERRCODE = 'P0409'; END IF;
    IF TG_TABLE_NAME = 'zones' AND EXISTS (SELECT 1 FROM stock.locations l WHERE l.zone_id = NEW.id AND l.is_active) THEN
      RAISE EXCEPTION 'Zóna má aktívne pozície. Najprv ich zrušte alebo presuňte do inej zóny.' USING ERRCODE = 'P0409'; END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_place BEFORE UPDATE ON stock.zones FOR EACH ROW EXECUTE FUNCTION stock.guard_place();
CREATE TRIGGER guard_place BEFORE UPDATE ON stock.locations FOR EACH ROW EXECUTE FUNCTION stock.guard_place();

-- Stav po pozíciách mení iba pohyb.
CREATE TRIGGER guard_balance BEFORE INSERT OR UPDATE ON stock.location_balances FOR EACH ROW EXECUTE FUNCTION stock.guard_balance();

CREATE OR REPLACE FUNCTION stock.guard_movement() RETURNS trigger LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF NOT stock.flow_on() THEN
    RAISE EXCEPTION 'Pohyby skladu sa zapisujú iba príjemkou, výdajkou, inventúrou alebo stornom.' USING ERRCODE = 'P0403'; END IF;
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Pohyb skladu nie je možné zmazať. Použite storno.' USING ERRCODE = 'P0409'; END IF;
  -- unit_cost je generovaný stĺpec, v BEFORE triggri ešte nie je vypočítaný.
  IF TG_OP = 'UPDATE' AND (to_jsonb(NEW) - ARRAY['reversed_by_id', 'unit_cost', 'confirmed_at', 'confirmed_by'])
                       <> (to_jsonb(OLD) - ARRAY['reversed_by_id', 'unit_cost', 'confirmed_at', 'confirmed_by']) THEN
    RAISE EXCEPTION 'Pohyb skladu nie je možné upraviť. Použite storno.' USING ERRCODE = 'P0409'; END IF;
  RETURN coalesce(NEW, OLD);
END $$;

CREATE OR REPLACE FUNCTION stock._next_doc(p_org uuid, p_prefix text) RETURNS text LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE v_year integer := extract(year FROM now() AT TIME ZONE 'Europe/Bratislava'); n integer;
BEGIN
  INSERT INTO stock.counters (organization_id, prefix, year, last_no) VALUES (p_org, p_prefix, v_year, 1)
  ON CONFLICT (organization_id, prefix, year) DO UPDATE SET last_no = stock.counters.last_no + 1 RETURNING last_no INTO n;
  RETURN format('%s-%s-%s', p_prefix, v_year, lpad(n::text, 5, '0'));
END $$;

-- Prečo pohyb vyžaduje schválenie (NULL = netreba).
CREATE OR REPLACE FUNCTION stock._approval_reason(p_org uuid, p_kind text, p_mat uuid, p_amount numeric) RETURNS text
LANGUAGE plpgsql STABLE SET search_path = '' AS $$
DECLARE s stock.settings;
BEGIN
  IF core.has_permission(p_org, 'stock.approve') THEN RETURN NULL; END IF;
  SELECT * INTO s FROM stock.settings WHERE organization_id = p_org;
  IF p_kind = 'writeoff' AND s.approve_writeoff THEN RETURN 'Odpis materiálu vyžaduje schválenie.'; END IF;
  IF p_kind = 'complaint' AND s.approve_complaint THEN RETURN 'Reklamácia vyžaduje schválenie.'; END IF;
  IF (SELECT m.requires_approval FROM stock.materials m WHERE m.id = p_mat) THEN RETURN 'Položka je označená ako citlivá, výdaj vyžaduje schválenie.'; END IF;
  IF p_kind <> 'transfer' AND abs(p_amount) >= s.approval_value THEN
    RETURN format('Hodnota %s dosiahla hranicu schvaľovania %s.', replace(abs(p_amount)::text, '.', ','), replace(s.approval_value::text, '.', ',')); END IF;
  RETURN NULL;
END $$;

-- Doplní pohybu pozíciu, doklad, stav pred a po, súvislosti operácie a vynúti schválenie. Stav skladu je v tej chvíli už zmenený.
CREATE OR REPLACE FUNCTION stock.complete_movement() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE x jsonb := coalesce(nullif(current_setting('app.stock_ctx', true), ''), '{}')::jsonb; v_bal numeric; v_placed numeric; v_reason text; o stock.movements;
BEGIN
  IF NEW.reverses_id IS NOT NULL THEN
    SELECT * INTO o FROM stock.movements WHERE id = NEW.reverses_id;
    NEW.location_id := o.location_id; NEW.person_employee_id := o.person_employee_id; NEW.doc_no := stock._next_doc(NEW.organization_id, 'STO');
  ELSE
    NEW.location_id := coalesce(NEW.location_id, (x ->> 'location_id')::uuid);
    NEW.reason := coalesce(NEW.reason, nullif(btrim(x ->> 'reason'), ''));
    NEW.person_employee_id := coalesce(NEW.person_employee_id, (x ->> 'person_employee_id')::uuid);
    NEW.vehicle_id := (x ->> 'vehicle_id')::uuid; NEW.trip_id := (x ->> 'trip_id')::uuid; NEW.transfer_id := (x ->> 'transfer_id')::uuid;
    NEW.request_id := (x ->> 'request_id')::uuid; NEW.inventory_id := (x ->> 'inventory_id')::uuid; NEW.occurred_at := (x ->> 'occurred_at')::timestamptz;
    NEW.document_number := coalesce(NEW.document_number, nullif(btrim(x ->> 'document_number'), ''));
    NEW.doc_no := coalesce(x ->> 'doc_no', stock._next_doc(NEW.organization_id, CASE NEW.kind WHEN 'receipt' THEN 'PRI' WHEN 'issue' THEN 'VYD'
      WHEN 'transfer' THEN 'PRE' WHEN 'return' THEN 'VRA' WHEN 'writeoff' THEN 'ODP' WHEN 'complaint' THEN 'REK' ELSE 'INV' END));
    IF NEW.quantity < 0 AND NEW.kind IN ('issue', 'transfer', 'writeoff', 'complaint') AND NOT coalesce((x ->> 'approved')::boolean, false) THEN
      v_reason := stock._approval_reason(NEW.organization_id, NEW.kind::text, NEW.material_id, NEW.amount);
      IF v_reason IS NOT NULL THEN RAISE EXCEPTION '%', v_reason USING ERRCODE = 'P0428'; END IF;
    END IF;
  END IF;
  SELECT quantity INTO v_bal FROM stock.balances WHERE warehouse_id = NEW.warehouse_id AND material_id = NEW.material_id;
  NEW.quantity_after := v_bal; NEW.quantity_before := v_bal - NEW.quantity;
  SELECT coalesce(sum(quantity), 0) INTO v_placed FROM stock.location_balances WHERE warehouse_id = NEW.warehouse_id AND material_id = NEW.material_id;
  -- Výdaj bez pozície: ak nestačí množstvo bez pozície a materiál leží na jedinej pozícii, vezme sa z nej.
  IF NEW.location_id IS NULL AND v_placed > v_bal THEN
    IF NEW.inventory_id IS NULL AND (SELECT count(*) FROM stock.location_balances WHERE warehouse_id = NEW.warehouse_id AND material_id = NEW.material_id AND quantity > 0) = 1 THEN
      SELECT location_id INTO NEW.location_id FROM stock.location_balances
       WHERE warehouse_id = NEW.warehouse_id AND material_id = NEW.material_id AND quantity >= -NEW.quantity;
    END IF;
    IF NEW.location_id IS NULL THEN
      RAISE EXCEPTION 'Materiál je uložený na pozíciách. Vyberte pozíciu, z ktorej ho odoberáte.' USING ERRCODE = 'P0422'; END IF;
  END IF;
  IF NEW.location_id IS NOT NULL THEN
    IF NEW.quantity > 0 AND NEW.reverses_id IS NULL AND NOT EXISTS (SELECT 1 FROM stock.locations l WHERE l.id = NEW.location_id AND l.warehouse_id = NEW.warehouse_id AND l.is_active) THEN
      RAISE EXCEPTION 'Pozícia v tomto sklade neexistuje alebo je zrušená.' USING ERRCODE = 'P0404'; END IF;
    IF NEW.quantity > 0 THEN
      INSERT INTO stock.location_balances (organization_id, warehouse_id, location_id, material_id, quantity)
      VALUES (NEW.organization_id, NEW.warehouse_id, NEW.location_id, NEW.material_id, NEW.quantity)
      ON CONFLICT (location_id, material_id) DO UPDATE SET quantity = stock.location_balances.quantity + EXCLUDED.quantity;
    ELSE
      UPDATE stock.location_balances SET quantity = quantity + NEW.quantity
       WHERE location_id = NEW.location_id AND warehouse_id = NEW.warehouse_id AND material_id = NEW.material_id AND quantity + NEW.quantity >= 0;
      IF NOT FOUND THEN
        RAISE EXCEPTION 'Na vybranej pozícii nie je dosť materiálu (je tam %).', coalesce((SELECT trim_scale(b.quantity) FROM stock.location_balances b
          WHERE b.location_id = NEW.location_id AND b.material_id = NEW.material_id), 0) USING ERRCODE = 'P0422'; END IF;
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER zz_complete_movement BEFORE INSERT ON stock.movements FOR EACH ROW EXECUTE FUNCTION stock.complete_movement();

-- ---------------------------------------------------------------------
-- Pohyby
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION stock._need(p_org uuid, p_code text) RETURNS void LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF auth.uid() IS NULL THEN RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401'; END IF;
  IF NOT core.has_permission(p_org, p_code) THEN RAISE EXCEPTION 'Na túto operáciu so skladom nemáte oprávnenie.' USING ERRCODE = 'P0403'; END IF;
END $$;

-- Odpis, reklamácia a inventúrne manko alebo prebytok. Rozdiel v sklade stavby ide do nákladov tej stavby, inak je stratou firmy.
CREATE OR REPLACE FUNCTION stock._book(p_wh uuid, p_mat uuid, p_diff numeric, p_price numeric, p_kind stock.movement_kind, p_date date, p_note text, p_supplier text, p_strict boolean)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE c record; b stock.balances; v_amount numeric(14,2); v_id uuid := extensions.gen_random_uuid(); v_cost uuid; prj projects.projects;
BEGIN
  SELECT * INTO c FROM stock._context(p_wh, p_mat, NULL);
  IF p_date IS NULL OR p_date > current_date THEN RAISE EXCEPTION 'Dátum nemôže byť v budúcnosti.' USING ERRCODE = 'P0422'; END IF;
  PERFORM set_config('app.stock_flow', 'on', true);
  b := stock._lock_balance((c.wh).organization_id, p_wh, p_mat);
  IF b.quantity + p_diff < 0 THEN
    RAISE EXCEPTION 'Na sklade je iba % % materiálu %.', trim_scale(b.quantity), (c.mat).unit, (c.mat).name USING ERRCODE = 'P0422'; END IF;
  IF p_diff < 0 THEN v_amount := -stock._issue_value(b, -p_diff);
  ELSIF b.quantity > 0 THEN v_amount := round(p_diff * b.value / b.quantity, 2);
  ELSIF p_price IS NOT NULL AND p_price >= 0 THEN v_amount := round(p_diff * p_price, 2);
  ELSIF p_strict THEN RAISE EXCEPTION 'Sklad je prázdny, zadajte cenu prebytku za jednotku.' USING ERRCODE = 'P0422';
  ELSE v_amount := round(p_diff * coalesce((SELECT m.unit_cost FROM stock.movements m WHERE m.organization_id = b.organization_id AND m.material_id = p_mat AND m.kind = 'receipt'
                                             ORDER BY m.seq DESC LIMIT 1), (c.mat).purchase_price, 0), 2);
  END IF;
  UPDATE stock.balances SET quantity = quantity + p_diff, value = value + v_amount WHERE warehouse_id = p_wh AND material_id = p_mat;
  IF p_kind IN ('writeoff', 'adjustment') AND (c.wh).project_id IS NOT NULL AND v_amount <> 0 THEN
    SELECT * INTO prj FROM projects.projects p WHERE p.id = (c.wh).project_id;
    IF prj.currency = c.currency AND prj.record_status = 'active' THEN
      INSERT INTO controlling.cost_entries (organization_id, project_id, entry_date, cost_type, amount, currency, supplier_name, description, source, stock_movement_id)
      VALUES (prj.organization_id, prj.id, p_date, (c.mat).cost_type, -v_amount, prj.currency, (c.wh).name,
              format('%s: %s × %s %s', CASE WHEN p_kind = 'writeoff' THEN 'Odpis zo skladu' ELSE 'Inventúrny rozdiel' END, (c.mat).name, trim_scale(p_diff), (c.mat).unit), 'warehouse', v_id)
      RETURNING id INTO v_cost;
    END IF;
  END IF;
  INSERT INTO stock.movements (id, organization_id, warehouse_id, material_id, kind, movement_date, quantity, amount, currency, project_id, supplier_name, note, cost_entry_id, created_by)
  VALUES (v_id, b.organization_id, p_wh, p_mat, p_kind, p_date, p_diff, v_amount, c.currency, CASE WHEN v_cost IS NOT NULL THEN prj.id END,
          nullif(btrim(p_supplier), ''), nullif(btrim(p_note), ''), v_cost, auth.uid());
  PERFORM set_config('app.stock_flow', '', true);
  RETURN v_id;
END $$;

-- Priama oprava stavu jednej položky: iba osoba s oprávnením schvaľovať.
CREATE OR REPLACE FUNCTION stock.adjust(p_wh uuid, p_mat uuid, p_counted numeric, p_unit_price numeric, p_date date, p_note text)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE c record; b stock.balances; v_id uuid;
BEGIN
  SELECT * INTO c FROM stock._context(p_wh, p_mat, 'stock.approve');
  IF p_counted IS NULL OR p_counted < 0 THEN RAISE EXCEPTION 'Napočítané množstvo nemôže byť záporné.' USING ERRCODE = 'P0422'; END IF;
  IF p_note IS NULL OR length(btrim(p_note)) < 3 THEN RAISE EXCEPTION 'Uveďte dôvod inventúrneho rozdielu.' USING ERRCODE = 'P0422'; END IF;
  PERFORM set_config('app.stock_flow', 'on', true);
  b := stock._lock_balance((c.wh).organization_id, p_wh, p_mat);
  IF p_counted = b.quantity THEN RAISE EXCEPTION 'Napočítaný stav sa zhoduje so stavom v evidencii.' USING ERRCODE = 'P0422'; END IF;
  v_id := stock._book(p_wh, p_mat, p_counted - b.quantity, p_unit_price, 'adjustment', p_date, p_note, NULL, true);
  RETURN v_id;
END $$;

-- Presun: rovnaká hodnota odíde aj príde, náklad nevzniká. Zámky v pevnom poradí skladov.
CREATE OR REPLACE FUNCTION stock._move(p_from uuid, p_to uuid, p_mat uuid, p_qty numeric, p_loc_from uuid, p_loc_to uuid, p_project uuid, p_date date, p_note text)
RETURNS uuid[] LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE c record; d record; b stock.balances; w uuid; v_amount numeric(14,2); a uuid; z uuid; x jsonb := coalesce(nullif(current_setting('app.stock_ctx', true), ''), '{}')::jsonb;
BEGIN
  SELECT * INTO c FROM stock._context(p_from, p_mat, NULL);
  SELECT * INTO d FROM stock._context(p_to, p_mat, NULL);
  IF (c.wh).organization_id <> (d.wh).organization_id THEN RAISE EXCEPTION 'Sklad neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404'; END IF;
  IF NOT (d.wh).is_active THEN RAISE EXCEPTION 'Cieľový sklad je neaktívny.' USING ERRCODE = 'P0409'; END IF;
  IF c.currency <> d.currency THEN RAISE EXCEPTION 'Sklady oceňujú zásobu v rôznych menách.' USING ERRCODE = 'P0422'; END IF;
  IF p_from = p_to AND p_loc_from IS NOT DISTINCT FROM p_loc_to THEN RAISE EXCEPTION 'Vyberte iný cieľový sklad alebo pozíciu.' USING ERRCODE = 'P0422'; END IF;
  IF p_date IS NULL OR p_date > current_date THEN RAISE EXCEPTION 'Dátum nemôže byť v budúcnosti.' USING ERRCODE = 'P0422'; END IF;
  PERFORM set_config('app.stock_flow', 'on', true);
  FOR w IN SELECT DISTINCT u FROM unnest(ARRAY[p_from, p_to]) u ORDER BY u LOOP PERFORM stock._lock_balance((c.wh).organization_id, w, p_mat); END LOOP;
  SELECT * INTO b FROM stock.balances WHERE warehouse_id = p_from AND material_id = p_mat;
  IF b.quantity < p_qty THEN RAISE EXCEPTION 'Na sklade je iba % % materiálu %.', trim_scale(b.quantity), (c.mat).unit, (c.mat).name USING ERRCODE = 'P0422'; END IF;
  v_amount := stock._issue_value(b, p_qty);
  x := x || jsonb_build_object('transfer_id', extensions.gen_random_uuid(), 'doc_no', stock._next_doc(b.organization_id, 'PRE'));
  PERFORM set_config('app.stock_ctx', (x || jsonb_build_object('location_id', p_loc_from))::text, true);
  UPDATE stock.balances SET quantity = quantity - p_qty, value = value - v_amount WHERE warehouse_id = p_from AND material_id = p_mat;
  INSERT INTO stock.movements (organization_id, warehouse_id, material_id, kind, movement_date, quantity, amount, currency, project_id, note, created_by)
  VALUES (b.organization_id, p_from, p_mat, 'transfer', p_date, -p_qty, -v_amount, c.currency, p_project, nullif(btrim(p_note), ''), auth.uid()) RETURNING id INTO a;
  PERFORM set_config('app.stock_ctx', (x || jsonb_build_object('location_id', p_loc_to))::text, true);
  UPDATE stock.balances SET quantity = quantity + p_qty, value = value + v_amount WHERE warehouse_id = p_to AND material_id = p_mat;
  INSERT INTO stock.movements (organization_id, warehouse_id, material_id, kind, movement_date, quantity, amount, currency, project_id, note, created_by)
  VALUES (b.organization_id, p_to, p_mat, 'transfer', p_date, p_qty, v_amount, c.currency, p_project, nullif(btrim(p_note), ''), auth.uid()) RETURNING id INTO z;
  PERFORM set_config('app.stock_flow', '', true);
  RETURN ARRAY[a, z];
END $$;

-- Čo je na stavbe zo skladu vydané po odpočítaní vrátení.
CREATE OR REPLACE FUNCTION stock._on_project(p_project uuid, p_mat uuid, OUT qty numeric, OUT amount numeric) LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT coalesce(-sum(m.quantity), 0), coalesce(-sum(m.amount), 0) FROM stock.movements m WHERE m.project_id = p_project AND m.material_id = p_mat AND m.kind IN ('issue', 'return')
$$;

-- Vrátenie zo stavby: zásoba stúpne a náklad stavby klesne o priemernú cenu, za ktorú sa materiál na stavbu vydal.
CREATE OR REPLACE FUNCTION stock._return(p_wh uuid, p_mat uuid, p_qty numeric, p_project uuid, p_budget_code text, p_date date, p_note text)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE c record; n record; v_amount numeric(14,2); v_id uuid := extensions.gen_random_uuid(); v_cost uuid; prj projects.projects; v_code text;
BEGIN
  SELECT * INTO c FROM stock._context(p_wh, p_mat, NULL);
  SELECT * INTO prj FROM projects.projects p WHERE p.id = p_project AND p.organization_id = (c.wh).organization_id;
  IF prj.id IS NULL THEN RAISE EXCEPTION 'Stavba neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404'; END IF;
  IF NOT core.has_project_permission(p_project, 'stock.issue') THEN RAISE EXCEPTION 'Na vrátenie materiálu z tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403'; END IF;
  IF NOT (c.wh).is_active THEN RAISE EXCEPTION 'Sklad je neaktívny.' USING ERRCODE = 'P0409'; END IF;
  IF prj.currency <> c.currency THEN RAISE EXCEPTION 'Stavba a sklad majú rôzne meny.' USING ERRCODE = 'P0422'; END IF;
  IF p_date IS NULL OR p_date > current_date THEN RAISE EXCEPTION 'Dátum nemôže byť v budúcnosti.' USING ERRCODE = 'P0422'; END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended(p_project::text || p_mat::text, 33));
  SELECT * INTO n FROM stock._on_project(p_project, p_mat);
  IF n.qty < p_qty THEN RAISE EXCEPTION 'Na stavbu je vydaných iba % %, viac sa vrátiť nedá.', trim_scale(n.qty), (c.mat).unit USING ERRCODE = 'P0422'; END IF;
  v_amount := greatest(CASE WHEN n.qty = p_qty THEN n.amount ELSE round(p_qty * n.amount / n.qty, 2) END, 0);
  v_code := coalesce(p_budget_code, (SELECT m.budget_code FROM stock.movements m WHERE m.project_id = p_project AND m.material_id = p_mat AND m.kind = 'issue'
                                       AND m.reverses_id IS NULL AND m.reversed_by_id IS NULL ORDER BY m.seq DESC LIMIT 1));
  PERFORM set_config('app.stock_flow', 'on', true);
  PERFORM stock._lock_balance((c.wh).organization_id, p_wh, p_mat);
  UPDATE stock.balances SET quantity = quantity + p_qty, value = value + v_amount WHERE warehouse_id = p_wh AND material_id = p_mat;
  IF v_amount <> 0 THEN
    INSERT INTO controlling.cost_entries (organization_id, project_id, entry_date, budget_code, cost_type, amount, currency, supplier_name, description, source, stock_movement_id)
    VALUES (prj.organization_id, p_project, p_date, v_code, (c.mat).cost_type, -v_amount, prj.currency, (c.wh).name,
            format('Vrátenie na sklad: %s × %s %s', (c.mat).name, trim_scale(p_qty), (c.mat).unit), 'warehouse', v_id) RETURNING id INTO v_cost;
  END IF;
  INSERT INTO stock.movements (id, organization_id, warehouse_id, material_id, kind, movement_date, quantity, amount, currency, project_id, budget_code, note, cost_entry_id, created_by)
  VALUES (v_id, prj.organization_id, p_wh, p_mat, 'return', p_date, p_qty, v_amount, c.currency, p_project, v_code, nullif(btrim(p_note), ''), v_cost, auth.uid());
  PERFORM set_config('app.stock_flow', '', true);
  RETURN v_id;
END $$;

-- Storno: presun a vrátenie sa opravujú opačnou operáciou; storno výdaja nesmie vrátiť to, čo už stavba vrátila.
CREATE OR REPLACE FUNCTION stock.reverse(p_id uuid, p_reason text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE m stock.movements; c record; n record; b stock.balances; v_id uuid; v_last uuid;
BEGIN
  SELECT * INTO m FROM stock.movements WHERE id = p_id;
  IF m.id IS NULL THEN RAISE EXCEPTION 'Pohyb neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404'; END IF;
  SELECT * INTO c FROM stock._context(m.warehouse_id, m.material_id, 'stock.manage');
  IF m.inventory_id IS NOT NULL OR m.kind IN ('adjustment', 'writeoff') THEN PERFORM stock._need(m.organization_id, 'stock.approve'); END IF;
  IF p_reason IS NULL OR length(btrim(p_reason)) < 3 THEN RAISE EXCEPTION 'Uveďte dôvod storna.' USING ERRCODE = 'P0422'; END IF;
  IF m.kind = 'transfer' THEN RAISE EXCEPTION 'Presun opravte opačným presunom.' USING ERRCODE = 'P0409'; END IF;
  IF m.kind = 'return' THEN RAISE EXCEPTION 'Vrátenie opravte novým výdajom na stavbu.' USING ERRCODE = 'P0409'; END IF;
  IF m.kind = 'issue' THEN PERFORM pg_advisory_xact_lock(hashtextextended(m.project_id::text || m.material_id::text, 33)); END IF;
  PERFORM set_config('app.stock_flow', 'on', true);
  b := stock._lock_balance(m.organization_id, m.warehouse_id, m.material_id);
  -- Stav pohybu čítame až po zámku zásoby (súbežné storno toho istého pohybu).
  SELECT * INTO m FROM stock.movements WHERE id = p_id;
  IF m.reverses_id IS NOT NULL THEN RAISE EXCEPTION 'Storno pohybu nie je možné stornovať.' USING ERRCODE = 'P0409'; END IF;
  IF m.reversed_by_id IS NOT NULL THEN RAISE EXCEPTION 'Pohyb už bol stornovaný.' USING ERRCODE = 'P0409'; END IF;
  IF m.kind IN ('receipt', 'adjustment') THEN
    SELECT id INTO v_last FROM stock.movements WHERE warehouse_id = m.warehouse_id AND material_id = m.material_id ORDER BY seq DESC LIMIT 1;
    IF v_last <> m.id THEN
      RAISE EXCEPTION 'Príjem alebo inventúru možno stornovať, iba ak po nich nenasledoval ďalší pohyb tohto materiálu.' USING ERRCODE = 'P0409'; END IF;
  END IF;
  IF m.kind = 'issue' THEN
    SELECT * INTO n FROM stock._on_project(m.project_id, m.material_id);
    IF n.qty < -m.quantity THEN RAISE EXCEPTION 'Časť vydaného materiálu už stavba vrátila, výdaj sa nedá stornovať.' USING ERRCODE = 'P0409'; END IF;
  END IF;
  IF b.quantity - m.quantity < 0 OR b.value - m.amount < 0 THEN RAISE EXCEPTION 'Storno by spôsobilo záporný stav skladu.' USING ERRCODE = 'P0409'; END IF;
  UPDATE stock.balances SET quantity = quantity - m.quantity, value = CASE WHEN quantity - m.quantity = 0 THEN 0 ELSE value - m.amount END
   WHERE warehouse_id = m.warehouse_id AND material_id = m.material_id;
  INSERT INTO stock.movements (organization_id, warehouse_id, material_id, kind, movement_date, quantity, amount, currency, project_id, budget_code, note, reverses_id, created_by)
  VALUES (m.organization_id, m.warehouse_id, m.material_id, m.kind, current_date, -m.quantity, -m.amount, m.currency, m.project_id, m.budget_code, 'Storno: ' || btrim(p_reason), m.id, auth.uid())
  RETURNING id INTO v_id;
  UPDATE stock.movements SET reversed_by_id = v_id WHERE id = m.id;
  IF m.cost_entry_id IS NOT NULL THEN UPDATE controlling.cost_entries SET record_status = 'archived' WHERE id = m.cost_entry_id; END IF;
  PERFORM set_config('app.stock_flow', '', true);
  RETURN v_id;
END $$;

-- ---------------------------------------------------------------------
-- Operácie z aplikácie a mobilu: jedno UUID = najviac jeden zápis
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION stock._custody(p_org uuid) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v uuid;
BEGIN
  SELECT id INTO v FROM stock.warehouses WHERE organization_id = p_org AND kind = 'custody';
  IF v IS NULL THEN
    INSERT INTO stock.warehouses (organization_id, code, name, kind) VALUES (p_org, 'VYPOZICANE', 'Vypožičané pracovníkom', 'custody')
    ON CONFLICT DO NOTHING RETURNING id INTO v;
    IF v IS NULL THEN SELECT id INTO v FROM stock.warehouses WHERE organization_id = p_org AND kind = 'custody'; END IF;
    IF v IS NULL THEN RAISE EXCEPTION 'Kód skladu VYPOZICANE je obsadený, premenujte ho.' USING ERRCODE = 'P0409'; END IF;
  END IF;
  RETURN v;
END $$;

CREATE OR REPLACE FUNCTION stock._execute(r stock.requests, p_approved boolean) RETURNS uuid[] LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE p jsonb := r.payload; v uuid[]; v_date date; v_at timestamptz; v_loc uuid := (r.payload ->> 'location_id')::uuid; v_trip fleet.trips; v_price numeric; v_cust uuid; v_held numeric;
  v_today date := (now() AT TIME ZONE 'Europe/Bratislava')::date; v_person uuid := (r.payload ->> 'person_employee_id')::uuid; mat stock.materials;
BEGIN
  v_at := least(coalesce((p ->> 'occurred_at')::timestamptz, r.created_at), now());
  IF v_at < r.created_at - interval '30 days' THEN RAISE EXCEPTION 'Operácia je staršia ako 30 dní, zapíšte ju znova s dátumom.' USING ERRCODE = 'P0422'; END IF;
  v_date := coalesce((p ->> 'date')::date, (v_at AT TIME ZONE 'Europe/Bratislava')::date);
  IF v_date > v_today THEN RAISE EXCEPTION 'Dátum nemôže byť v budúcnosti.' USING ERRCODE = 'P0422'; END IF;
  v_date := least(v_date, current_date);
  IF p ->> 'trip_id' IS NOT NULL THEN
    SELECT * INTO v_trip FROM fleet.trips t WHERE t.id = (p ->> 'trip_id')::uuid AND t.organization_id = r.organization_id;
    IF v_trip.id IS NULL THEN RAISE EXCEPTION 'Jazda neexistuje.' USING ERRCODE = 'P0404'; END IF;
  END IF;
  SELECT * INTO mat FROM stock.materials WHERE id = r.material_id;
  IF r.kind IN ('receive', 'return') AND v_loc IS NULL THEN
    SELECT l.id INTO v_loc FROM stock.locations l WHERE l.id = mat.default_location_id AND l.warehouse_id = r.warehouse_id AND l.is_active; END IF;
  PERFORM set_config('app.stock_ctx', jsonb_strip_nulls(jsonb_build_object('request_id', r.id, 'location_id', v_loc, 'reason', p ->> 'reason', 'person_employee_id', v_person,
    'vehicle_id', coalesce(v_trip.vehicle_id, (p ->> 'vehicle_id')::uuid), 'trip_id', v_trip.id, 'occurred_at', v_at, 'document_number', p ->> 'document_number', 'approved', p_approved))::text, true);
  IF r.kind IN ('transfer', 'lend', 'lend_return', 'writeoff', 'complaint') THEN PERFORM stock._need(r.organization_id, 'stock.transfer'); END IF;
  CASE r.kind
    WHEN 'receive' THEN
      v_price := coalesce((p ->> 'unit_price')::numeric, mat.purchase_price, (SELECT m.unit_cost FROM stock.movements m WHERE m.organization_id = r.organization_id AND m.material_id = r.material_id
                             AND m.kind = 'receipt' AND m.reverses_id IS NULL ORDER BY m.seq DESC LIMIT 1));
      IF v_price IS NULL THEN RAISE EXCEPTION 'Zadajte nákupnú cenu, položka ju ešte nemá.' USING ERRCODE = 'P0422'; END IF;
      v := ARRAY[stock.receive(r.warehouse_id, r.material_id, r.quantity, v_price, v_date, p ->> 'supplier_name', p ->> 'document_number', p ->> 'note')];
    WHEN 'issue' THEN
      v := ARRAY[stock.issue(r.warehouse_id, r.material_id, r.quantity, r.project_id, p ->> 'budget_code', v_date, p ->> 'note')];
    WHEN 'return' THEN
      v := ARRAY[stock._return(r.warehouse_id, r.material_id, r.quantity, r.project_id, p ->> 'budget_code', v_date, p ->> 'note')];
    WHEN 'transfer' THEN
      IF EXISTS (SELECT 1 FROM stock.warehouses w WHERE w.kind = 'custody' AND w.id IN (r.warehouse_id, (p ->> 'to_warehouse_id')::uuid)) THEN
        RAISE EXCEPTION 'Vypožičané položky sa menia iba vypožičaním a vrátením.' USING ERRCODE = 'P0422'; END IF;
      v := stock._move(r.warehouse_id, coalesce((p ->> 'to_warehouse_id')::uuid, r.warehouse_id), r.material_id, r.quantity, v_loc, (p ->> 'to_location_id')::uuid, r.project_id, v_date, p ->> 'note');
    WHEN 'lend', 'lend_return' THEN
      IF v_person IS NULL THEN RAISE EXCEPTION 'Vyberte osobu, ktorej sa náradie zveruje.' USING ERRCODE = 'P0422'; END IF;
      IF mat.item_type = 'consumable' THEN RAISE EXCEPTION 'Spotrebný materiál sa nevypožičiava, vydajte ho na stavbu.' USING ERRCODE = 'P0422'; END IF;
      v_cust := stock._custody(r.organization_id);
      IF r.warehouse_id = v_cust THEN RAISE EXCEPTION 'Vyberte sklad, z ktorého sa vypožičiava alebo do ktorého sa vracia.' USING ERRCODE = 'P0422'; END IF;
      IF r.kind = 'lend' THEN v := stock._move(r.warehouse_id, v_cust, r.material_id, r.quantity, v_loc, NULL, r.project_id, v_date, p ->> 'note');
      ELSE
        PERFORM pg_advisory_xact_lock(hashtextextended(v_person::text || r.material_id::text, 34));
        SELECT coalesce(sum(m.quantity), 0) INTO v_held FROM stock.movements m WHERE m.warehouse_id = v_cust AND m.material_id = r.material_id AND m.person_employee_id = v_person;
        IF v_held < r.quantity THEN RAISE EXCEPTION 'Osoba má vypožičané iba % %.', trim_scale(v_held), mat.unit USING ERRCODE = 'P0422'; END IF;
        v := stock._move(v_cust, r.warehouse_id, r.material_id, r.quantity, NULL, v_loc, r.project_id, v_date, p ->> 'note');
      END IF;
    WHEN 'writeoff', 'complaint' THEN
      IF length(btrim(coalesce(p ->> 'reason', ''))) < 3 THEN RAISE EXCEPTION 'Uveďte dôvod.' USING ERRCODE = 'P0422'; END IF;
      v := ARRAY[stock._book(r.warehouse_id, r.material_id, -r.quantity, NULL, r.kind::stock.movement_kind, v_date, p ->> 'note', p ->> 'supplier_name', true)];
  END CASE;
  PERFORM set_config('app.stock_ctx', '', true);
  RETURN v;
END $$;

CREATE OR REPLACE FUNCTION stock._result(p_id uuid, p_repeated boolean) RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT jsonb_build_object('id', r.id, 'status', r.status, 'kind', r.kind, 'approval_reason', r.approval_reason, 'doc_no', r.doc_no, 'repeated', p_repeated,
    'movement_ids', (SELECT coalesce(jsonb_agg(m.id ORDER BY m.seq), '[]') FROM stock.movements m WHERE m.request_id = r.id),
    'quantity_after', (SELECT m.quantity_after FROM stock.movements m WHERE m.request_id = r.id AND m.warehouse_id = r.warehouse_id ORDER BY m.seq DESC LIMIT 1))
  FROM stock.requests r WHERE r.id = p_id
$$;

CREATE OR REPLACE FUNCTION stock.operate(p_org uuid, p_id uuid, p jsonb) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE r stock.requests; v uuid[]; v_reason text; v_title text;
BEGIN
  PERFORM stock._need(p_org, 'stock.read');
  -- Druhé odoslanie toho istého UUID tu počká na prvé a vráti jeho výsledok.
  INSERT INTO stock.requests (id, organization_id, kind, warehouse_id, material_id, project_id, quantity, payload, source, created_by)
  VALUES (p_id, p_org, p ->> 'kind', (p ->> 'warehouse_id')::uuid, (p ->> 'material_id')::uuid, (p ->> 'project_id')::uuid, (p ->> 'quantity')::numeric, p - 'source', coalesce(p ->> 'source', 'web'), auth.uid())
  ON CONFLICT (id) DO NOTHING RETURNING * INTO r;
  IF r.id IS NULL THEN
    SELECT * INTO r FROM stock.requests WHERE id = p_id;
    IF r.organization_id <> p_org OR r.created_by <> auth.uid() OR (r.payload - 'occurred_at') <> (p - ARRAY['source', 'occurred_at']) THEN
      RAISE EXCEPTION 'Toto číslo operácie už bolo použité s inými údajmi.' USING ERRCODE = 'P0409'; END IF;
    RETURN stock._result(p_id, true);
  END IF;
  BEGIN
    v := stock._execute(r, false);
  EXCEPTION WHEN SQLSTATE 'P0428' THEN
    v_reason := SQLERRM; v := NULL;       -- všetky zmeny pokusu sú vrátené, ostáva iba žiadosť
  END;
  IF v IS NULL THEN
    UPDATE stock.requests SET approval_reason = v_reason WHERE id = p_id;
    SELECT format('%s: %s × %s %s', CASE r.kind WHEN 'issue' THEN 'Výdaj' WHEN 'writeoff' THEN 'Odpis' WHEN 'complaint' THEN 'Reklamácia' ELSE 'Presun' END, m.name, trim_scale(r.quantity), m.unit)
      INTO v_title FROM stock.materials m WHERE m.id = r.material_id;
    PERFORM fleet._notify(p_org, 'stock.approve', 'stock_approval', 'Sklad čaká na schválenie', v_title || E'\n' || v_reason, '/stock/approvals', 'stock_req:' || p_id, auth.uid());
  ELSE
    UPDATE stock.requests SET status = 'done', doc_no = (SELECT m.doc_no FROM stock.movements m WHERE m.id = v[1]) WHERE id = p_id;
  END IF;
  RETURN stock._result(p_id, false);
END $$;

-- Rozhodnutie: operácia sa vykoná v mene žiadateľa (jeho oprávnenia sa overia znova), schvaľovateľ ostane zapísaný v žiadosti.
CREATE OR REPLACE FUNCTION stock.decide(p_id uuid, p_approve boolean, p_note text) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE r stock.requests; v uuid[]; v_prev text; v_me uuid := auth.uid();
BEGIN
  SELECT * INTO r FROM stock.requests WHERE id = p_id FOR UPDATE;
  IF r.id IS NULL OR NOT core.has_permission(r.organization_id, 'stock.read') THEN RAISE EXCEPTION 'Žiadosť neexistuje.' USING ERRCODE = 'P0404'; END IF;
  PERFORM stock._need(r.organization_id, 'stock.approve');
  IF r.status <> 'pending' THEN RAISE EXCEPTION 'O žiadosti už bolo rozhodnuté.' USING ERRCODE = 'P0409'; END IF;
  IF NOT p_approve AND length(btrim(coalesce(p_note, ''))) < 3 THEN RAISE EXCEPTION 'Uveďte dôvod zamietnutia.' USING ERRCODE = 'P0422'; END IF;
  IF p_approve THEN
    v_prev := core._act_as(r.created_by); v := stock._execute(r, true); PERFORM core._act_restore(v_prev);
  END IF;
  UPDATE stock.requests SET status = CASE WHEN p_approve THEN 'done' ELSE 'rejected' END, decided_at = now(), decided_by = v_me, decision_note = nullif(btrim(p_note), ''),
    doc_no = (SELECT m.doc_no FROM stock.movements m WHERE m.id = v[1]) WHERE id = p_id;
  PERFORM core.inbox_add(r.organization_id, r.created_by, 'stock_decision', CASE WHEN p_approve THEN 'Skladová operácia schválená' ELSE 'Skladová operácia zamietnutá' END,
    (SELECT m.name FROM stock.materials m WHERE m.id = r.material_id) || coalesce(E'\n' || nullif(btrim(p_note), ''), ''), '/stock/approvals', 'stock_dec:' || p_id);
  RETURN stock._result(p_id, false);
END $$;
CREATE OR REPLACE FUNCTION stock.cancel_request(p_id uuid) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  UPDATE stock.requests SET status = 'cancelled', decided_at = now(), decided_by = auth.uid() WHERE id = p_id AND created_by = auth.uid() AND status = 'pending';
  IF NOT FOUND THEN RAISE EXCEPTION 'Žiadosť neexistuje alebo o nej už bolo rozhodnuté.' USING ERRCODE = 'P0409'; END IF;
END $$;

-- Prevzatie na stavbe potvrdzuje určená osoba alebo iný oprávnený človek stavby, nie ten, kto vydal.
CREATE OR REPLACE FUNCTION stock.can_confirm(m stock.movements) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT m.kind = 'issue' AND m.reverses_id IS NULL AND m.reversed_by_id IS NULL AND m.confirmed_at IS NULL AND (
    EXISTS (SELECT 1 FROM workforce.employees e WHERE e.id = m.person_employee_id AND e.user_id = auth.uid())
    OR (m.created_by IS DISTINCT FROM auth.uid() AND core.has_project_permission(m.project_id, 'stock.issue')))
$$;
CREATE OR REPLACE FUNCTION stock.confirm_issue(p_id uuid) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE m stock.movements;
BEGIN
  SELECT * INTO m FROM stock.movements WHERE id = p_id FOR UPDATE;
  IF m.id IS NULL OR NOT coalesce(stock.can_confirm(m), false) THEN
    RAISE EXCEPTION 'Prevzatie môže raz potvrdiť určená osoba alebo iný oprávnený pracovník stavby.' USING ERRCODE = 'P0403'; END IF;
  PERFORM set_config('app.stock_flow', 'on', true);
  UPDATE stock.movements SET confirmed_at = now(), confirmed_by = auth.uid() WHERE id = p_id;
  PERFORM set_config('app.stock_flow', '', true);
END $$;
CREATE OR REPLACE FUNCTION stock.notify_recipient() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE u uuid; mat stock.materials;
BEGIN
  SELECT e.user_id INTO u FROM workforce.employees e WHERE e.id = NEW.person_employee_id;
  IF u IS NOT NULL AND u IS DISTINCT FROM auth.uid() THEN
    SELECT * INTO mat FROM stock.materials WHERE id = NEW.material_id;
    PERFORM core.inbox_add(NEW.organization_id, u, 'stock_issue', 'Potvrďte prevzatie materiálu', format('%s × %s %s, doklad %s', mat.name, trim_scale(-NEW.quantity), mat.unit, NEW.doc_no), '/receipt/' || NEW.id, 'stock_issue:' || NEW.id);
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER notify_recipient AFTER INSERT ON stock.movements FOR EACH ROW WHEN (NEW.kind = 'issue' AND NEW.reverses_id IS NULL AND NEW.person_employee_id IS NOT NULL) EXECUTE FUNCTION stock.notify_recipient();

-- ---------------------------------------------------------------------
-- Inventúra
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION stock._inventory(p_id uuid, p_perm text) RETURNS stock.inventories LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE i stock.inventories;
BEGIN
  SELECT * INTO i FROM stock.inventories WHERE id = p_id FOR UPDATE;
  IF i.id IS NULL OR NOT core.has_permission(i.organization_id, 'stock.read') THEN RAISE EXCEPTION 'Inventúra neexistuje.' USING ERRCODE = 'P0404'; END IF;
  PERFORM stock._need(i.organization_id, p_perm);
  RETURN i;
END $$;
-- Evidované množstvo k okamihu. Opravné pohyby sa počítajú vždy, aby sa rovnaký rozdiel nezapísal z dvoch inventúr.
CREATE OR REPLACE FUNCTION stock._qty_at(p_wh uuid, p_mat uuid, p_loc uuid, p_at timestamptz) RETURNS numeric LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT coalesce(sum(m.quantity), 0) FROM stock.movements m WHERE m.warehouse_id = p_wh AND m.material_id = p_mat AND m.location_id IS NOT DISTINCT FROM p_loc
     AND (m.kind = 'adjustment' OR coalesce(m.occurred_at, m.created_at) <= p_at)
$$;
CREATE OR REPLACE FUNCTION stock._in_scope(i stock.inventories, p_mat uuid, p_loc uuid) RETURNS boolean LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT CASE i.scope WHEN 'full' THEN true WHEN 'items' THEN p_mat = ANY (i.scope_materials)
    WHEN 'category' THEN EXISTS (SELECT 1 FROM stock.materials m WHERE m.id = p_mat AND lower(m.category) = lower(i.scope_category))
    WHEN 'location' THEN p_loc IS NOT DISTINCT FROM i.scope_location_id
    WHEN 'zone' THEN EXISTS (SELECT 1 FROM stock.locations l WHERE l.id = p_loc AND l.zone_id = i.scope_zone_id) END
$$;

CREATE OR REPLACE FUNCTION stock.save_inventory(p_org uuid, p_id uuid, p_version integer, p jsonb) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE i stock.inventories; v uuid := p_id; e uuid;
BEGIN
  IF p_id IS NOT NULL THEN
    i := stock._inventory(p_id, 'stock.manage');
    IF i.status <> 'planned' THEN RAISE EXCEPTION 'Upraviť sa dá iba naplánovaná inventúra.' USING ERRCODE = 'P0409'; END IF;
    IF i.version <> p_version THEN RAISE EXCEPTION 'Inventúru medzitým zmenil niekto iný. Obnovte stránku.' USING ERRCODE = 'P0409'; END IF;
    UPDATE stock.inventories SET warehouse_id = (p ->> 'warehouse_id')::uuid, name = btrim(p ->> 'name'), kind = p ->> 'kind', scope = p ->> 'scope', scope_category = p ->> 'scope_category',
      scope_materials = CASE WHEN p ->> 'scope' = 'items' THEN ARRAY(SELECT jsonb_array_elements_text(p -> 'scope_materials')::uuid) END, scope_zone_id = (p ->> 'scope_zone_id')::uuid,
      scope_location_id = (p ->> 'scope_location_id')::uuid, starts_on = (p ->> 'starts_on')::date, deadline = (p ->> 'deadline')::date, blind = (p ->> 'blind')::boolean,
      repeat_months = (p ->> 'repeat_months')::integer, note = nullif(btrim(p ->> 'note'), '') WHERE id = p_id;
    DELETE FROM stock.inventory_workers WHERE inventory_id = p_id;
  ELSE
    PERFORM stock._need(p_org, 'stock.manage');
    INSERT INTO stock.inventories (organization_id, warehouse_id, name, kind, scope, scope_category, scope_materials, scope_zone_id, scope_location_id, starts_on, deadline, blind, repeat_months, note)
    VALUES (p_org, (p ->> 'warehouse_id')::uuid, btrim(p ->> 'name'), p ->> 'kind', p ->> 'scope', p ->> 'scope_category',
      CASE WHEN p ->> 'scope' = 'items' THEN ARRAY(SELECT jsonb_array_elements_text(p -> 'scope_materials')::uuid) END,
      (p ->> 'scope_zone_id')::uuid, (p ->> 'scope_location_id')::uuid, (p ->> 'starts_on')::date, (p ->> 'deadline')::date, (p ->> 'blind')::boolean, (p ->> 'repeat_months')::integer, nullif(btrim(p ->> 'note'), ''))
    RETURNING id INTO v;
  END IF;
  SELECT * INTO i FROM stock.inventories WHERE id = v;
  IF i.scope = 'items' AND EXISTS (SELECT 1 FROM unnest(i.scope_materials) u WHERE NOT EXISTS (SELECT 1 FROM stock.materials m WHERE m.id = u AND m.organization_id = i.organization_id)) THEN
    RAISE EXCEPTION 'Vybraná položka neexistuje v katalógu.' USING ERRCODE = 'P0422'; END IF;
  FOR e IN SELECT DISTINCT jsonb_array_elements_text(coalesce(p -> 'workers', '[]'))::uuid LOOP
    INSERT INTO stock.inventory_workers (organization_id, inventory_id, employee_id) VALUES (i.organization_id, v, e); END LOOP;
  RETURN v;
END $$;

CREATE OR REPLACE FUNCTION stock.start_inventory(p_id uuid) RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE i stock.inventories; n integer; u uuid;
BEGIN
  i := stock._inventory(p_id, 'stock.manage');
  IF i.status <> 'planned' THEN RAISE EXCEPTION 'Inventúra už bola spustená.' USING ERRCODE = 'P0409'; END IF;
  INSERT INTO stock.inventory_lines (organization_id, inventory_id, material_id, location_id, expected_start)
  SELECT i.organization_id, i.id, x.material_id, x.location_id, x.q FROM (
    SELECT lb.material_id, lb.location_id, lb.quantity AS q FROM stock.location_balances lb WHERE lb.warehouse_id = i.warehouse_id AND lb.quantity > 0
    UNION ALL
    SELECT b.material_id, NULL, b.quantity - coalesce((SELECT sum(lb.quantity) FROM stock.location_balances lb WHERE lb.warehouse_id = b.warehouse_id AND lb.material_id = b.material_id), 0)
    FROM stock.balances b WHERE b.warehouse_id = i.warehouse_id
  ) x WHERE x.q > 0 AND stock._in_scope(i, x.material_id, x.location_id);
  IF i.scope = 'items' THEN
    INSERT INTO stock.inventory_lines (organization_id, inventory_id, material_id, expected_start)
    SELECT i.organization_id, i.id, u2, 0 FROM unnest(i.scope_materials) u2 WHERE NOT EXISTS (SELECT 1 FROM stock.inventory_lines l WHERE l.inventory_id = i.id AND l.material_id = u2); END IF;
  SELECT count(*) INTO n FROM stock.inventory_lines WHERE inventory_id = i.id;
  UPDATE stock.inventories SET status = 'counting', started_at = now() WHERE id = i.id;
  FOR u IN SELECT DISTINCT e.user_id FROM stock.inventory_workers w JOIN workforce.employees e ON e.id = w.employee_id WHERE w.inventory_id = i.id AND e.user_id IS NOT NULL AND e.user_id <> auth.uid() LOOP
    PERFORM core.inbox_add(i.organization_id, u, 'stock_inventory', 'Začala sa inventúra', i.name || ', termín do ' || to_char(i.deadline, 'DD.MM.YYYY'), '/stock/inventories/' || i.id, 'stock_inv_start:' || i.id || ':' || u); END LOOP;
  RETURN n;
END $$;

CREATE OR REPLACE FUNCTION stock.can_count(i stock.inventories) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT core.has_permission(i.organization_id, 'stock.count') AND (core.has_permission(i.organization_id, 'stock.manage')
    OR NOT EXISTS (SELECT 1 FROM stock.inventory_workers w WHERE w.inventory_id = i.id)
    OR EXISTS (SELECT 1 FROM stock.inventory_workers w JOIN workforce.employees e ON e.id = w.employee_id WHERE w.inventory_id = i.id AND e.user_id = auth.uid()))
$$;

-- Napočítanie nikdy nemení stav skladu. „set“ nahradí a „add“ pripočíta k doterajšiemu počtu riadka.
CREATE OR REPLACE FUNCTION stock.count_item(p_inventory uuid, p_count uuid, p_mat uuid, p_loc uuid, p_mode text, p_qty numeric, p_at timestamptz, p_note text)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE i stock.inventories; l stock.inventory_lines; c stock.inventory_counts; v_at timestamptz := least(coalesce(p_at, now()), now()); v_old boolean := false;
BEGIN
  i := stock._inventory(p_inventory, 'stock.count');
  SELECT * INTO c FROM stock.inventory_counts WHERE id = p_count;
  IF c.id IS NOT NULL THEN
    SELECT * INTO l FROM stock.inventory_lines WHERE id = c.line_id;
    IF c.created_by <> auth.uid() OR l.inventory_id <> i.id OR l.material_id <> p_mat OR c.quantity <> p_qty THEN
      RAISE EXCEPTION 'Toto číslo operácie už bolo použité s inými údajmi.' USING ERRCODE = 'P0409'; END IF;
    RETURN jsonb_build_object('line_id', l.id, 'counted', l.counted, 'superseded', c.superseded, 'repeated', true);
  END IF;
  IF i.status <> 'counting' THEN RAISE EXCEPTION 'Inventúra nie je otvorená na počítanie.' USING ERRCODE = 'P0409'; END IF;
  IF NOT stock.can_count(i) THEN RAISE EXCEPTION 'Na počítanie tejto inventúry nie ste určený pracovník.' USING ERRCODE = 'P0403'; END IF;
  IF p_qty IS NULL OR p_qty < 0 OR p_mode NOT IN ('set', 'add') THEN RAISE EXCEPTION 'Neplatné množstvo.' USING ERRCODE = 'P0422'; END IF;
  IF v_at < i.started_at THEN RAISE EXCEPTION 'Počítanie prebehlo pred spustením inventúry. Spočítajte položku znova.' USING ERRCODE = 'P0409'; END IF;
  IF p_loc IS NOT NULL AND NOT EXISTS (SELECT 1 FROM stock.locations x WHERE x.id = p_loc AND x.warehouse_id = i.warehouse_id) THEN
    RAISE EXCEPTION 'Pozícia nepatrí do inventarizovaného skladu.' USING ERRCODE = 'P0422'; END IF;
  IF NOT EXISTS (SELECT 1 FROM stock.materials m WHERE m.id = p_mat AND m.organization_id = i.organization_id) THEN RAISE EXCEPTION 'Položka neexistuje v katalógu.' USING ERRCODE = 'P0404'; END IF;
  SELECT * INTO l FROM stock.inventory_lines WHERE inventory_id = i.id AND material_id = p_mat AND location_id IS NOT DISTINCT FROM p_loc;
  IF l.id IS NULL THEN
    IF NOT coalesce(stock._in_scope(i, p_mat, p_loc), false) THEN RAISE EXCEPTION 'Položka alebo pozícia nepatrí do rozsahu tejto inventúry.' USING ERRCODE = 'P0422'; END IF;
    INSERT INTO stock.inventory_lines (organization_id, inventory_id, material_id, location_id, expected_start)
    VALUES (i.organization_id, i.id, p_mat, p_loc, greatest(stock._qty_at(i.warehouse_id, p_mat, p_loc, i.started_at), 0)) RETURNING * INTO l;
  END IF;
  -- Oneskorene zosynchronizovaný starší počet neprepíše novší, iba ostane v histórii.
  v_old := p_mode = 'set' AND l.counted_at IS NOT NULL AND v_at < l.counted_at;
  INSERT INTO stock.inventory_counts (id, organization_id, line_id, mode, quantity, counted_at, superseded, note, created_by)
  VALUES (p_count, i.organization_id, l.id, p_mode, p_qty, v_at, v_old, nullif(btrim(p_note), ''), auth.uid());
  IF NOT v_old THEN
    UPDATE stock.inventory_lines SET counted = CASE WHEN p_mode = 'add' THEN coalesce(counted, 0) + p_qty ELSE p_qty END, counted_at = greatest(v_at, counted_at), counted_by = auth.uid(), recount = false
     WHERE id = l.id RETURNING * INTO l;
  END IF;
  RETURN jsonb_build_object('line_id', l.id, 'counted', l.counted, 'superseded', v_old, 'repeated', false);
END $$;

-- Riadky: pri „slepej“ inventúre vidí evidovaný stav počas počítania iba schvaľovateľ.
CREATE OR REPLACE FUNCTION stock.inventory_lines_view(p_id uuid)
RETURNS TABLE (id uuid, material_id uuid, code text, name text, unit text, category text, location_id uuid, location_code text, expected numeric, counted numeric, counted_at timestamptz,
  counted_by_name text, recount boolean, diff numeric, diff_value numeric, state text, count_entries bigint) LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE i stock.inventories; v_hide boolean;
BEGIN
  SELECT * INTO i FROM stock.inventories x WHERE x.id = p_id;
  IF i.id IS NULL OR NOT core.has_permission(i.organization_id, 'stock.read') THEN RAISE EXCEPTION 'Inventúra neexistuje.' USING ERRCODE = 'P0404'; END IF;
  v_hide := i.blind AND i.status = 'counting' AND NOT core.has_permission(i.organization_id, 'stock.approve');
  RETURN QUERY
  SELECT l.id, l.material_id, m.code, m.name, m.unit, m.category, l.location_id, lo.code, CASE WHEN NOT v_hide THEN e.q END, l.counted, l.counted_at,
    (SELECT u.full_name FROM core.users u WHERE u.id = l.counted_by), l.recount,
    CASE WHEN NOT v_hide AND l.counted IS NOT NULL THEN e.d END,
    CASE WHEN NOT v_hide AND l.counted IS NOT NULL THEN coalesce(l.diff_value, round(e.d * coalesce(b.value / nullif(b.quantity, 0), m.purchase_price, 0), 2)) END,
    CASE WHEN l.counted IS NULL THEN 'unchecked' WHEN v_hide THEN 'counted' WHEN l.counted = 0 AND e.q > 0 THEN 'not_found' WHEN e.d < 0 THEN 'shortage' WHEN e.d > 0 THEN 'surplus' ELSE 'match' END,
    (SELECT count(*) FROM stock.inventory_counts c WHERE c.line_id = l.id)
  FROM stock.inventory_lines l JOIN stock.materials m ON m.id = l.material_id LEFT JOIN stock.locations lo ON lo.id = l.location_id
  LEFT JOIN stock.balances b ON b.warehouse_id = i.warehouse_id AND b.material_id = l.material_id
  CROSS JOIN LATERAL (SELECT CASE WHEN i.status = 'approved' THEN CASE WHEN l.diff IS NULL THEN l.expected_start ELSE l.counted - l.diff END
      WHEN l.counted IS NULL THEN stock._qty_at(i.warehouse_id, l.material_id, l.location_id, now()) ELSE stock._qty_at(i.warehouse_id, l.material_id, l.location_id, l.counted_at) END AS q) e0
  CROSS JOIN LATERAL (SELECT e0.q, l.counted - e0.q AS d) e
  WHERE l.inventory_id = i.id ORDER BY lo.code NULLS LAST, m.code;
END $$;

CREATE OR REPLACE FUNCTION stock.line_counts(p_id uuid, p_line uuid) RETURNS TABLE (mode text, quantity numeric, counted_at timestamptz, superseded boolean, note text, author_name text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT c.mode, c.quantity, c.counted_at, c.superseded, c.note, (SELECT u.full_name FROM core.users u WHERE u.id = c.created_by)
  FROM stock.inventory_counts c JOIN stock.inventory_lines l ON l.id = c.line_id WHERE l.id = p_line AND l.inventory_id = p_id AND core.has_permission(c.organization_id, 'stock.read') ORDER BY c.created_at
$$;
-- Výsledky schválených inventúr za obdobie (pre prehľad).
CREATE OR REPLACE FUNCTION stock.inventory_lines_done(p_org uuid, p_from date, p_to date, p_wh uuid) RETURNS TABLE (diff numeric, diff_value numeric) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT l.diff, l.diff_value FROM stock.inventory_lines l JOIN stock.inventories i ON i.id = l.inventory_id
  WHERE i.organization_id = p_org AND core.has_permission(p_org, 'stock.read') AND i.status = 'approved' AND (p_wh IS NULL OR i.warehouse_id = p_wh)
    AND (i.decided_at AT TIME ZONE 'Europe/Bratislava')::date BETWEEN p_from AND p_to
$$;

CREATE OR REPLACE FUNCTION stock.submit_inventory(p_id uuid) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE i stock.inventories;
BEGIN
  i := stock._inventory(p_id, 'stock.count');
  IF i.status <> 'counting' OR NOT stock.can_count(i) THEN RAISE EXCEPTION 'Inventúru teraz nie je možné odoslať.' USING ERRCODE = 'P0409'; END IF;
  IF NOT EXISTS (SELECT 1 FROM stock.inventory_lines WHERE inventory_id = i.id AND counted IS NOT NULL) AND EXISTS (SELECT 1 FROM stock.inventory_lines WHERE inventory_id = i.id) THEN
    RAISE EXCEPTION 'Zatiaľ nie je spočítaná žiadna položka.' USING ERRCODE = 'P0422'; END IF;
  UPDATE stock.inventories SET status = 'review', submitted_at = now(), submitted_by = auth.uid() WHERE id = i.id;
  PERFORM fleet._notify(i.organization_id, 'stock.approve', 'stock_inventory', 'Inventúra čaká na schválenie', i.name, '/stock/inventories/' || i.id, 'stock_inv_submit:' || i.id || ':' || i.version, auth.uid());
END $$;

CREATE OR REPLACE FUNCTION stock.reopen_inventory(p_id uuid, p_lines uuid[], p_note text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE i stock.inventories;
BEGIN
  i := stock._inventory(p_id, 'stock.approve');
  IF i.status <> 'review' THEN RAISE EXCEPTION 'Prepočítať sa dá iba inventúra, ktorá čaká na schválenie.' USING ERRCODE = 'P0409'; END IF;
  UPDATE stock.inventories SET status = 'counting', decision_note = nullif(btrim(p_note), '') WHERE id = i.id;
  UPDATE stock.inventory_lines SET counted = NULL, recount = true WHERE inventory_id = i.id AND id = ANY (coalesce(p_lines, '{}'));
  PERFORM core.inbox_add(i.organization_id, i.submitted_by, 'stock_inventory', 'Inventúra vrátená na prepočítanie', i.name || coalesce(E'\n' || nullif(btrim(p_note), ''), ''), '/stock/inventories/' || i.id, 'stock_inv_reopen:' || i.id || ':' || i.version);
END $$;

-- Schválenie zapíše opravné pohyby. Neskontrolované riadky sa nemenia, kým ich schvaľovateľ výslovne nevyhlási za nenájdené.
CREATE OR REPLACE FUNCTION stock.approve_inventory(p_id uuid, p_version integer, p_missing_zero boolean, p_note text) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE i stock.inventories; l record; v_id uuid; v_amount numeric; n integer := 0; v_total numeric := 0;
BEGIN
  i := stock._inventory(p_id, 'stock.approve');
  IF i.status <> 'review' THEN RAISE EXCEPTION 'Inventúra nečaká na schválenie.' USING ERRCODE = 'P0409'; END IF;
  IF i.version <> p_version THEN RAISE EXCEPTION 'Inventúra sa medzitým zmenila. Obnovte stránku a skontrolujte rozdiely.' USING ERRCODE = 'P0409'; END IF;
  IF (SELECT s.separate_approver FROM stock.settings s WHERE s.organization_id = i.organization_id)
     AND EXISTS (SELECT 1 FROM stock.inventory_counts c JOIN stock.inventory_lines x ON x.id = c.line_id WHERE x.inventory_id = i.id AND c.created_by = auth.uid()) THEN
    RAISE EXCEPTION 'Rozdiely musí schváliť iná osoba, než ktorá počítala.' USING ERRCODE = 'P0403'; END IF;
  PERFORM set_config('app.stock_flow', 'on', true);
  -- Všetky dotknuté zásoby sa zamknú naraz v pevnom poradí.
  PERFORM stock._lock_balance(i.organization_id, i.warehouse_id, x.material_id) FROM (SELECT DISTINCT material_id FROM stock.inventory_lines WHERE inventory_id = i.id ORDER BY material_id) x;
  IF p_missing_zero THEN UPDATE stock.inventory_lines SET counted = 0, counted_at = now(), counted_by = auth.uid() WHERE inventory_id = i.id AND counted IS NULL; END IF;
  -- Prebytky pred mankami, aby sa materiál nájdený na inej pozícii ocenil priemernou cenou.
  FOR l IN SELECT x.*, x.counted - stock._qty_at(i.warehouse_id, x.material_id, x.location_id, x.counted_at) AS d FROM stock.inventory_lines x WHERE x.inventory_id = i.id AND x.counted IS NOT NULL
           ORDER BY (x.counted - stock._qty_at(i.warehouse_id, x.material_id, x.location_id, x.counted_at)) < 0, x.material_id, x.id LOOP
    v_id := NULL; v_amount := 0;
    IF l.d <> 0 THEN
      PERFORM set_config('app.stock_ctx', jsonb_strip_nulls(jsonb_build_object('inventory_id', i.id, 'location_id', l.location_id, 'reason', 'Inventúra: ' || i.name))::text, true);
      BEGIN
        v_id := stock._book(i.warehouse_id, l.material_id, l.d, NULL, 'adjustment', current_date, p_note, NULL, false);
      EXCEPTION WHEN SQLSTATE 'P0422' THEN
        RAISE EXCEPTION 'Položku % treba prepočítať, stav sa po počítaní zmenil. (%)', (SELECT m.code FROM stock.materials m WHERE m.id = l.material_id), SQLERRM USING ERRCODE = 'P0409';
      END;
      SELECT amount INTO v_amount FROM stock.movements WHERE id = v_id; n := n + 1; v_total := v_total + v_amount;
    END IF;
    UPDATE stock.inventory_lines SET diff = l.d, diff_value = v_amount, movement_id = v_id WHERE id = l.id;
  END LOOP;
  PERFORM set_config('app.stock_ctx', '', true); PERFORM set_config('app.stock_flow', '', true);
  UPDATE stock.inventories SET status = 'approved', decided_at = now(), decided_by = auth.uid(), decision_note = nullif(btrim(p_note), '') WHERE id = i.id;
  IF i.repeat_months IS NOT NULL THEN
    INSERT INTO stock.inventories (organization_id, warehouse_id, name, kind, scope, scope_category, scope_materials, scope_zone_id, scope_location_id, starts_on, deadline, blind, repeat_months, note)
    VALUES (i.organization_id, i.warehouse_id, i.name, i.kind, i.scope, i.scope_category, i.scope_materials, i.scope_zone_id, i.scope_location_id,
      (i.starts_on + make_interval(months => i.repeat_months))::date, (i.starts_on + make_interval(months => i.repeat_months))::date + (i.deadline - i.starts_on), i.blind, i.repeat_months, i.note) RETURNING id INTO v_id;
    INSERT INTO stock.inventory_workers SELECT organization_id, v_id, employee_id FROM stock.inventory_workers WHERE inventory_id = i.id;
  END IF;
  RETURN jsonb_build_object('corrections', n, 'value', v_total);
END $$;
CREATE OR REPLACE FUNCTION stock.cancel_inventory(p_id uuid, p_reason text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE i stock.inventories;
BEGIN
  i := stock._inventory(p_id, 'stock.manage');
  IF i.status IN ('approved', 'cancelled') THEN RAISE EXCEPTION 'Uzavretú inventúru nie je možné zrušiť.' USING ERRCODE = 'P0409'; END IF;
  IF length(btrim(coalesce(p_reason, ''))) < 3 THEN RAISE EXCEPTION 'Uveďte dôvod zrušenia.' USING ERRCODE = 'P0422'; END IF;
  UPDATE stock.inventories SET status = 'cancelled', decided_at = now(), decided_by = auth.uid(), decision_note = btrim(p_reason) WHERE id = i.id;
END $$;

-- ---------------------------------------------------------------------
-- Čítanie: QR, zoznamy na výber, upozornenia, návrh objednávok
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION stock.resolve_qr(p_token text) RETURNS TABLE (organization_id uuid, material_id uuid, location_id uuid, warehouse_id uuid) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT q.organization_id, q.material_id, q.location_id, l.warehouse_id FROM stock.qr_codes q LEFT JOIN stock.locations l ON l.id = q.location_id
  WHERE q.token = lower(p_token) AND core.has_permission(q.organization_id, 'stock.read')
$$;
-- Skladník nemá prístup k personálnym údajom ani k obsahu stavieb; na výdaj mu stačia mená a čísla.
CREATE OR REPLACE FUNCTION stock.people(p_org uuid) RETURNS TABLE (id uuid, name text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT e.id, e.last_name || ' ' || e.first_name FROM workforce.employees e WHERE e.organization_id = p_org AND e.is_active AND core.has_permission(p_org, 'stock.read') ORDER BY e.last_name, e.first_name
$$;
CREATE OR REPLACE FUNCTION stock.issue_projects(p_org uuid) RETURNS TABLE (id uuid, project_number text, name text, currency char(3)) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT p.id, p.project_number, p.name, p.currency FROM projects.projects p WHERE p.organization_id = p_org AND p.record_status = 'active' AND core.has_project_permission(p.id, 'stock.issue') ORDER BY p.project_number
$$;
CREATE OR REPLACE FUNCTION stock.person_name(p_org uuid, p_employee uuid) RETURNS text LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT e.last_name || ' ' || e.first_name FROM workforce.employees e WHERE e.id = p_employee AND e.organization_id = p_org
    AND (core.has_permission(p_org, 'stock.read') OR e.user_id = auth.uid())
$$;
CREATE OR REPLACE FUNCTION stock.user_name(p_org uuid, p_user uuid) RETURNS text LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT u.full_name FROM core.users u WHERE u.id = p_user AND (core.has_permission(p_org, 'stock.read') OR u.id = auth.uid())
$$;
CREATE OR REPLACE FUNCTION stock.project_label(p_org uuid, p_project uuid) RETURNS text LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT p.project_number || ' ' || p.name FROM projects.projects p WHERE p.id = p_project AND p.organization_id = p_org AND core.has_permission(p_org, 'stock.read')
$$;

CREATE OR REPLACE FUNCTION stock.suggestions(p_org uuid)
RETURNS TABLE (material_id uuid, code text, name text, unit text, supplier_id uuid, quantity numeric, min_quantity numeric, daily_avg numeric, days_left integer, on_order numeric, planned_need numeric, suggested numeric, unit_price numeric)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  WITH s AS (SELECT * FROM stock.settings WHERE organization_id = p_org AND core.has_permission(p_org, 'stock.read')),
  use AS (SELECT m.material_id, greatest(-sum(m.quantity), 0) / greatest(14, least(90, current_date - min(f.d))) AS avg
          FROM stock.movements m JOIN (SELECT material_id, min(movement_date) AS d FROM stock.movements WHERE organization_id = p_org GROUP BY 1) f ON f.material_id = m.material_id
          WHERE m.organization_id = p_org AND m.kind IN ('issue', 'return') AND m.movement_date > current_date - 90 GROUP BY m.material_id),
  bal AS (SELECT b.material_id, sum(b.quantity) AS q, sum(b.value) AS v FROM stock.balances b JOIN stock.warehouses w ON w.id = b.warehouse_id WHERE b.organization_id = p_org AND w.kind <> 'custody' GROUP BY 1),
  ord AS (SELECT l.material_id, sum(l.quantity - l.received_qty) AS q FROM procurement.purchase_order_lines l JOIN procurement.purchase_orders o ON o.id = l.order_id
          WHERE o.organization_id = p_org AND l.material_id IS NOT NULL AND o.status IN ('submitted', 'approved', 'partially_received') GROUP BY 1),
  need AS (SELECT x.material_id, sum(greatest(x.q - greatest(p.qty, 0), 0)) AS q FROM (
             SELECT n.project_id, n.material_id, sum(n.quantity) AS q FROM stock.needs n LEFT JOIN schedule.activities a ON a.id = n.activity_id, s
             WHERE n.organization_id = p_org AND n.record_status = 'active' AND coalesce(a.start_date, n.needed_on) <= current_date + s.horizon_days AND coalesce(a.status::text, '') NOT IN ('done', 'approved')
             GROUP BY 1, 2) x CROSS JOIN LATERAL stock._on_project(x.project_id, x.material_id) p GROUP BY 1)
  SELECT m.id, m.code, m.name, m.unit, m.supplier_id, coalesce(bal.q, 0), m.min_quantity, round(coalesce(use.avg, 0), 4),
    CASE WHEN use.avg > 0 THEN floor(coalesce(bal.q, 0) / use.avg)::integer END, coalesce(ord.q, 0), coalesce(need.q, 0),
    CASE WHEN m.item_type = 'consumable' OR m.min_quantity > 0 OR need.q > 0
         THEN ceil(greatest(m.min_quantity + greatest(coalesce(use.avg, 0) * s.horizon_days, coalesce(need.q, 0)) - coalesce(bal.q, 0) - coalesce(ord.q, 0), 0)) ELSE 0 END,
    coalesce(m.purchase_price, round(bal.v / nullif(bal.q, 0), 4))
  FROM stock.materials m CROSS JOIN s LEFT JOIN use ON use.material_id = m.id LEFT JOIN bal ON bal.material_id = m.id LEFT JOIN ord ON ord.material_id = m.id LEFT JOIN need ON need.material_id = m.id
  WHERE m.organization_id = p_org AND m.is_active ORDER BY m.code
$$;

-- Aktuálne upozornenia. Opisujú stav evidencie, neoznačujú vinníka.
CREATE OR REPLACE FUNCTION stock._alerts(p_org uuid) RETURNS TABLE (kind text, severity text, title text, detail text, link text, value numeric) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  WITH s AS (SELECT * FROM stock.settings WHERE organization_id = p_org),
  bal AS (SELECT b.material_id, sum(b.quantity) AS q, sum(b.value) AS v FROM stock.balances b JOIN stock.warehouses w ON w.id = b.warehouse_id WHERE b.organization_id = p_org AND w.kind <> 'custody' GROUP BY 1)
  SELECT CASE WHEN coalesce(bal.q, 0) = 0 THEN 'out_of_stock' ELSE 'below_minimum' END, CASE WHEN coalesce(bal.q, 0) = 0 THEN 'critical' ELSE 'warning' END,
    m.code || ' ' || m.name, format('Na sklade %s %s, minimum %s', trim_scale(coalesce(bal.q, 0)), m.unit, trim_scale(m.min_quantity)), '/stock/items/' || m.id, NULL::numeric
  FROM stock.materials m LEFT JOIN bal ON bal.material_id = m.id WHERE m.organization_id = p_org AND m.is_active AND m.min_quantity > 0 AND coalesce(bal.q, 0) < m.min_quantity
  UNION ALL
  SELECT 'unusual', 'warning', m.code || ' ' || m.name, format('Doklad %s: %s %s je výrazne viac než obvyklý výdaj (priemer %s)', v.doc_no, trim_scale(-v.quantity), m.unit, trim_scale(round(a.avg, 2))), '/stock/items/' || m.id, -v.amount
  FROM stock.movements v JOIN stock.materials m ON m.id = v.material_id CROSS JOIN s
  CROSS JOIN LATERAL (SELECT avg(-o.quantity) AS avg, count(*) AS n FROM stock.movements o WHERE o.organization_id = p_org AND o.material_id = v.material_id AND o.kind = 'issue' AND o.reverses_id IS NULL AND o.reversed_by_id IS NULL
                        AND o.seq < v.seq AND o.movement_date > v.movement_date - 180) a
  WHERE v.organization_id = p_org AND v.kind = 'issue' AND v.reverses_id IS NULL AND v.reversed_by_id IS NULL AND v.movement_date > current_date - 14 AND a.n >= 3 AND -v.quantity > a.avg * s.unusual_factor
  UNION ALL
  SELECT 'inventory_difference', 'critical', i.name, format('%s: rozdiel %s %s', m.name, trim_scale(l.diff), m.unit), '/stock/inventories/' || i.id, l.diff_value
  FROM stock.inventory_lines l JOIN stock.inventories i ON i.id = l.inventory_id JOIN stock.materials m ON m.id = l.material_id CROSS JOIN s
  WHERE i.organization_id = p_org AND i.status = 'approved' AND i.decided_at > now() - interval '30 days' AND abs(l.diff_value) >= s.inventory_diff_value AND l.diff <> 0
  UNION ALL
  SELECT 'unused', 'info', m.code || ' ' || m.name, format('Bez výdaja od %s', to_char(x.last_on, 'DD.MM.YYYY')), '/stock/items/' || m.id, bal.v
  FROM stock.materials m JOIN bal ON bal.material_id = m.id AND bal.q > 0 CROSS JOIN s
  CROSS JOIN LATERAL (SELECT coalesce(max(v.movement_date) FILTER (WHERE v.kind = 'issue' OR (v.kind = 'transfer')), min(v.movement_date)) AS last_on FROM stock.movements v WHERE v.material_id = m.id AND v.organization_id = p_org) x
  WHERE m.organization_id = p_org AND x.last_on < current_date - s.unused_days
  UNION ALL
  SELECT 'no_location', 'info', m.code || ' ' || m.name, format('%s: %s %s bez určenej pozície', w.name, trim_scale(b.quantity - coalesce(lb.q, 0)), m.unit), '/stock/items/' || m.id, NULL
  FROM stock.balances b JOIN stock.warehouses w ON w.id = b.warehouse_id JOIN stock.materials m ON m.id = b.material_id
  LEFT JOIN LATERAL (SELECT sum(x.quantity) AS q FROM stock.location_balances x WHERE x.warehouse_id = b.warehouse_id AND x.material_id = b.material_id) lb ON true
  WHERE b.organization_id = p_org AND w.kind <> 'custody' AND b.quantity > coalesce(lb.q, 0) AND EXISTS (SELECT 1 FROM stock.locations l WHERE l.warehouse_id = w.id AND l.is_active)
  UNION ALL
  SELECT 'inventory_missed', 'critical', i.name, CASE WHEN i.status = 'planned' THEN format('Mala sa začať %s', to_char(i.starts_on, 'DD.MM.YYYY')) ELSE format('Termín bol %s', to_char(i.deadline, 'DD.MM.YYYY')) END, '/stock/inventories/' || i.id, NULL
  FROM stock.inventories i WHERE i.organization_id = p_org AND ((i.status = 'planned' AND i.starts_on < current_date) OR (i.status IN ('counting', 'review') AND i.deadline < current_date))
  UNION ALL
  SELECT 'unconfirmed', 'warning', 'Doklad ' || v.doc_no, format('%s, %s %s: prevzatie na stavbe nie je potvrdené', m.name, trim_scale(-v.quantity), m.unit), '/stock/movements/' || v.id, -v.amount
  FROM stock.movements v JOIN stock.materials m ON m.id = v.material_id CROSS JOIN s
  WHERE v.organization_id = p_org AND v.kind = 'issue' AND v.request_id IS NOT NULL AND v.reverses_id IS NULL AND v.reversed_by_id IS NULL AND v.confirmed_at IS NULL AND v.movement_date <= current_date - s.confirm_days
  UNION ALL
  SELECT 'pending_approval', 'warning', 'Čaká na schválenie', format('%s, %s %s', m.name, trim_scale(r.quantity), m.unit), '/stock/approvals', NULL
  FROM stock.requests r JOIN stock.materials m ON m.id = r.material_id WHERE r.organization_id = p_org AND r.status = 'pending'
$$;
CREATE OR REPLACE FUNCTION stock.alerts(p_org uuid) RETURNS TABLE (kind text, severity text, title text, detail text, link text, value numeric) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT a.* FROM stock._alerts(p_org) a WHERE core.has_permission(p_org, 'stock.read')
    ORDER BY CASE a.severity WHEN 'critical' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END, a.kind, a.title
$$;
CREATE OR REPLACE FUNCTION stock.run_daily() RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE o uuid; v_lines text; n integer := 0;
BEGIN
  FOR o IN SELECT organization_id FROM stock.settings LOOP
    SELECT string_agg('• ' || a.title || ' – ' || a.detail, E'\n' ORDER BY a.kind, a.title) INTO v_lines FROM stock._alerts(o) a WHERE a.kind IN ('out_of_stock', 'below_minimum', 'inventory_missed', 'unconfirmed');
    -- Rovnaký zoznam sa neposiela dvakrát.
    IF v_lines IS NOT NULL THEN n := n + fleet._notify(o, 'stock.manage', 'stock_alert', 'Upozornenia skladu', v_lines, '/stock/alerts', 'stock_daily:' || o || ':' || md5(v_lines)); END IF;
  END LOOP;
  RETURN n;
END $$;

-- ---------------------------------------------------------------------
-- Súbory
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION stock.begin_upload(p_material uuid, p_kind text, p_request uuid, p_title text, p_file_name text, p_mime text, p_size bigint)
RETURNS TABLE (file_id uuid, storage_key text) LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE m stock.materials; v_id uuid := extensions.gen_random_uuid(); v_key text;
BEGIN
  SELECT * INTO m FROM stock.materials WHERE id = p_material;
  IF m.id IS NULL OR NOT core.has_permission(m.organization_id, 'stock.read') THEN RAISE EXCEPTION 'Položka neexistuje.' USING ERRCODE = 'P0404'; END IF;
  IF p_kind = 'movement' THEN
    IF NOT EXISTS (SELECT 1 FROM stock.requests r WHERE r.id = p_request AND r.material_id = m.id AND (r.created_by = auth.uid() OR core.has_permission(m.organization_id, 'stock.manage'))) THEN
      RAISE EXCEPTION 'Operácia, ku ktorej fotografia patrí, neexistuje.' USING ERRCODE = 'P0404'; END IF;
  ELSE PERFORM stock._need(m.organization_id, 'stock.manage'); END IF;
  v_key := format('org/%s/stock/%s/%s', m.organization_id, m.id, v_id);
  INSERT INTO stock.files (id, organization_id, material_id, kind, request_id, title, storage_key, file_name, mime_type, size_bytes, created_by)
  VALUES (v_id, m.organization_id, m.id, p_kind, CASE WHEN p_kind = 'movement' THEN p_request END, nullif(btrim(p_title), ''), v_key, btrim(p_file_name), lower(p_mime), p_size, auth.uid());
  RETURN QUERY SELECT v_id, v_key;
END $$;
CREATE OR REPLACE FUNCTION stock.finish_upload(p_file uuid, p_ok boolean) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  UPDATE stock.files SET status = CASE WHEN p_ok THEN 'ready' ELSE 'failed' END WHERE id = p_file AND created_by = auth.uid() AND status = 'pending';
  IF NOT FOUND THEN RAISE EXCEPTION 'Nahrávanie neexistuje alebo už bolo ukončené.' USING ERRCODE = 'P0409'; END IF;
END $$;
CREATE OR REPLACE FUNCTION stock.archive_file(p_file uuid) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE f stock.files;
BEGIN
  SELECT * INTO f FROM stock.files WHERE id = p_file;
  IF f.id IS NULL OR NOT core.has_permission(f.organization_id, 'stock.read') THEN RAISE EXCEPTION 'Súbor neexistuje.' USING ERRCODE = 'P0404'; END IF;
  PERFORM stock._need(f.organization_id, 'stock.manage');
  IF f.kind = 'movement' THEN RAISE EXCEPTION 'Doklad pohybu nie je možné odstrániť.' USING ERRCODE = 'P0409'; END IF;
  UPDATE stock.files SET record_status = 'archived' WHERE id = p_file;
END $$;

-- ---------------------------------------------------------------------
-- RLS a práva
-- ---------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['settings', 'zones', 'locations', 'location_balances', 'qr_codes', 'requests', 'inventories', 'inventory_workers', 'inventory_lines', 'inventory_counts', 'counters', 'needs', 'files'] LOOP
    EXECUTE format('ALTER TABLE stock.%I ENABLE ROW LEVEL SECURITY', t); END LOOP;
  FOREACH t IN ARRAY ARRAY['settings', 'zones', 'locations', 'location_balances', 'qr_codes', 'inventories', 'inventory_workers'] LOOP
    EXECUTE format('CREATE POLICY %I ON stock.%I FOR SELECT USING (core.has_permission(organization_id, ''stock.read''))', t || '_select', t); END LOOP;
  FOREACH t IN ARRAY ARRAY['zones', 'locations'] LOOP
    EXECUTE format('CREATE POLICY %I ON stock.%I FOR INSERT WITH CHECK (core.has_permission(organization_id, ''stock.manage''))', t || '_insert', t);
    EXECUTE format('CREATE POLICY %I ON stock.%I FOR UPDATE USING (core.has_permission(organization_id, ''stock.manage'')) WITH CHECK (core.has_permission(organization_id, ''stock.manage''))', t || '_update', t); END LOOP;
END $$;
CREATE POLICY settings_update ON stock.settings FOR UPDATE USING (core.has_permission(organization_id, 'stock.approve')) WITH CHECK (core.has_permission(organization_id, 'stock.approve'));
CREATE POLICY requests_select ON stock.requests FOR SELECT USING (core.has_permission(organization_id, 'stock.read')
  AND (created_by = auth.uid() OR core.has_permission(organization_id, 'stock.approve') OR core.has_permission(organization_id, 'stock.manage')));
CREATE POLICY files_select ON stock.files FOR SELECT USING (core.has_permission(organization_id, 'stock.read'));
CREATE POLICY needs_select ON stock.needs FOR SELECT USING (core.has_permission(organization_id, 'stock.read') AND (core.has_permission(organization_id, 'stock.manage') OR core.has_project_permission(project_id, 'stock.issue')));
CREATE POLICY needs_insert ON stock.needs FOR INSERT WITH CHECK (core.has_project_permission(project_id, 'stock.issue'));
CREATE POLICY needs_update ON stock.needs FOR UPDATE USING (core.has_project_permission(project_id, 'stock.issue')) WITH CHECK (core.has_project_permission(project_id, 'stock.issue'));
DROP POLICY movements_select ON stock.movements;
CREATE POLICY movements_select ON stock.movements FOR SELECT USING (
  core.has_permission(organization_id, 'stock.read')
  OR (project_id IS NOT NULL AND core.has_project_permission(project_id, 'cost.read'))
  OR EXISTS (SELECT 1 FROM workforce.employees e WHERE e.id = person_employee_id AND e.user_id = auth.uid()));
-- Príjemca bez prístupu k skladu vidí názov materiálu na svojom doklade.
CREATE OR REPLACE FUNCTION stock.my_receipt(p_id uuid) RETURNS TABLE (id uuid, doc_no text, movement_date date, material text, quantity numeric, unit text, warehouse text, project text, note text, issued_by text, confirmed_at timestamptz, can_confirm boolean, reversed boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT m.id, m.doc_no, m.movement_date, x.name, -m.quantity, x.unit, w.name, p.project_number || ' ' || p.name, m.note, u.full_name, m.confirmed_at, coalesce(stock.can_confirm(m), false), m.reversed_by_id IS NOT NULL
  FROM stock.movements m JOIN stock.materials x ON x.id = m.material_id JOIN stock.warehouses w ON w.id = m.warehouse_id LEFT JOIN projects.projects p ON p.id = m.project_id LEFT JOIN core.users u ON u.id = m.created_by
  WHERE m.id = p_id AND m.kind = 'issue' AND m.reverses_id IS NULL AND (core.has_permission(m.organization_id, 'stock.read') OR core.has_project_permission(m.project_id, 'stock.issue')
    OR EXISTS (SELECT 1 FROM workforce.employees e WHERE e.id = m.person_employee_id AND e.user_id = auth.uid()))
$$;

REVOKE ALL ON ALL TABLES IN SCHEMA stock FROM anon;
REVOKE ALL ON stock.settings, stock.zones, stock.locations, stock.location_balances, stock.qr_codes, stock.requests, stock.inventories, stock.inventory_workers, stock.inventory_lines, stock.inventory_counts,
  stock.counters, stock.needs, stock.files FROM authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA stock FROM PUBLIC, anon, authenticated;
GRANT SELECT ON stock.settings, stock.zones, stock.locations, stock.location_balances, stock.qr_codes, stock.requests, stock.inventories, stock.inventory_workers, stock.needs, stock.files TO authenticated;
GRANT INSERT (kind, gps_lat, gps_lng, keeper_employee_id), UPDATE (kind, gps_lat, gps_lng, keeper_employee_id) ON stock.warehouses TO authenticated;
GRANT INSERT (item_type, category, manufacturer, catalog_number, serial_number, purchase_price, supplier_id, project_id, default_location_id, technical_params, note, requires_approval),
  UPDATE (item_type, category, manufacturer, catalog_number, serial_number, purchase_price, supplier_id, project_id, default_location_id, technical_params, note, requires_approval) ON stock.materials TO authenticated;
GRANT INSERT (id, organization_id, warehouse_id, code, name), UPDATE (code, name, is_active) ON stock.zones TO authenticated;
GRANT INSERT (id, organization_id, warehouse_id, zone_id, rack, code, note), UPDATE (zone_id, rack, code, note, is_active) ON stock.locations TO authenticated;
GRANT UPDATE (approval_value, approve_writeoff, approve_complaint, separate_approver, inventory_diff_value, unusual_factor, unused_days, confirm_days, horizon_days) ON stock.settings TO authenticated;
GRANT INSERT (id, organization_id, project_id, material_id, activity_id, quantity, needed_on, note), UPDATE (activity_id, quantity, needed_on, note, record_status) ON stock.needs TO authenticated;
GRANT EXECUTE ON FUNCTION stock.flow_on(), stock.receive(uuid, uuid, numeric, numeric, date, text, text, text), stock.issue(uuid, uuid, numeric, uuid, text, date, text),
  stock.adjust(uuid, uuid, numeric, numeric, date, text), stock.reverse(uuid, text), stock.operate(uuid, uuid, jsonb), stock.decide(uuid, boolean, text), stock.cancel_request(uuid),
  stock.can_confirm(stock.movements), stock.confirm_issue(uuid), stock.my_receipt(uuid), stock.save_inventory(uuid, uuid, integer, jsonb), stock.start_inventory(uuid), stock.can_count(stock.inventories),
  stock.count_item(uuid, uuid, uuid, uuid, text, numeric, timestamptz, text), stock.inventory_lines_view(uuid), stock.line_counts(uuid, uuid), stock.inventory_lines_done(uuid, date, date, uuid), stock.submit_inventory(uuid), stock.reopen_inventory(uuid, uuid[], text),
  stock.approve_inventory(uuid, integer, boolean, text), stock.cancel_inventory(uuid, text), stock.resolve_qr(text), stock.people(uuid), stock.issue_projects(uuid), stock.person_name(uuid, uuid),
  stock.user_name(uuid, uuid), stock.project_label(uuid, uuid), stock.suggestions(uuid), stock.alerts(uuid), stock.begin_upload(uuid, text, uuid, text, text, text, bigint),
  stock.finish_upload(uuid, boolean), stock.archive_file(uuid) TO authenticated;
GRANT EXECUTE ON FUNCTION stock.flow_on(), stock.run_daily() TO service_role;

-- Sklad výpožičiek vzniká iba automaticky a nedá sa premeniť na bežný sklad.
CREATE OR REPLACE FUNCTION stock.guard_custody() RETURNS trigger LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF current_user = 'authenticated' AND (NEW.kind = 'custody' OR (TG_OP = 'UPDATE' AND OLD.kind = 'custody')) THEN
    RAISE EXCEPTION 'Sklad výpožičiek spravuje aplikácia.' USING ERRCODE = 'P0403'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_custody BEFORE INSERT OR UPDATE ON stock.warehouses FOR EACH ROW EXECUTE FUNCTION stock.guard_custody();

REVOKE ALL ON FUNCTION fleet.purchase_price(uuid) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION fleet.purchase_price(uuid) TO authenticated;
INSERT INTO core.schema_version (version) VALUES ('20261219003400') ON CONFLICT DO NOTHING;
