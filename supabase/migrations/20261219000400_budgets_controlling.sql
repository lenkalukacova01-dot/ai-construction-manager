-- =====================================================================
-- Etapa 3: položkový rozpočet (verzie, schvaľovanie), skutočné náklady
-- a ekonomické ukazovatele projektu.
--
-- Zásady:
--  * všetky peňažné sumy sú NUMERIC (nikdy float), súčty položiek sú
--    generované stĺpce zaokrúhlené na 2 desatinné miesta (ROUND HALF UP),
--  * schválený rozpočet je nemenný; zmena = nová verzia,
--  * na projekte je najviac jeden platný (schválený) rozpočet,
--  * ukazovatele počíta jediná deterministická funkcia v databáze.
-- =====================================================================

CREATE SCHEMA budgets;
CREATE SCHEMA controlling;

CREATE TYPE budgets.budget_status AS ENUM ('draft', 'approved', 'superseded');
CREATE TYPE budgets.cost_type AS ENUM ('material', 'labor', 'subcontract', 'equipment', 'other');
CREATE TYPE controlling.cost_source AS ENUM ('manual', 'invoice', 'timesheet', 'warehouse', 'import');

-- ---------------------------------------------------------------------
-- Oprávnenia pre skutočné náklady
-- ---------------------------------------------------------------------
INSERT INTO core.permissions (code, module, description, is_sensitive) VALUES
  ('cost.read.all',        'controlling', 'Čítať skutočné náklady všetkých projektov', true),
  ('cost.read.assigned',   'controlling', 'Čítať skutočné náklady pridelených projektov', true),
  ('cost.write.all',       'controlling', 'Zapisovať skutočné náklady všetkých projektov', true),
  ('cost.write.assigned',  'controlling', 'Zapisovať skutočné náklady pridelených projektov', true);

-- Vlastník má vždy všetky oprávnenia, aj tie, ktoré pribudnú neskôr.
INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, p.code FROM core.roles r CROSS JOIN core.permissions p
WHERE r.code = 'owner' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, x.code
FROM core.roles r
JOIN (VALUES
  ('project_manager', 'cost.read.assigned'), ('project_manager', 'cost.write.assigned'),
  ('project_manager', 'budget.approve.assigned'),
  ('site_manager', 'cost.read.assigned'), ('site_manager', 'cost.write.assigned'),
  ('accountant', 'cost.read.all'), ('accountant', 'cost.write.all')
) AS x (role_code, code) ON x.role_code = r.code AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- Rozpočty
-- ---------------------------------------------------------------------
CREATE TABLE budgets.budgets (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  version_no integer NOT NULL CHECK (version_no > 0),
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 200),
  status budgets.budget_status NOT NULL DEFAULT 'draft',
  notes text CHECK (notes IS NULL OR length(notes) <= 5000),
  approved_at timestamptz,
  approved_by uuid REFERENCES core.users (id),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  UNIQUE (project_id, version_no),
  UNIQUE (organization_id, project_id, id),
  CHECK ((status = 'draft') = (approved_at IS NULL))
);
-- Najviac jeden platný rozpočet na projekt.
CREATE UNIQUE INDEX budgets_one_approved_per_project ON budgets.budgets (project_id) WHERE status = 'approved';

CREATE TABLE budgets.budget_items (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  budget_id uuid NOT NULL,
  position integer NOT NULL DEFAULT 0 CHECK (position >= 0),
  code text NOT NULL CHECK (code ~ '^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$'),
  section text CHECK (section IS NULL OR length(section) <= 200),
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 500),
  unit text NOT NULL CHECK (length(btrim(unit)) BETWEEN 1 AND 20),
  quantity numeric(18,4) NOT NULL CHECK (quantity >= 0),
  unit_cost numeric(18,4) NOT NULL DEFAULT 0 CHECK (unit_cost >= 0),
  unit_price numeric(18,4) NOT NULL DEFAULT 0 CHECK (unit_price >= 0),
  cost_type budgets.cost_type NOT NULL DEFAULT 'other',
  total_cost numeric(18,2) GENERATED ALWAYS AS (round(quantity * unit_cost, 2)) STORED,
  total_price numeric(18,2) GENERATED ALWAYS AS (round(quantity * unit_price, 2)) STORED,
  note text CHECK (note IS NULL OR length(note) <= 2000),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id, budget_id)
    REFERENCES budgets.budgets (organization_id, project_id, id) ON DELETE CASCADE,
  UNIQUE (budget_id, code)
);
CREATE INDEX budget_items_budget_idx ON budgets.budget_items (budget_id, position, code);

