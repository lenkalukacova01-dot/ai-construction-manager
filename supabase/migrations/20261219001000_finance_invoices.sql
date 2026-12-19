-- =====================================================================
-- MVP 2 / modul 3: faktúry (prijaté a vydané), úhrady a cash flow.
--
--  * sumy sú NUMERIC; základ riadku = round(množstvo × jednotková cena, 2),
--    DPH sa počíta zo súčtu základov za každú sadzbu (rekapitulácia DPH), zaokrúhlená na centy,
--  * prenesenie daňovej povinnosti (§ 69 ods. 12 zákona o DPH – stavebné práce) a oslobodené
--    plnenie: DPH na faktúre je 0 a sadzba riadku musí byť 0,
--  * schválená prijatá faktúra sa premietne do skutočných nákladov stavby (bez DPH),
--    vystavená faktúra dostane číslo z nemennej číselnej rady (bez medzier),
--  * schválené/vystavené faktúry sú uzamknuté; storno vráti náklady (archivuje ich),
--  * úhrady nesmú prekročiť sumu faktúry; stav úhrady sa počíta,
--  * duplicitná prijatá faktúra (rovnaký dodávateľ a číslo) je odmietnutá.
-- =====================================================================

CREATE SCHEMA finance;

CREATE TYPE finance.invoice_direction AS ENUM ('received', 'issued');
CREATE TYPE finance.invoice_status AS ENUM ('draft', 'approved', 'cancelled');
CREATE TYPE finance.vat_mode AS ENUM ('standard', 'reverse_charge', 'exempt');
CREATE TYPE finance.payment_method AS ENUM ('bank', 'cash', 'card', 'offset');

