-- =====================================================================
-- MVP 2 / modul 4: sklad – sklady, katalóg materiálu, príjemky, výdajky na stavbu, inventúra.
--
--  * ocenenie zásob váženým aritmetickým priemerom (zákon o účtovníctve § 25 ods. 1 písm. a)),
--    v mene skladu (predvolená mena firmy pri založení skladu); množstvo NUMERIC(14,4), hodnota NUMERIC(14,2),
--  * výdaj ocení zásobu priemernou cenou: round(množstvo × hodnota / stav, 2);
--    výdaj celého zostatku vezme celú zostatkovú hodnotu (žiadne zvyšky po zaokrúhlení),
--  * záporný stav skladu nie je dovolený; každý pohyb zamyká riadok zásoby (súbežnosť),
--  * výdaj na stavbu vytvorí skutočný náklad stavby (zdroj 'warehouse'), ktorý sa mení iba stornom výdaja,
--  * pohyby sú nemenné; oprava = storno pohybu (výdaj kedykoľvek, príjem iba ak je posledným pohybom).
-- =====================================================================

CREATE SCHEMA stock;

CREATE TYPE stock.movement_kind AS ENUM ('receipt', 'issue', 'adjustment');

-- ---------------------------------------------------------------------
-- Oprávnenia
-- ---------------------------------------------------------------------
INSERT INTO core.permissions (code, module, description, is_sensitive) VALUES
  ('stock.read',           'stock', 'Vidieť sklady, zásoby a pohyby', false),
  ('stock.receive',        'stock', 'Zapisovať príjem materiálu na sklad', false),
  ('stock.issue.assigned', 'stock', 'Vydávať materiál na pridelené stavby', false),
  ('stock.issue.all',      'stock', 'Vydávať materiál na všetky stavby', false),
  ('stock.manage',         'stock', 'Spravovať sklady a katalóg, inventúra a storno pohybov', false);

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, p.code FROM core.roles r CROSS JOIN core.permissions p
WHERE r.code = 'owner' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, x.code FROM core.roles r
JOIN (VALUES
  ('warehouse', 'stock.read'), ('warehouse', 'stock.receive'), ('warehouse', 'stock.issue.all'), ('warehouse', 'stock.manage'),
  ('accountant', 'stock.read'), ('accountant', 'stock.manage'),
  ('project_manager', 'stock.read'), ('project_manager', 'stock.receive'), ('project_manager', 'stock.issue.assigned'),
  ('site_manager', 'stock.read'), ('site_manager', 'stock.receive'), ('site_manager', 'stock.issue.assigned'),
  ('foreman', 'stock.read'), ('foreman', 'stock.issue.assigned')
) AS x (role_code, code) ON x.role_code = r.code AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- Tabuľky
-- ---------------------------------------------------------------------
CREATE TABLE stock.warehouses (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE RESTRICT,
  code text NOT NULL CHECK (code ~ '^[A-Za-z0-9][A-Za-z0-9._/-]{0,19}$'),
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 200),
  address text CHECK (address IS NULL OR length(address) <= 300),
  -- Voliteľne sklad priamo na stavbe (napr. kontajner).
  project_id uuid,
  -- Mena ocenenia sa určí pri založení (predvolená mena firmy) a už sa nemení.
  currency char(3) NOT NULL DEFAULT 'EUR' CHECK (currency ~ '^[A-Z]{3}$'),
  is_active boolean NOT NULL DEFAULT true,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  UNIQUE (organization_id, id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX warehouses_code_uq ON stock.warehouses (organization_id, lower(code));

CREATE TABLE stock.materials (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE RESTRICT,
  code text NOT NULL CHECK (code ~ '^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$'),
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 200),
  unit text NOT NULL CHECK (length(btrim(unit)) BETWEEN 1 AND 20),
  cost_type budgets.cost_type NOT NULL DEFAULT 'material',
  -- Minimálna zásoba za celú firmu (upozornenie na doobjednanie).
  min_quantity numeric(14,4) NOT NULL DEFAULT 0 CHECK (min_quantity >= 0),
  is_active boolean NOT NULL DEFAULT true,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  UNIQUE (organization_id, id)
);
CREATE UNIQUE INDEX materials_code_uq ON stock.materials (organization_id, lower(code));