-- ---------------------------------------------------------------------
-- Skutočné náklady
-- ---------------------------------------------------------------------
CREATE TABLE controlling.cost_entries (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  entry_date date NOT NULL CHECK (entry_date BETWEEN DATE '2000-01-01' AND DATE '2100-12-31'),
  -- Kód rozpočtovej položky; naprieč verziami rozpočtu sa páruje podľa kódu.
  budget_code text CHECK (budget_code IS NULL OR budget_code ~ '^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$'),
  cost_type budgets.cost_type NOT NULL,
  -- Záporná suma = dobropis. Nulová suma nedáva zmysel.
  amount numeric(18,2) NOT NULL CHECK (amount <> 0 AND abs(amount) < 1000000000000),
  currency char(3) NOT NULL DEFAULT 'EUR' CHECK (currency ~ '^[A-Z]{3}$'),
  supplier_name text CHECK (supplier_name IS NULL OR length(supplier_name) <= 300),
  document_number text CHECK (document_number IS NULL OR length(document_number) <= 100),
  description text NOT NULL CHECK (length(btrim(description)) BETWEEN 1 AND 1000),
  source controlling.cost_source NOT NULL DEFAULT 'manual',
  record_status core.record_status NOT NULL DEFAULT 'active',
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT
);
CREATE INDEX cost_entries_project_idx ON controlling.cost_entries (project_id, entry_date DESC) WHERE record_status = 'active';
CREATE INDEX cost_entries_code_idx ON controlling.cost_entries (project_id, budget_code) WHERE record_status = 'active';