-- ---------------------------------------------------------------------
-- Oprávnenia
-- ---------------------------------------------------------------------
INSERT INTO core.permissions (code, module, description, is_sensitive) VALUES
  ('invoice.read.assigned',    'finance', 'Vidieť faktúry pridelených stavieb', true),
  ('invoice.read.all',         'finance', 'Vidieť všetky faktúry', true),
  ('invoice.write.assigned',   'finance', 'Zadávať faktúry pridelených stavieb', true),
  ('invoice.write.all',        'finance', 'Zadávať všetky faktúry', true),
  ('invoice.approve.assigned', 'finance', 'Schvaľovať prijaté a vystavovať faktúry pridelených stavieb', true),
  ('invoice.approve.all',      'finance', 'Schvaľovať prijaté a vystavovať všetky faktúry', true),
  ('invoice.pay',              'finance', 'Zapisovať úhrady faktúr', true);

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, p.code FROM core.roles r CROSS JOIN core.permissions p
WHERE r.code = 'owner' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, x.code FROM core.roles r
JOIN (VALUES
  ('accountant', 'invoice.read.all'), ('accountant', 'invoice.write.all'), ('accountant', 'invoice.approve.all'),
  ('accountant', 'invoice.pay'),
  ('project_manager', 'invoice.read.assigned'), ('project_manager', 'invoice.write.assigned'),
  ('project_manager', 'invoice.approve.assigned'),
  ('site_manager', 'invoice.read.assigned'), ('site_manager', 'invoice.write.assigned')
) AS x (role_code, code) ON x.role_code = r.code AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- Tabuľky
-- ---------------------------------------------------------------------
CREATE TABLE finance.invoices (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE RESTRICT,
  project_id uuid NOT NULL,
  direction finance.invoice_direction NOT NULL,
  -- prijatá: číslo dodávateľa (povinné); vystavená: pridelí sa pri vystavení
  number text CHECK (number IS NULL OR length(btrim(number)) BETWEEN 1 AND 40),
  partner_name text NOT NULL CHECK (length(btrim(partner_name)) BETWEEN 2 AND 200),
  partner_ico text CHECK (partner_ico IS NULL OR partner_ico ~ '^[0-9]{8}$'),
  partner_dic text CHECK (partner_dic IS NULL OR partner_dic ~ '^[0-9]{10}$'),
  partner_ic_dph text CHECK (partner_ic_dph IS NULL OR partner_ic_dph ~ '^[A-Z]{2}[0-9A-Z]{2,12}$'),
  issue_date date NOT NULL,
  tax_point_date date NOT NULL,
  due_date date NOT NULL,
  currency char(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  vat_mode finance.vat_mode NOT NULL DEFAULT 'standard',
  variable_symbol text CHECK (variable_symbol IS NULL OR variable_symbol ~ '^[0-9]{1,10}$'),
  note text CHECK (note IS NULL OR length(note) <= 2000),
  status finance.invoice_status NOT NULL DEFAULT 'draft',
  approved_at timestamptz,
  approved_by uuid REFERENCES core.users (id),
  cancelled_at timestamptz,
  cancel_reason text CHECK (cancel_reason IS NULL OR length(cancel_reason) <= 500),
  total_net numeric(14,2) NOT NULL DEFAULT 0,
  total_vat numeric(14,2) NOT NULL DEFAULT 0,
  total_gross numeric(14,2) NOT NULL DEFAULT 0,
  paid_amount numeric(14,2) NOT NULL DEFAULT 0,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  UNIQUE (organization_id, id),
  CHECK (due_date >= issue_date),
  CHECK (direction = 'issued' OR number IS NOT NULL),
  CHECK (status = 'draft' OR number IS NOT NULL),
  CHECK ((status = 'draft') = (approved_at IS NULL)),
  CHECK ((status = 'cancelled') = (cancelled_at IS NOT NULL)),
  CHECK (total_gross = total_net + total_vat),
  CHECK (paid_amount >= 0 AND paid_amount <= total_gross)
);
CREATE INDEX invoices_project_idx ON finance.invoices (project_id, issue_date DESC);
CREATE INDEX invoices_org_due_idx ON finance.invoices (organization_id, direction, due_date) WHERE status = 'approved';
-- Duplicitná prijatá faktúra: rovnaký dodávateľ (IČO, inak názov) a číslo.
CREATE UNIQUE INDEX invoices_received_uq ON finance.invoices
  (organization_id, coalesce(partner_ico, lower(btrim(partner_name))), lower(btrim(number)))
  WHERE direction = 'received' AND status <> 'cancelled';
CREATE UNIQUE INDEX invoices_issued_number_uq ON finance.invoices (organization_id, number) WHERE direction = 'issued' AND number IS NOT NULL;

CREATE TABLE finance.invoice_lines (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  invoice_id uuid NOT NULL,
  position integer NOT NULL DEFAULT 0,
  description text NOT NULL CHECK (length(btrim(description)) BETWEEN 1 AND 500),
  quantity numeric(14,4) NOT NULL CHECK (quantity <> 0),
  unit text NOT NULL DEFAULT 'ks' CHECK (length(btrim(unit)) BETWEEN 1 AND 20),
  unit_price numeric(14,4) NOT NULL CHECK (unit_price >= 0),
  vat_rate numeric(4,1) NOT NULL CHECK (vat_rate IN (0, 5, 19, 23)),
  budget_code text CHECK (budget_code IS NULL OR budget_code ~ '^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$'),
  cost_type budgets.cost_type NOT NULL DEFAULT 'material',
  net_amount numeric(14,2) GENERATED ALWAYS AS (round(quantity * unit_price, 2)) STORED,
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, invoice_id) REFERENCES finance.invoices (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX invoice_lines_invoice_idx ON finance.invoice_lines (invoice_id, position);

CREATE TABLE finance.payments (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  invoice_id uuid NOT NULL,
  paid_on date NOT NULL,
  amount numeric(14,2) NOT NULL CHECK (amount > 0),
  method finance.payment_method NOT NULL DEFAULT 'bank',
  note text CHECK (note IS NULL OR length(note) <= 500),
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, invoice_id) REFERENCES finance.invoices (organization_id, id) ON DELETE RESTRICT
);
CREATE INDEX payments_invoice_idx ON finance.payments (invoice_id);
CREATE INDEX payments_org_date_idx ON finance.payments (organization_id, paid_on);

-- Číselná rada vystavených faktúr: jedna za firmu a rok, bez medzier (zamyká sa riadok).
CREATE TABLE finance.number_series (
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE RESTRICT,
  year integer NOT NULL CHECK (year BETWEEN 2000 AND 2100),
  last_no integer NOT NULL DEFAULT 0 CHECK (last_no >= 0),
  PRIMARY KEY (organization_id, year)
);

ALTER TABLE controlling.cost_entries ADD COLUMN invoice_id uuid REFERENCES finance.invoices (id);
CREATE INDEX cost_entries_invoice_idx ON controlling.cost_entries (invoice_id) WHERE invoice_id IS NOT NULL;

-- ---------------------------------------------------------------------
-- Triggery
-- ---------------------------------------------------------------------
CREATE TRIGGER stamp_creator BEFORE INSERT ON finance.invoices FOR EACH ROW EXECUTE FUNCTION core.stamp_creator();
CREATE TRIGGER touch_row BEFORE UPDATE ON finance.invoices FOR EACH ROW EXECUTE FUNCTION core.touch_row();
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['finance.invoices', 'finance.invoice_lines', 'finance.payments'] LOOP
    EXECUTE format('CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.audit_row()', t);
  END LOOP;
END $$;

-- Riadky a úhrady nemajú verziu ani úpravy: zapisuje sa iba autor a čas vzniku (nedá sa podvrhnúť).
CREATE OR REPLACE FUNCTION finance.stamp_child() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  NEW.created_by := coalesce(auth.uid(), NEW.created_by);
  NEW.created_at := now();
  RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION finance.flow_on() RETURNS boolean LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT coalesce(current_setting('app.invoice_flow', true), '') = 'on'
$$;

-- Prepočet súčtov faktúry: DPH z rekapitulácie podľa sadzieb.
CREATE OR REPLACE FUNCTION finance.recalc(p_invoice uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_net numeric(14,2); v_vat numeric(14,2); v_mode finance.vat_mode;
BEGIN
  SELECT vat_mode INTO v_mode FROM finance.invoices WHERE id = p_invoice;
  SELECT coalesce(sum(n), 0), coalesce(sum(CASE WHEN v_mode = 'standard' THEN round(n * r / 100, 2) ELSE 0 END), 0)
    INTO v_net, v_vat
  FROM (SELECT vat_rate AS r, sum(net_amount) AS n FROM finance.invoice_lines WHERE invoice_id = p_invoice GROUP BY vat_rate) s;
  PERFORM set_config('app.invoice_flow', 'on', true);
  UPDATE finance.invoices SET total_net = v_net, total_vat = v_vat, total_gross = v_net + v_vat
   WHERE id = p_invoice AND (total_net, total_vat) IS DISTINCT FROM (v_net, v_vat);
  PERFORM set_config('app.invoice_flow', '', true);
END $$;

CREATE OR REPLACE FUNCTION finance.guard_invoice() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_cur char(3);
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.status <> 'draft' THEN
      RAISE EXCEPTION 'Zmazať je možné iba rozpracovanú faktúru. Schválenú faktúru stornujte.' USING ERRCODE = 'P0409';
    END IF;
    RETURN OLD;
  END IF;
  IF TG_OP = 'INSERT' THEN
    NEW.status := 'draft'; NEW.approved_at := NULL; NEW.approved_by := NULL; NEW.cancelled_at := NULL;
    NEW.cancel_reason := NULL; NEW.total_net := 0; NEW.total_vat := 0; NEW.total_gross := 0; NEW.paid_amount := 0;
    IF NEW.direction = 'issued' THEN NEW.number := NULL; END IF;
  ELSIF NOT finance.flow_on() THEN
    IF OLD.status <> 'draft' THEN
      RAISE EXCEPTION 'Schválená alebo stornovaná faktúra je uzamknutá.' USING ERRCODE = 'P0409';
    END IF;
    IF (NEW.status, NEW.approved_at, NEW.approved_by, NEW.cancelled_at, NEW.total_net, NEW.total_vat, NEW.total_gross,
        NEW.paid_amount, NEW.direction, NEW.project_id)
       IS DISTINCT FROM
       (OLD.status, OLD.approved_at, OLD.approved_by, OLD.cancelled_at, OLD.total_net, OLD.total_vat, OLD.total_gross,
        OLD.paid_amount, OLD.direction, OLD.project_id) THEN
      RAISE EXCEPTION 'Tieto údaje faktúry sa menia iba schválením, úhradou alebo stornom.' USING ERRCODE = 'P0403';
    END IF;
    IF NEW.direction = 'issued' AND NEW.number IS DISTINCT FROM OLD.number THEN
      RAISE EXCEPTION 'Číslo vystavenej faktúry prideľuje číselná rada.' USING ERRCODE = 'P0403';
    END IF;
  END IF;
  SELECT currency INTO v_cur FROM projects.projects WHERE id = NEW.project_id;
  IF v_cur IS DISTINCT FROM NEW.currency THEN
    RAISE EXCEPTION 'Mena faktúry sa musí zhodovať s menou stavby (%).', v_cur USING ERRCODE = 'P0422';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_invoice BEFORE INSERT OR UPDATE OR DELETE ON finance.invoices
  FOR EACH ROW EXECUTE FUNCTION finance.guard_invoice();

-- Po zmene režimu DPH sa súčty prepočítajú.
CREATE OR REPLACE FUNCTION finance.after_invoice() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NEW.vat_mode IS DISTINCT FROM OLD.vat_mode THEN
    IF NEW.vat_mode <> 'standard' AND EXISTS (SELECT 1 FROM finance.invoice_lines WHERE invoice_id = NEW.id AND vat_rate <> 0) THEN
      RAISE EXCEPTION 'Pri prenesení daňovej povinnosti alebo oslobodení musia mať všetky riadky sadzbu 0 %%.' USING ERRCODE = 'P0422';
    END IF;
    PERFORM finance.recalc(NEW.id);
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER after_invoice AFTER UPDATE ON finance.invoices FOR EACH ROW EXECUTE FUNCTION finance.after_invoice();

CREATE OR REPLACE FUNCTION finance.guard_line() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE inv finance.invoices; v_id uuid := coalesce(NEW.invoice_id, OLD.invoice_id);
BEGIN
  SELECT * INTO inv FROM finance.invoices WHERE id = v_id FOR UPDATE;
  IF inv.status <> 'draft' THEN
    RAISE EXCEPTION 'Riadky schválenej alebo stornovanej faktúry nie je možné meniť.' USING ERRCODE = 'P0409';
  END IF;
  IF TG_OP <> 'DELETE' THEN
    IF TG_OP = 'UPDATE' AND NEW.invoice_id <> OLD.invoice_id THEN
      RAISE EXCEPTION 'Riadok nie je možné presunúť na inú faktúru.' USING ERRCODE = 'P0422';
    END IF;
    IF inv.vat_mode <> 'standard' AND NEW.vat_rate <> 0 THEN
      RAISE EXCEPTION 'Pri prenesení daňovej povinnosti alebo oslobodení je sadzba DPH 0 %%.' USING ERRCODE = 'P0422';
    END IF;
    RETURN NEW;
  END IF;
  RETURN OLD;
END $$;
CREATE TRIGGER guard_line BEFORE INSERT OR UPDATE OR DELETE ON finance.invoice_lines
  FOR EACH ROW EXECUTE FUNCTION finance.guard_line();
CREATE TRIGGER stamp_line BEFORE INSERT ON finance.invoice_lines FOR EACH ROW EXECUTE FUNCTION finance.stamp_child();

CREATE OR REPLACE FUNCTION finance.after_line() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  PERFORM finance.recalc(coalesce(NEW.invoice_id, OLD.invoice_id));
  RETURN NULL;
END $$;
CREATE TRIGGER after_line AFTER INSERT OR UPDATE OR DELETE ON finance.invoice_lines
  FOR EACH ROW EXECUTE FUNCTION finance.after_line();

-- Náklady z faktúr vznikajú a menia sa iba schválením alebo stornom faktúry.
CREATE OR REPLACE FUNCTION controlling.guard_invoice_cost() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF finance.flow_on() THEN
    RETURN NEW;
  END IF;
  IF NEW.source = 'invoice' OR NEW.invoice_id IS NOT NULL
     OR (TG_OP = 'UPDATE' AND (OLD.source = 'invoice' OR OLD.invoice_id IS NOT NULL)) THEN
    RAISE EXCEPTION 'Náklady z faktúr sa menia iba schválením alebo stornom faktúry.' USING ERRCODE = 'P0409';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_invoice_cost BEFORE INSERT OR UPDATE ON controlling.cost_entries
  FOR EACH ROW EXECUTE FUNCTION controlling.guard_invoice_cost();

-- ---------------------------------------------------------------------
-- Tok: schválenie / vystavenie, storno, úhrady
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION finance.approve_invoice(p_id uuid, p_expected_version integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE inv finance.invoices; v_no integer; v_year integer;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  SELECT * INTO inv FROM finance.invoices WHERE id = p_id FOR UPDATE;
  IF inv.id IS NULL OR NOT core.has_project_permission(inv.project_id, 'invoice.read') THEN
    RAISE EXCEPTION 'Faktúra neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF NOT core.has_project_permission(inv.project_id, 'invoice.approve') THEN
    RAISE EXCEPTION 'Na schválenie faktúr tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF inv.status <> 'draft' THEN
    RAISE EXCEPTION 'Faktúra už bola schválená alebo stornovaná.' USING ERRCODE = 'P0409';
  END IF;
  IF inv.version <> p_expected_version THEN
    RAISE EXCEPTION 'Faktúru medzitým zmenil iný používateľ. Skontrolujte ju a schváľte znova.' USING ERRCODE = 'P0409';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM finance.invoice_lines WHERE invoice_id = p_id) THEN
    RAISE EXCEPTION 'Faktúra nemá žiadne riadky.' USING ERRCODE = 'P0422';
  END IF;
  IF inv.total_gross <= 0 THEN
    RAISE EXCEPTION 'Suma faktúry musí byť kladná. Dobropisy zatiaľ nie sú podporené.' USING ERRCODE = 'P0422';
  END IF;

  PERFORM set_config('app.invoice_flow', 'on', true);
  IF inv.direction = 'issued' THEN
    v_year := extract(year FROM inv.issue_date)::integer;
    INSERT INTO finance.number_series (organization_id, year, last_no) VALUES (inv.organization_id, v_year, 0)
      ON CONFLICT DO NOTHING;
    UPDATE finance.number_series SET last_no = last_no + 1
     WHERE organization_id = inv.organization_id AND year = v_year RETURNING last_no INTO v_no;
    UPDATE finance.invoices SET status = 'approved', approved_at = now(), approved_by = auth.uid(),
           number = format('FA%s-%s', v_year, lpad(v_no::text, 4, '0')),
           variable_symbol = coalesce(variable_symbol, v_year::text || lpad(v_no::text, 4, '0'))
     WHERE id = p_id;
  ELSE
    UPDATE finance.invoices SET status = 'approved', approved_at = now(), approved_by = auth.uid() WHERE id = p_id;
    -- Náklad stavby bez DPH, zoskupený podľa položky rozpočtu a typu nákladu.
    INSERT INTO controlling.cost_entries (organization_id, project_id, entry_date, budget_code, cost_type, amount, currency,
                                          supplier_name, document_number, description, source, invoice_id)
    SELECT inv.organization_id, inv.project_id, inv.tax_point_date, l.budget_code, l.cost_type, sum(l.net_amount),
           inv.currency, inv.partner_name, inv.number, format('Faktúra %s – %s', inv.number, inv.partner_name), 'invoice', inv.id
    FROM finance.invoice_lines l WHERE l.invoice_id = p_id
    GROUP BY l.budget_code, l.cost_type
    HAVING sum(l.net_amount) <> 0;
  END IF;
  PERFORM set_config('app.invoice_flow', '', true);
END $$;

CREATE OR REPLACE FUNCTION finance.cancel_invoice(p_id uuid, p_reason text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE inv finance.invoices;
BEGIN
  SELECT * INTO inv FROM finance.invoices WHERE id = p_id FOR UPDATE;
  IF inv.id IS NULL OR NOT core.has_project_permission(inv.project_id, 'invoice.read') THEN
    RAISE EXCEPTION 'Faktúra neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF NOT core.has_project_permission(inv.project_id, 'invoice.approve') THEN
    RAISE EXCEPTION 'Na storno faktúr tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF inv.status <> 'approved' THEN
    RAISE EXCEPTION 'Stornovať je možné iba schválenú alebo vystavenú faktúru.' USING ERRCODE = 'P0409';
  END IF;
  IF inv.paid_amount > 0 THEN
    RAISE EXCEPTION 'Faktúra má zapísané úhrady. Najprv ich zrušte.' USING ERRCODE = 'P0409';
  END IF;
  IF length(btrim(coalesce(p_reason, ''))) < 3 THEN
    RAISE EXCEPTION 'Uveďte dôvod storna.' USING ERRCODE = 'P0422';
  END IF;
  PERFORM set_config('app.invoice_flow', 'on', true);
  UPDATE finance.invoices SET status = 'cancelled', cancelled_at = now(), cancel_reason = btrim(p_reason) WHERE id = p_id;
  UPDATE controlling.cost_entries SET record_status = 'archived', description = description || ' (stornované)'
   WHERE invoice_id = p_id AND record_status = 'active';
  PERFORM set_config('app.invoice_flow', '', true);
END $$;

CREATE OR REPLACE FUNCTION finance.guard_payment() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE inv finance.invoices; v_paid numeric(14,2);
BEGIN
  IF TG_OP = 'UPDATE' THEN
    RAISE EXCEPTION 'Úhradu nie je možné upraviť. Zrušte ju a zapíšte znova.' USING ERRCODE = 'P0409';
  END IF;
  SELECT * INTO inv FROM finance.invoices WHERE id = coalesce(NEW.invoice_id, OLD.invoice_id) FOR UPDATE;
  IF inv.status <> 'approved' THEN
    RAISE EXCEPTION 'Úhrady sa zapisujú iba k schváleným alebo vystaveným faktúram.' USING ERRCODE = 'P0409';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.paid_on > current_date THEN
      RAISE EXCEPTION 'Dátum úhrady nemôže byť v budúcnosti.' USING ERRCODE = 'P0422';
    END IF;
    v_paid := inv.paid_amount + NEW.amount;
    IF v_paid > inv.total_gross THEN
      RAISE EXCEPTION 'Úhrada by prekročila sumu faktúry. Zostáva uhradiť %.', inv.total_gross - inv.paid_amount
        USING ERRCODE = 'P0422';
    END IF;
  ELSE
    v_paid := inv.paid_amount - OLD.amount;
  END IF;
  PERFORM set_config('app.invoice_flow', 'on', true);
  UPDATE finance.invoices SET paid_amount = v_paid WHERE id = inv.id;
  PERFORM set_config('app.invoice_flow', '', true);
  RETURN coalesce(NEW, OLD);
END $$;
CREATE TRIGGER guard_payment BEFORE INSERT OR UPDATE OR DELETE ON finance.payments
  FOR EACH ROW EXECUTE FUNCTION finance.guard_payment();
CREATE TRIGGER stamp_payment BEFORE INSERT ON finance.payments FOR EACH ROW EXECUTE FUNCTION finance.stamp_child();

-- ---------------------------------------------------------------------
-- Cash flow: skutočné úhrady a očakávané platby (neuhradené zostatky podľa splatnosti), po mesiacoch a menách.
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION finance.cash_flow(p_org uuid, p_project uuid, p_from date, p_to date)
RETURNS TABLE (month date, currency char(3), income_actual numeric, expense_actual numeric,
               income_expected numeric, expense_expected numeric)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_from date := date_trunc('month', p_from)::date; v_to date := date_trunc('month', p_to)::date;
BEGIN
  IF p_project IS NULL THEN
    IF NOT (core.has_permission(p_org, 'dashboard.finance.read') OR core.has_permission(p_org, 'invoice.read.all')) THEN
      RAISE EXCEPTION 'Firemný cash flow nemáte oprávnenie vidieť.' USING ERRCODE = 'P0403';
    END IF;
  ELSIF NOT core.has_project_permission(p_project, 'invoice.read') THEN
    RAISE EXCEPTION 'Faktúry tejto stavby nemáte oprávnenie vidieť.' USING ERRCODE = 'P0403';
  END IF;
  IF v_to < v_from OR v_to > v_from + interval '36 months' THEN
    RAISE EXCEPTION 'Obdobie musí mať 1 až 36 mesiacov.' USING ERRCODE = 'P0422';
  END IF;
  RETURN QUERY
  WITH inv AS (
    SELECT i.* FROM finance.invoices i
    WHERE i.organization_id = p_org AND i.status = 'approved' AND (p_project IS NULL OR i.project_id = p_project)
  ), flows AS (
    SELECT date_trunc('month', pm.paid_on)::date AS m, inv.currency AS c,
           CASE WHEN inv.direction = 'issued' THEN pm.amount ELSE 0 END AS ia,
           CASE WHEN inv.direction = 'received' THEN pm.amount ELSE 0 END AS ea, 0::numeric AS ie, 0::numeric AS ee
    FROM finance.payments pm JOIN inv ON inv.id = pm.invoice_id
    UNION ALL
    -- Neuhradený zostatok sa očakáva v mesiaci splatnosti; po splatnosti v aktuálnom mesiaci.
    SELECT greatest(date_trunc('month', inv.due_date)::date, date_trunc('month', current_date)::date), inv.currency, 0, 0,
           CASE WHEN inv.direction = 'issued' THEN inv.total_gross - inv.paid_amount ELSE 0 END,
           CASE WHEN inv.direction = 'received' THEN inv.total_gross - inv.paid_amount ELSE 0 END
    FROM inv WHERE inv.total_gross > inv.paid_amount
  )
  SELECT g.m::date, cur.c, coalesce(sum(f.ia), 0), coalesce(sum(f.ea), 0), coalesce(sum(f.ie), 0), coalesce(sum(f.ee), 0)
  FROM generate_series(v_from, v_to, interval '1 month') AS g (m)
  CROSS JOIN (SELECT DISTINCT c FROM flows UNION SELECT p.currency FROM projects.projects p WHERE p.id = p_project) cur
  LEFT JOIN flows f ON f.m = g.m::date AND f.c = cur.c
  WHERE cur.c IS NOT NULL
  GROUP BY g.m, cur.c
  ORDER BY cur.c, g.m;
END $$;

-- ---------------------------------------------------------------------
-- RLS a práva
-- ---------------------------------------------------------------------
ALTER TABLE finance.invoices ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance.invoice_lines ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance.payments ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance.number_series ENABLE ROW LEVEL SECURITY;

CREATE POLICY invoices_select ON finance.invoices FOR SELECT USING (core.has_project_permission(project_id, 'invoice.read'));
CREATE POLICY invoices_insert ON finance.invoices FOR INSERT WITH CHECK (core.has_project_permission(project_id, 'invoice.write'));
CREATE POLICY invoices_update ON finance.invoices FOR UPDATE
  USING (core.has_project_permission(project_id, 'invoice.write'))
  WITH CHECK (core.has_project_permission(project_id, 'invoice.write'));
CREATE POLICY invoices_delete ON finance.invoices FOR DELETE USING (core.has_project_permission(project_id, 'invoice.write'));

CREATE POLICY lines_select ON finance.invoice_lines FOR SELECT USING (
  EXISTS (SELECT 1 FROM finance.invoices i WHERE i.id = invoice_id AND core.has_project_permission(i.project_id, 'invoice.read')));
CREATE POLICY lines_write ON finance.invoice_lines FOR ALL
  USING (EXISTS (SELECT 1 FROM finance.invoices i WHERE i.id = invoice_id AND core.has_project_permission(i.project_id, 'invoice.write')))
  WITH CHECK (EXISTS (SELECT 1 FROM finance.invoices i WHERE i.id = invoice_id AND i.organization_id = organization_id
                      AND core.has_project_permission(i.project_id, 'invoice.write')));

CREATE POLICY payments_select ON finance.payments FOR SELECT USING (
  EXISTS (SELECT 1 FROM finance.invoices i WHERE i.id = invoice_id AND core.has_project_permission(i.project_id, 'invoice.read')));
CREATE POLICY payments_insert ON finance.payments FOR INSERT WITH CHECK (core.has_permission(organization_id, 'invoice.pay')
  AND EXISTS (SELECT 1 FROM finance.invoices i WHERE i.id = invoice_id AND i.organization_id = organization_id
              AND core.has_project_permission(i.project_id, 'invoice.read')));
CREATE POLICY payments_delete ON finance.payments FOR DELETE USING (core.has_permission(organization_id, 'invoice.pay'));

REVOKE ALL ON ALL TABLES IN SCHEMA finance FROM anon, authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA finance FROM PUBLIC, anon;
GRANT USAGE ON SCHEMA finance TO authenticated, service_role;
GRANT SELECT, DELETE ON finance.invoices TO authenticated;
GRANT INSERT (id, organization_id, project_id, direction, number, partner_name, partner_ico, partner_dic, partner_ic_dph,
              issue_date, tax_point_date, due_date, currency, vat_mode, variable_symbol, note) ON finance.invoices TO authenticated;
GRANT UPDATE (number, partner_name, partner_ico, partner_dic, partner_ic_dph, issue_date, tax_point_date, due_date, vat_mode,
              variable_symbol, note) ON finance.invoices TO authenticated;
GRANT SELECT, DELETE ON finance.invoice_lines TO authenticated;
GRANT INSERT (id, organization_id, invoice_id, position, description, quantity, unit, unit_price, vat_rate, budget_code, cost_type)
  ON finance.invoice_lines TO authenticated;
GRANT UPDATE (position, description, quantity, unit, unit_price, vat_rate, budget_code, cost_type) ON finance.invoice_lines TO authenticated;
GRANT SELECT, DELETE ON finance.payments TO authenticated;
GRANT INSERT (id, organization_id, invoice_id, paid_on, amount, method, note) ON finance.payments TO authenticated;

GRANT EXECUTE ON FUNCTION finance.flow_on(), finance.approve_invoice(uuid, integer), finance.cancel_invoice(uuid, text),
  finance.cash_flow(uuid, uuid, date, date) TO authenticated;