-- Stav zásoby: mení sa výhradne funkciami pohybov.
CREATE TABLE stock.balances (
  organization_id uuid NOT NULL,
  warehouse_id uuid NOT NULL,
  material_id uuid NOT NULL,
  quantity numeric(14,4) NOT NULL DEFAULT 0 CHECK (quantity >= 0),
  value numeric(14,2) NOT NULL DEFAULT 0 CHECK (value >= 0),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (warehouse_id, material_id),
  -- Bez množstva nemôže zostať hodnota (a naopak hodnota nesmie byť záporná).
  CHECK (quantity > 0 OR value = 0),
  FOREIGN KEY (organization_id, warehouse_id) REFERENCES stock.warehouses (organization_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (organization_id, material_id) REFERENCES stock.materials (organization_id, id) ON DELETE RESTRICT
);

CREATE TABLE stock.movements (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  seq bigserial NOT NULL,
  warehouse_id uuid NOT NULL,
  material_id uuid NOT NULL,
  kind stock.movement_kind NOT NULL,
  movement_date date NOT NULL CHECK (movement_date BETWEEN DATE '2000-01-01' AND DATE '2100-12-31'),
  -- Znamienko: + príjem do skladu, − výdaj zo skladu.
  quantity numeric(14,4) NOT NULL CHECK (quantity <> 0),
  amount numeric(14,2) NOT NULL,
  unit_cost numeric(14,4) GENERATED ALWAYS AS (round(abs(amount) / abs(quantity), 4)) STORED,
  currency char(3) NOT NULL,
  project_id uuid,
  budget_code text CHECK (budget_code IS NULL OR budget_code ~ '^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$'),
  supplier_name text CHECK (supplier_name IS NULL OR length(supplier_name) <= 300),
  document_number text CHECK (document_number IS NULL OR length(document_number) <= 100),
  note text CHECK (note IS NULL OR length(note) <= 1000),
  cost_entry_id uuid REFERENCES controlling.cost_entries (id),
  reverses_id uuid REFERENCES stock.movements (id),
  reversed_by_id uuid REFERENCES stock.movements (id),
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  CHECK ((quantity > 0 AND amount >= 0) OR (quantity < 0 AND amount <= 0)),
  CHECK (kind <> 'issue' OR reverses_id IS NOT NULL OR project_id IS NOT NULL),
  FOREIGN KEY (organization_id, warehouse_id) REFERENCES stock.warehouses (organization_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (organization_id, material_id) REFERENCES stock.materials (organization_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX movements_reverses_uq ON stock.movements (reverses_id) WHERE reverses_id IS NOT NULL;
CREATE INDEX movements_balance_idx ON stock.movements (warehouse_id, material_id, seq DESC);
CREATE INDEX movements_project_idx ON stock.movements (project_id, movement_date DESC) WHERE project_id IS NOT NULL;
CREATE INDEX movements_org_date_idx ON stock.movements (organization_id, movement_date DESC);

ALTER TABLE controlling.cost_entries ADD COLUMN stock_movement_id uuid;

-- ---------------------------------------------------------------------
-- Triggery
-- ---------------------------------------------------------------------
CREATE TRIGGER stamp_creator BEFORE INSERT ON stock.warehouses FOR EACH ROW EXECUTE FUNCTION core.stamp_creator();
CREATE TRIGGER touch_row BEFORE UPDATE ON stock.warehouses FOR EACH ROW EXECUTE FUNCTION core.touch_row();
CREATE TRIGGER stamp_creator BEFORE INSERT ON stock.materials FOR EACH ROW EXECUTE FUNCTION core.stamp_creator();
CREATE TRIGGER touch_row BEFORE UPDATE ON stock.materials FOR EACH ROW EXECUTE FUNCTION core.touch_row();
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['stock.warehouses', 'stock.materials', 'stock.movements'] LOOP
    EXECUTE format('CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.audit_row()', t);
  END LOOP;
END $$;

CREATE OR REPLACE FUNCTION stock.flow_on() RETURNS boolean LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT coalesce(current_setting('app.stock_flow', true), '') = 'on'
$$;

CREATE OR REPLACE FUNCTION stock.guard_warehouse() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    NEW.currency := coalesce((SELECT s.default_currency FROM core.organization_settings s
                               WHERE s.organization_id = NEW.organization_id), 'EUR');
  ELSIF NEW.organization_id <> OLD.organization_id OR NEW.currency <> OLD.currency THEN
    RAISE EXCEPTION 'Firmu ani menu skladu nie je možné zmeniť.' USING ERRCODE = 'P0422';
  END IF;
  IF TG_OP = 'UPDATE' AND NOT NEW.is_active AND OLD.is_active
     AND EXISTS (SELECT 1 FROM stock.balances b WHERE b.warehouse_id = NEW.id AND b.quantity > 0) THEN
    RAISE EXCEPTION 'Sklad so zásobou nie je možné zrušiť. Najprv ju vydajte alebo vyrovnajte inventúrou.' USING ERRCODE = 'P0409';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_warehouse BEFORE INSERT OR UPDATE ON stock.warehouses FOR EACH ROW EXECUTE FUNCTION stock.guard_warehouse();

CREATE OR REPLACE FUNCTION stock.guard_material() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NEW.organization_id <> OLD.organization_id THEN
    RAISE EXCEPTION 'Materiál nie je možné presunúť do inej firmy.' USING ERRCODE = 'P0422';
  END IF;
  -- Merná jednotka by po pohyboch zmenila význam historických množstiev.
  IF NEW.unit <> OLD.unit AND EXISTS (SELECT 1 FROM stock.movements m WHERE m.material_id = NEW.id) THEN
    RAISE EXCEPTION 'Mernú jednotku materiálu s pohybmi nie je možné zmeniť.' USING ERRCODE = 'P0409';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_material BEFORE UPDATE ON stock.materials FOR EACH ROW EXECUTE FUNCTION stock.guard_material();

-- Pohyby sú nemenné; jediná dovolená zmena je označenie storna, a to iba v rámci funkcie.
CREATE OR REPLACE FUNCTION stock.guard_movement() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF NOT stock.flow_on() THEN
    RAISE EXCEPTION 'Pohyby skladu sa zapisujú iba príjemkou, výdajkou, inventúrou alebo stornom.' USING ERRCODE = 'P0403';
  END IF;
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Pohyb skladu nie je možné zmazať. Použite storno.' USING ERRCODE = 'P0409';
  END IF;
  -- unit_cost je generovaný stĺpec, v BEFORE triggri ešte nie je vypočítaný.
  IF TG_OP = 'UPDATE' AND (to_jsonb(NEW) - 'reversed_by_id' - 'unit_cost') <> (to_jsonb(OLD) - 'reversed_by_id' - 'unit_cost') THEN
    RAISE EXCEPTION 'Pohyb skladu nie je možné upraviť. Použite storno.' USING ERRCODE = 'P0409';
  END IF;
  RETURN coalesce(NEW, OLD);
END $$;
CREATE TRIGGER guard_movement BEFORE INSERT OR UPDATE OR DELETE ON stock.movements
  FOR EACH ROW EXECUTE FUNCTION stock.guard_movement();

CREATE OR REPLACE FUNCTION stock.guard_balance() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF NOT stock.flow_on() THEN
    RAISE EXCEPTION 'Stav zásoby sa mení iba pohybmi skladu.' USING ERRCODE = 'P0403';
  END IF;
  NEW.updated_at := now();
  RETURN NEW;
END $$;
CREATE TRIGGER guard_balance BEFORE INSERT OR UPDATE ON stock.balances FOR EACH ROW EXECUTE FUNCTION stock.guard_balance();

-- Náklad stavby z výdajky sa mení iba stornom výdaja.
CREATE OR REPLACE FUNCTION controlling.guard_stock_cost() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF stock.flow_on() THEN
    RETURN NEW;
  END IF;
  IF (TG_OP = 'INSERT' AND (NEW.source = 'warehouse' OR NEW.stock_movement_id IS NOT NULL))
     OR (TG_OP = 'UPDATE' AND (OLD.source = 'warehouse' OR NEW.source = 'warehouse'
                               OR NEW.stock_movement_id IS DISTINCT FROM OLD.stock_movement_id)) THEN
    RAISE EXCEPTION 'Náklady zo skladu sa menia iba výdajkou alebo jej stornom.' USING ERRCODE = 'P0409';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_stock_cost BEFORE INSERT OR UPDATE ON controlling.cost_entries
  FOR EACH ROW EXECUTE FUNCTION controlling.guard_stock_cost();

-- ---------------------------------------------------------------------
-- Pohyby (jediná cesta k zmene zásob)
-- ---------------------------------------------------------------------
-- Uzamkne a vráti riadok zásoby (vytvorí prázdny, ak neexistuje). Volajú iba funkcie nižšie.
CREATE OR REPLACE FUNCTION stock._lock_balance(p_org uuid, p_wh uuid, p_mat uuid) RETURNS stock.balances
LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE b stock.balances;
BEGIN
  INSERT INTO stock.balances (organization_id, warehouse_id, material_id) VALUES (p_org, p_wh, p_mat)
    ON CONFLICT (warehouse_id, material_id) DO NOTHING;
  SELECT * INTO b FROM stock.balances WHERE warehouse_id = p_wh AND material_id = p_mat FOR UPDATE;
  RETURN b;
END $$;

-- Spoločné kontroly: prihlásenie, sklad a materiál tej istej firmy, aktívne, oprávnenie.
CREATE OR REPLACE FUNCTION stock._context(p_wh uuid, p_mat uuid, p_perm text, OUT wh stock.warehouses, OUT mat stock.materials,
                                          OUT currency char(3))
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  SELECT * INTO wh FROM stock.warehouses w WHERE w.id = p_wh;
  IF wh.id IS NULL OR NOT core.has_permission(wh.organization_id, 'stock.read') THEN
    RAISE EXCEPTION 'Sklad neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF p_perm IS NOT NULL AND NOT core.has_permission(wh.organization_id, p_perm) THEN
    RAISE EXCEPTION 'Na túto operáciu so skladom nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  SELECT * INTO mat FROM stock.materials m WHERE m.id = p_mat AND m.organization_id = wh.organization_id;
  IF mat.id IS NULL THEN
    RAISE EXCEPTION 'Materiál neexistuje v katalógu tejto firmy.' USING ERRCODE = 'P0404';
  END IF;
  currency := wh.currency;
END $$;

CREATE OR REPLACE FUNCTION stock.receive(p_wh uuid, p_mat uuid, p_qty numeric, p_unit_price numeric, p_date date,
                                         p_supplier text, p_document text, p_note text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE c record; b stock.balances; v_amount numeric(14,2); v_id uuid;
BEGIN
  SELECT * INTO c FROM stock._context(p_wh, p_mat, 'stock.receive');
  IF NOT (c.wh).is_active OR NOT (c.mat).is_active THEN
    RAISE EXCEPTION 'Sklad alebo materiál je neaktívny.' USING ERRCODE = 'P0409';
  END IF;
  IF p_qty IS NULL OR p_qty <= 0 OR p_unit_price IS NULL OR p_unit_price < 0 THEN
    RAISE EXCEPTION 'Množstvo musí byť kladné a cena nezáporná.' USING ERRCODE = 'P0422';
  END IF;
  IF p_date IS NULL OR p_date > current_date THEN
    RAISE EXCEPTION 'Dátum príjmu nemôže byť v budúcnosti.' USING ERRCODE = 'P0422';
  END IF;
  v_amount := round(p_qty * p_unit_price, 2);
  PERFORM set_config('app.stock_flow', 'on', true);
  b := stock._lock_balance((c.wh).organization_id, p_wh, p_mat);
  UPDATE stock.balances SET quantity = quantity + p_qty, value = value + v_amount WHERE warehouse_id = p_wh AND material_id = p_mat;
  INSERT INTO stock.movements (organization_id, warehouse_id, material_id, kind, movement_date, quantity, amount, currency,
                               supplier_name, document_number, note, created_by)
  VALUES ((c.wh).organization_id, p_wh, p_mat, 'receipt', p_date, p_qty, v_amount, c.currency,
          nullif(btrim(p_supplier), ''), nullif(btrim(p_document), ''), nullif(btrim(p_note), ''), auth.uid())
  RETURNING id INTO v_id;
  PERFORM set_config('app.stock_flow', '', true);
  RETURN v_id;
END $$;

-- Ocenenie výdaja priemernou cenou; výdaj celého stavu vezme celú hodnotu.
CREATE OR REPLACE FUNCTION stock._issue_value(b stock.balances, p_qty numeric) RETURNS numeric
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
  SELECT CASE WHEN p_qty = b.quantity THEN b.value ELSE round(p_qty * b.value / b.quantity, 2) END
$$;

CREATE OR REPLACE FUNCTION stock.issue(p_wh uuid, p_mat uuid, p_qty numeric, p_project uuid, p_budget_code text,
                                       p_date date, p_note text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE c record; b stock.balances; v_amount numeric(14,2); v_id uuid; v_cost uuid; prj projects.projects;
BEGIN
  SELECT * INTO c FROM stock._context(p_wh, p_mat, NULL);
  SELECT * INTO prj FROM projects.projects p WHERE p.id = p_project AND p.organization_id = (c.wh).organization_id;
  IF prj.id IS NULL OR prj.record_status <> 'active' THEN
    RAISE EXCEPTION 'Stavba neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF NOT core.has_project_permission(p_project, 'stock.issue') THEN
    RAISE EXCEPTION 'Na výdaj materiálu na túto stavbu nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF prj.currency <> c.currency THEN
    RAISE EXCEPTION 'Stavba je v mene %, sklad oceňuje v %. Výdaj s prepočtom mien zatiaľ nie je podporený.',
      prj.currency, c.currency USING ERRCODE = 'P0422';
  END IF;
  IF p_qty IS NULL OR p_qty <= 0 THEN
    RAISE EXCEPTION 'Množstvo musí byť kladné.' USING ERRCODE = 'P0422';
  END IF;
  IF p_date IS NULL OR p_date > current_date THEN
    RAISE EXCEPTION 'Dátum výdaja nemôže byť v budúcnosti.' USING ERRCODE = 'P0422';
  END IF;
  IF p_budget_code IS NOT NULL AND p_budget_code !~ '^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$' THEN
    RAISE EXCEPTION 'Neplatný kód položky rozpočtu.' USING ERRCODE = 'P0422';
  END IF;
  PERFORM set_config('app.stock_flow', 'on', true);
  b := stock._lock_balance((c.wh).organization_id, p_wh, p_mat);
  IF b.quantity < p_qty THEN
    RAISE EXCEPTION 'Na sklade je iba % % materiálu %.', trim_scale(b.quantity), (c.mat).unit, (c.mat).name USING ERRCODE = 'P0422';
  END IF;
  v_amount := stock._issue_value(b, p_qty);
  UPDATE stock.balances SET quantity = quantity - p_qty, value = value - v_amount WHERE warehouse_id = p_wh AND material_id = p_mat;
  v_id := extensions.gen_random_uuid();
  IF v_amount <> 0 THEN
    INSERT INTO controlling.cost_entries (organization_id, project_id, entry_date, budget_code, cost_type, amount, currency,
                                          supplier_name, document_number, description, source, stock_movement_id)
    VALUES (prj.organization_id, p_project, p_date, p_budget_code, (c.mat).cost_type, v_amount, prj.currency,
            (c.wh).name, NULL, format('Výdaj zo skladu: %s × %s %s', (c.mat).name, trim_scale(p_qty), (c.mat).unit), 'warehouse', v_id)
    RETURNING id INTO v_cost;
  END IF;
  INSERT INTO stock.movements (id, organization_id, warehouse_id, material_id, kind, movement_date, quantity, amount, currency,
                               project_id, budget_code, note, cost_entry_id, created_by)
  VALUES (v_id, (c.wh).organization_id, p_wh, p_mat, 'issue', p_date, -p_qty, -v_amount, c.currency,
          p_project, p_budget_code, nullif(btrim(p_note), ''), v_cost, auth.uid());
  PERFORM set_config('app.stock_flow', '', true);
  RETURN v_id;
END $$;

-- Inventúra: nastaví skutočne napočítaný stav. Prebytok sa ocení priemernou cenou
-- (pri nulovom stave zadanou cenou), manko odíde v priemernej cene.
CREATE OR REPLACE FUNCTION stock.adjust(p_wh uuid, p_mat uuid, p_counted numeric, p_unit_price numeric, p_date date, p_note text)
RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE c record; b stock.balances; v_diff numeric(14,4); v_amount numeric(14,2); v_id uuid;
BEGIN
  SELECT * INTO c FROM stock._context(p_wh, p_mat, 'stock.manage');
  IF p_counted IS NULL OR p_counted < 0 THEN
    RAISE EXCEPTION 'Napočítané množstvo nemôže byť záporné.' USING ERRCODE = 'P0422';
  END IF;
  IF p_date IS NULL OR p_date > current_date THEN
    RAISE EXCEPTION 'Dátum inventúry nemôže byť v budúcnosti.' USING ERRCODE = 'P0422';
  END IF;
  IF p_note IS NULL OR length(btrim(p_note)) < 3 THEN
    RAISE EXCEPTION 'Uveďte dôvod inventúrneho rozdielu.' USING ERRCODE = 'P0422';
  END IF;
  PERFORM set_config('app.stock_flow', 'on', true);
  b := stock._lock_balance((c.wh).organization_id, p_wh, p_mat);
  v_diff := p_counted - b.quantity;
  IF v_diff = 0 THEN
    RAISE EXCEPTION 'Napočítaný stav sa zhoduje so stavom v evidencii.' USING ERRCODE = 'P0422';
  ELSIF v_diff > 0 THEN
    IF b.quantity > 0 THEN
      v_amount := round(v_diff * b.value / b.quantity, 2);
    ELSIF p_unit_price IS NULL OR p_unit_price < 0 THEN
      RAISE EXCEPTION 'Sklad je prázdny, zadajte cenu prebytku za jednotku.' USING ERRCODE = 'P0422';
    ELSE
      v_amount := round(v_diff * p_unit_price, 2);
    END IF;
  ELSE
    v_amount := -stock._issue_value(b, -v_diff);
  END IF;
  UPDATE stock.balances SET quantity = p_counted, value = value + v_amount WHERE warehouse_id = p_wh AND material_id = p_mat;
  INSERT INTO stock.movements (organization_id, warehouse_id, material_id, kind, movement_date, quantity, amount, currency, note, created_by)
  VALUES ((c.wh).organization_id, p_wh, p_mat, 'adjustment', p_date, v_diff, v_amount, c.currency, btrim(p_note), auth.uid())
  RETURNING id INTO v_id;
  PERFORM set_config('app.stock_flow', '', true);
  RETURN v_id;
END $$;

-- Storno pohybu: výdaj vráti presne vydané množstvo a hodnotu a archivuje náklad stavby;
-- príjem alebo inventúru možno stornovať iba ako posledný pohyb danej zásoby.
CREATE OR REPLACE FUNCTION stock.reverse(p_id uuid, p_reason text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE m stock.movements; c record; b stock.balances; v_id uuid; v_last uuid;
BEGIN
  SELECT * INTO m FROM stock.movements WHERE id = p_id;
  IF m.id IS NULL THEN
    RAISE EXCEPTION 'Pohyb neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  SELECT * INTO c FROM stock._context(m.warehouse_id, m.material_id, 'stock.manage');
  IF p_reason IS NULL OR length(btrim(p_reason)) < 3 THEN
    RAISE EXCEPTION 'Uveďte dôvod storna.' USING ERRCODE = 'P0422';
  END IF;
  PERFORM set_config('app.stock_flow', 'on', true);
  b := stock._lock_balance(m.organization_id, m.warehouse_id, m.material_id);
  -- Stav pohybu čítame až po zámku zásoby (súbežné storno toho istého pohybu).
  SELECT * INTO m FROM stock.movements WHERE id = p_id;
  IF m.reverses_id IS NOT NULL THEN
    RAISE EXCEPTION 'Storno pohybu nie je možné stornovať.' USING ERRCODE = 'P0409';
  END IF;
  IF m.reversed_by_id IS NOT NULL THEN
    RAISE EXCEPTION 'Pohyb už bol stornovaný.' USING ERRCODE = 'P0409';
  END IF;
  IF m.kind <> 'issue' THEN
    SELECT id INTO v_last FROM stock.movements
     WHERE warehouse_id = m.warehouse_id AND material_id = m.material_id ORDER BY seq DESC LIMIT 1;
    IF v_last <> m.id THEN
      RAISE EXCEPTION 'Príjem alebo inventúru možno stornovať, iba ak po nich nenasledoval ďalší pohyb tohto materiálu.'
        USING ERRCODE = 'P0409';
    END IF;
  END IF;
  IF b.quantity - m.quantity < 0 OR b.value - m.amount < 0 THEN
    RAISE EXCEPTION 'Storno by spôsobilo záporný stav skladu.' USING ERRCODE = 'P0409';
  END IF;
  UPDATE stock.balances SET quantity = quantity - m.quantity, value = CASE WHEN quantity - m.quantity = 0 THEN 0 ELSE value - m.amount END
   WHERE warehouse_id = m.warehouse_id AND material_id = m.material_id;
  INSERT INTO stock.movements (organization_id, warehouse_id, material_id, kind, movement_date, quantity, amount, currency,
                               project_id, budget_code, note, reverses_id, created_by)
  VALUES (m.organization_id, m.warehouse_id, m.material_id, m.kind, current_date, -m.quantity, -m.amount, m.currency,
          m.project_id, m.budget_code, 'Storno: ' || btrim(p_reason), m.id, auth.uid())
  RETURNING id INTO v_id;
  UPDATE stock.movements SET reversed_by_id = v_id WHERE id = m.id;
  IF m.cost_entry_id IS NOT NULL THEN
    UPDATE controlling.cost_entries SET record_status = 'archived' WHERE id = m.cost_entry_id;
  END IF;
  PERFORM set_config('app.stock_flow', '', true);
  RETURN v_id;
END $$;

-- ---------------------------------------------------------------------
-- RLS a práva
-- ---------------------------------------------------------------------
ALTER TABLE stock.warehouses ENABLE ROW LEVEL SECURITY;
ALTER TABLE stock.materials ENABLE ROW LEVEL SECURITY;
ALTER TABLE stock.balances ENABLE ROW LEVEL SECURITY;
ALTER TABLE stock.movements ENABLE ROW LEVEL SECURITY;

CREATE POLICY warehouses_select ON stock.warehouses FOR SELECT USING (core.has_permission(organization_id, 'stock.read'));
CREATE POLICY warehouses_insert ON stock.warehouses FOR INSERT WITH CHECK (core.has_permission(organization_id, 'stock.manage'));
CREATE POLICY warehouses_update ON stock.warehouses FOR UPDATE USING (core.has_permission(organization_id, 'stock.manage'))
  WITH CHECK (core.has_permission(organization_id, 'stock.manage'));
CREATE POLICY materials_select ON stock.materials FOR SELECT USING (core.has_permission(organization_id, 'stock.read'));
CREATE POLICY materials_insert ON stock.materials FOR INSERT WITH CHECK (core.has_permission(organization_id, 'stock.manage'));
CREATE POLICY materials_update ON stock.materials FOR UPDATE USING (core.has_permission(organization_id, 'stock.manage'))
  WITH CHECK (core.has_permission(organization_id, 'stock.manage'));
CREATE POLICY balances_select ON stock.balances FOR SELECT USING (core.has_permission(organization_id, 'stock.read'));
-- Pohyby vidí skladová rola; kto vidí náklady stavby, vidí aj výdaje na ňu.
CREATE POLICY movements_select ON stock.movements FOR SELECT USING (
  core.has_permission(organization_id, 'stock.read')
  OR (project_id IS NOT NULL AND core.has_project_permission(project_id, 'cost.read')));

REVOKE ALL ON ALL TABLES IN SCHEMA stock FROM anon, authenticated;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA stock FROM anon, authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA stock FROM PUBLIC, anon;
GRANT USAGE ON SCHEMA stock TO authenticated, service_role;
GRANT SELECT ON stock.warehouses, stock.materials, stock.balances, stock.movements TO authenticated;
GRANT INSERT (id, organization_id, code, name, address, project_id) ON stock.warehouses TO authenticated;
GRANT UPDATE (code, name, address, project_id, is_active) ON stock.warehouses TO authenticated;
GRANT INSERT (id, organization_id, code, name, unit, cost_type, min_quantity) ON stock.materials TO authenticated;
GRANT UPDATE (code, name, unit, cost_type, min_quantity, is_active) ON stock.materials TO authenticated;
GRANT EXECUTE ON FUNCTION stock.flow_on(), stock.receive(uuid, uuid, numeric, numeric, date, text, text, text),
  stock.issue(uuid, uuid, numeric, uuid, text, date, text), stock.adjust(uuid, uuid, numeric, numeric, date, text),
  stock.reverse(uuid, text) TO authenticated;