-- ---------------------------------------------------------------------
-- Integritné triggery
-- ---------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['budgets.budgets', 'budgets.budget_items', 'controlling.cost_entries'] LOOP
    EXECUTE format('CREATE TRIGGER stamp_creator BEFORE INSERT ON %s FOR EACH ROW EXECUTE FUNCTION core.stamp_creator()', t);
    EXECUTE format('CREATE TRIGGER touch_row BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
    EXECUTE format('CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.audit_row()', t);
  END LOOP;
END $$;

-- Rozpočet: projekt sa nemení; stav a schválenie sa menia iba cez funkciu
-- budgets.approve_budget; schválený rozpočet je nemenný a nedá sa zmazať.
CREATE OR REPLACE FUNCTION budgets.guard_budget() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.status <> 'draft' AND coalesce(current_setting('app.budget_approval', true), '') <> 'on' THEN
      RAISE EXCEPTION 'Nový rozpočet musí byť v stave návrh.' USING ERRCODE = 'P0422';
    END IF;
    RETURN NEW;
  END IF;
  IF TG_OP = 'DELETE' THEN
    IF OLD.status <> 'draft' THEN
      RAISE EXCEPTION 'Schválený rozpočet nie je možné zmazať.' USING ERRCODE = 'P0409';
    END IF;
    RETURN OLD;
  END IF;
  IF NEW.project_id <> OLD.project_id OR NEW.version_no <> OLD.version_no THEN
    RAISE EXCEPTION 'Projekt ani číslo verzie rozpočtu nie je možné zmeniť.' USING ERRCODE = 'P0422';
  END IF;
  IF coalesce(current_setting('app.budget_approval', true), '') <> 'on' THEN
    IF NEW.status IS DISTINCT FROM OLD.status OR NEW.approved_at IS DISTINCT FROM OLD.approved_at
       OR NEW.approved_by IS DISTINCT FROM OLD.approved_by THEN
      RAISE EXCEPTION 'Stav rozpočtu sa mení iba schválením.' USING ERRCODE = 'P0403';
    END IF;
    IF OLD.status <> 'draft' THEN
      RAISE EXCEPTION 'Schválený rozpočet je uzamknutý. Vytvorte novú verziu.' USING ERRCODE = 'P0409';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_budget BEFORE INSERT OR UPDATE OR DELETE ON budgets.budgets
  FOR EACH ROW EXECUTE FUNCTION budgets.guard_budget();

CREATE OR REPLACE FUNCTION budgets.guard_budget_item() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE v_status budgets.budget_status;
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.budget_id <> OLD.budget_id THEN
    RAISE EXCEPTION 'Položku nie je možné presunúť do iného rozpočtu.' USING ERRCODE = 'P0422';
  END IF;
  SELECT b.status INTO v_status FROM budgets.budgets b WHERE b.id = coalesce(NEW.budget_id, OLD.budget_id);
  -- Pri kaskádovom mazaní návrhu rozpočtu už rodič neexistuje.
  IF v_status IS NOT NULL AND v_status <> 'draft' THEN
    RAISE EXCEPTION 'Položky schváleného rozpočtu nie je možné meniť. Vytvorte novú verziu.' USING ERRCODE = 'P0409';
  END IF;
  RETURN coalesce(NEW, OLD);
END $$;
CREATE TRIGGER guard_budget_item BEFORE INSERT OR UPDATE OR DELETE ON budgets.budget_items
  FOR EACH ROW EXECUTE FUNCTION budgets.guard_budget_item();

-- Náklad: projekt sa nemení, mena musí byť mena projektu (žiadne skryté prepočty kurzov).
CREATE OR REPLACE FUNCTION controlling.guard_cost_entry() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_currency char(3);
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.project_id <> OLD.project_id THEN
    RAISE EXCEPTION 'Náklad nie je možné presunúť na iný projekt.' USING ERRCODE = 'P0422';
  END IF;
  SELECT p.currency INTO v_currency FROM projects.projects p WHERE p.id = NEW.project_id;
  IF v_currency IS DISTINCT FROM NEW.currency THEN
    RAISE EXCEPTION 'Mena nákladu sa musí zhodovať s menou projektu (%).', v_currency USING ERRCODE = 'P0422';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_cost_entry BEFORE INSERT OR UPDATE ON controlling.cost_entries
  FOR EACH ROW EXECUTE FUNCTION controlling.guard_cost_entry();

-- ---------------------------------------------------------------------
-- Operácie s rozpočtom
-- ---------------------------------------------------------------------

-- Nová verzia rozpočtu, voliteľne kópia položiek z existujúcej verzie toho istého projektu.
CREATE OR REPLACE FUNCTION budgets.create_budget(p_project uuid, p_name text, p_copy_from uuid DEFAULT NULL)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  v_org uuid;
  v_id uuid := extensions.gen_random_uuid();
  v_no integer;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  SELECT organization_id INTO v_org FROM projects.projects WHERE id = p_project AND record_status = 'active';
  IF v_org IS NULL OR NOT core.has_project_permission(p_project, 'budget.write') THEN
    RAISE EXCEPTION 'Na úpravu rozpočtu tohto projektu nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF p_copy_from IS NOT NULL AND NOT EXISTS (
       SELECT 1 FROM budgets.budgets WHERE id = p_copy_from AND project_id = p_project) THEN
    RAISE EXCEPTION 'Zdrojová verzia rozpočtu nepatrí k tomuto projektu.' USING ERRCODE = 'P0422';
  END IF;
  -- Zámok na projekt zabráni súbežnému prideleniu rovnakého čísla verzie.
  PERFORM 1 FROM projects.projects WHERE id = p_project FOR UPDATE;
  SELECT coalesce(max(version_no), 0) + 1 INTO v_no FROM budgets.budgets WHERE project_id = p_project;

  INSERT INTO budgets.budgets (id, organization_id, project_id, version_no, name)
  VALUES (v_id, v_org, p_project, v_no, btrim(p_name));

  IF p_copy_from IS NOT NULL THEN
    INSERT INTO budgets.budget_items (organization_id, project_id, budget_id, position, code, section, name, unit,
                                      quantity, unit_cost, unit_price, cost_type, note)
    SELECT organization_id, project_id, v_id, position, code, section, name, unit,
           quantity, unit_cost, unit_price, cost_type, note
    FROM budgets.budget_items WHERE budget_id = p_copy_from;
  END IF;
  RETURN v_id;
END $$;

-- Schválenie: vyžaduje budget.approve (.all alebo .assigned + pridelenie),
-- predchádzajúci platný rozpočet sa označí ako nahradený.
CREATE OR REPLACE FUNCTION budgets.approve_budget(p_budget uuid, p_expected_version integer)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE b budgets.budgets;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  SELECT * INTO b FROM budgets.budgets WHERE id = p_budget FOR UPDATE;
  IF b.id IS NULL OR NOT core.has_project_permission(b.project_id, 'budget.read') THEN
    RAISE EXCEPTION 'Rozpočet neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF NOT core.has_project_permission(b.project_id, 'budget.approve') THEN
    RAISE EXCEPTION 'Na schválenie rozpočtu nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF b.version <> p_expected_version THEN
    RAISE EXCEPTION 'Rozpočet medzitým zmenil iný používateľ. Načítajte ho znova.' USING ERRCODE = 'P0409';
  END IF;
  IF b.status <> 'draft' THEN
    RAISE EXCEPTION 'Schváliť je možné iba návrh rozpočtu.' USING ERRCODE = 'P0409';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM budgets.budget_items WHERE budget_id = b.id) THEN
    RAISE EXCEPTION 'Prázdny rozpočet nie je možné schváliť.' USING ERRCODE = 'P0422';
  END IF;

  PERFORM set_config('app.budget_approval', 'on', true);
  UPDATE budgets.budgets SET status = 'superseded'
    WHERE project_id = b.project_id AND status = 'approved';
  UPDATE budgets.budgets SET status = 'approved', approved_at = now(), approved_by = auth.uid()
    WHERE id = b.id;
  PERFORM set_config('app.budget_approval', '', true);
END $$;

-- ---------------------------------------------------------------------
-- Ekonomické ukazovatele projektu
--
-- Definície (všetko v mene projektu, bez DPH):
--   P   = zmluvná cena projektu
--   PN  = plánované náklady = súčet total_cost položiek platného rozpočtu
--   RC  = rozpočtová predajná cena = súčet total_price položiek platného rozpočtu
--   SN  = skutočné náklady = súčet aktívnych nákladov projektu
--   plánovaná marža        = P - PN               (%: / P)
--   čerpanie rozpočtu %    = SN / PN * 100
--   odchýlka nákladov      = SN - PN              (kladná = prekročenie)
--   prognóza nákladov EAC  = Σ_kód max(PN_kód, SN_kód) + SN bez kódu
--                            + SN s kódom, ktorý v platnom rozpočte nie je
--   prognóza marže         = P - EAC              (%: / P)
-- Percentá sú zaokrúhlené na 2 desatinné miesta, pri nulovom menovateli NULL.
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION controlling.project_indicators(p_project uuid)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  v_project projects.projects;
  v_budget budgets.budgets;
  v_planned numeric(18,2) := 0;
  v_price numeric(18,2) := 0;
  v_actual numeric(18,2) := 0;
  v_eac numeric(18,2) := 0;
  v_unbudgeted numeric(18,2) := 0;
  v_by_type jsonb;
  v_items jsonb;
  v_margin numeric(18,2);
  v_forecast_margin numeric(18,2);
BEGIN
  SELECT * INTO v_project FROM projects.projects WHERE id = p_project AND record_status = 'active';
  IF v_project.id IS NULL OR NOT core.has_project_permission(p_project, 'controlling.read') THEN
    RAISE EXCEPTION 'Ekonomiku tohto projektu nemáte oprávnenie zobraziť.' USING ERRCODE = 'P0403';
  END IF;
  SELECT * INTO v_budget FROM budgets.budgets WHERE project_id = p_project AND status = 'approved';

  SELECT coalesce(sum(total_cost), 0), coalesce(sum(total_price), 0) INTO v_planned, v_price
  FROM budgets.budget_items WHERE budget_id = v_budget.id;

  SELECT coalesce(sum(amount), 0) INTO v_actual
  FROM controlling.cost_entries WHERE project_id = p_project AND record_status = 'active';

  -- Porovnanie po kódoch položiek.
  WITH plan AS (
    SELECT code, min(name) AS name, sum(total_cost) AS planned
    FROM budgets.budget_items WHERE budget_id = v_budget.id GROUP BY code
  ), act AS (
    SELECT budget_code AS code, sum(amount) AS actual
    FROM controlling.cost_entries
    WHERE project_id = p_project AND record_status = 'active' AND budget_code IS NOT NULL
    GROUP BY budget_code
  ), joined AS (
    SELECT coalesce(plan.code, act.code) AS code, plan.name,
           coalesce(plan.planned, 0)::numeric(18,2) AS planned, coalesce(act.actual, 0)::numeric(18,2) AS actual,
           plan.code IS NOT NULL AS in_budget
    FROM plan FULL JOIN act ON act.code = plan.code
  )
  SELECT
    coalesce(sum(CASE WHEN in_budget THEN greatest(planned, actual) ELSE actual END), 0),
    coalesce(sum(CASE WHEN in_budget THEN 0 ELSE actual END), 0),
    coalesce(jsonb_agg(jsonb_build_object(
      'code', code, 'name', name, 'in_budget', in_budget, 'planned_cost', planned, 'actual_cost', actual,
      'variance', actual - planned,
      'consumption_pct', CASE WHEN planned > 0 THEN round(actual / planned * 100, 2) END
    ) ORDER BY code), '[]'::jsonb)
  INTO v_eac, v_unbudgeted, v_items
  FROM joined;

  -- Náklady bez kódu idú do prognózy celou sumou.
  v_eac := v_eac + coalesce((SELECT sum(amount) FROM controlling.cost_entries
                             WHERE project_id = p_project AND record_status = 'active' AND budget_code IS NULL), 0);
  v_unbudgeted := v_unbudgeted + coalesce((SELECT sum(amount) FROM controlling.cost_entries
                             WHERE project_id = p_project AND record_status = 'active' AND budget_code IS NULL), 0);

  SELECT coalesce(jsonb_object_agg(t::text, jsonb_build_object(
           'planned_cost', coalesce(pl.planned, 0)::numeric(18,2),
           'actual_cost', coalesce(ac.actual, 0)::numeric(18,2))), '{}'::jsonb)
  INTO v_by_type
  FROM unnest(enum_range(NULL::budgets.cost_type)) AS t
  LEFT JOIN (SELECT cost_type, sum(total_cost) AS planned FROM budgets.budget_items
             WHERE budget_id = v_budget.id GROUP BY cost_type) pl ON pl.cost_type = t
  LEFT JOIN (SELECT cost_type, sum(amount) AS actual FROM controlling.cost_entries
             WHERE project_id = p_project AND record_status = 'active' GROUP BY cost_type) ac ON ac.cost_type = t;

  v_margin := CASE WHEN v_project.contract_value IS NOT NULL AND v_budget.id IS NOT NULL
                   THEN v_project.contract_value - v_planned END;
  v_forecast_margin := CASE WHEN v_project.contract_value IS NOT NULL THEN v_project.contract_value - v_eac END;

  RETURN jsonb_build_object(
    'project_id', v_project.id,
    'currency', v_project.currency,
    'contract_value', v_project.contract_value,
    'approved_budget_id', v_budget.id,
    'approved_budget_version', v_budget.version_no,
    'budget_price_total', CASE WHEN v_budget.id IS NOT NULL THEN v_price END,
    'contract_vs_budget_price', CASE WHEN v_budget.id IS NOT NULL AND v_project.contract_value IS NOT NULL
                                     THEN v_project.contract_value - v_price END,
    'planned_cost', CASE WHEN v_budget.id IS NOT NULL THEN v_planned END,
    'planned_margin', v_margin,
    'planned_margin_pct', CASE WHEN v_margin IS NOT NULL AND v_project.contract_value > 0
                               THEN round(v_margin / v_project.contract_value * 100, 2) END,
    'actual_cost', v_actual,
    'cost_variance', CASE WHEN v_budget.id IS NOT NULL THEN v_actual - v_planned END,
    'budget_consumption_pct', CASE WHEN v_planned > 0 THEN round(v_actual / v_planned * 100, 2) END,
    'unbudgeted_cost', v_unbudgeted,
    'forecast_cost', v_eac,
    'forecast_margin', v_forecast_margin,
    'forecast_margin_pct', CASE WHEN v_forecast_margin IS NOT NULL AND v_project.contract_value > 0
                                THEN round(v_forecast_margin / v_project.contract_value * 100, 2) END,
    'by_cost_type', v_by_type,
    'items', v_items
  );
END $$;

-- ---------------------------------------------------------------------
-- RLS
-- ---------------------------------------------------------------------
ALTER TABLE budgets.budgets ENABLE ROW LEVEL SECURITY;
ALTER TABLE budgets.budget_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE controlling.cost_entries ENABLE ROW LEVEL SECURITY;

CREATE POLICY budgets_select ON budgets.budgets FOR SELECT
  USING (core.has_project_permission(project_id, 'budget.read'));
-- Nový rozpočet vzniká iba cez budgets.create_budget (číslovanie verzií).
CREATE POLICY budgets_update ON budgets.budgets FOR UPDATE
  USING (core.has_project_permission(project_id, 'budget.write'))
  WITH CHECK (core.has_project_permission(project_id, 'budget.write'));
CREATE POLICY budgets_delete ON budgets.budgets FOR DELETE
  USING (core.has_project_permission(project_id, 'budget.write'));

CREATE POLICY budget_items_select ON budgets.budget_items FOR SELECT
  USING (core.has_project_permission(project_id, 'budget.read'));
CREATE POLICY budget_items_insert ON budgets.budget_items FOR INSERT
  WITH CHECK (core.has_project_permission(project_id, 'budget.write'));
CREATE POLICY budget_items_update ON budgets.budget_items FOR UPDATE
  USING (core.has_project_permission(project_id, 'budget.write'))
  WITH CHECK (core.has_project_permission(project_id, 'budget.write'));
CREATE POLICY budget_items_delete ON budgets.budget_items FOR DELETE
  USING (core.has_project_permission(project_id, 'budget.write'));

CREATE POLICY cost_entries_select ON controlling.cost_entries FOR SELECT
  USING (core.has_project_permission(project_id, 'cost.read'));
CREATE POLICY cost_entries_insert ON controlling.cost_entries FOR INSERT
  WITH CHECK (core.has_project_permission(project_id, 'cost.write'));
CREATE POLICY cost_entries_update ON controlling.cost_entries FOR UPDATE
  USING (core.has_project_permission(project_id, 'cost.write'))
  WITH CHECK (core.has_project_permission(project_id, 'cost.write'));
-- Náklady sa nemažú, iba archivujú (record_status), aby zostala stopa.

REVOKE ALL ON ALL TABLES IN SCHEMA budgets, controlling FROM anon, authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA budgets, controlling FROM PUBLIC, anon;
GRANT USAGE ON SCHEMA budgets, controlling TO authenticated, service_role;

GRANT SELECT, DELETE ON budgets.budgets TO authenticated;
GRANT UPDATE (name, notes) ON budgets.budgets TO authenticated;
GRANT SELECT, DELETE ON budgets.budget_items TO authenticated;
GRANT INSERT (id, organization_id, project_id, budget_id, position, code, section, name, unit, quantity, unit_cost,
              unit_price, cost_type, note) ON budgets.budget_items TO authenticated;
GRANT UPDATE (position, code, section, name, unit, quantity, unit_cost, unit_price, cost_type, note)
  ON budgets.budget_items TO authenticated;
GRANT SELECT ON controlling.cost_entries TO authenticated;
GRANT INSERT (id, organization_id, project_id, entry_date, budget_code, cost_type, amount, currency, supplier_name,
              document_number, description, source) ON controlling.cost_entries TO authenticated;
GRANT UPDATE (entry_date, budget_code, cost_type, amount, supplier_name, document_number, description, record_status)
  ON controlling.cost_entries TO authenticated;

GRANT EXECUTE ON FUNCTION budgets.create_budget(uuid, text, uuid), budgets.approve_budget(uuid, integer),
  controlling.project_indicators(uuid) TO authenticated;
