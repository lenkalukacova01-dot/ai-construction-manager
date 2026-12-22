-- =====================================================================
-- Etapa 38: QR pas budovy – po odovzdaní stavby nesie každé dôležité zariadenie alebo miesto QR kód.
--
--  * pas má jednu budovu (stavbu), v nej zariadenia a miesta: výrobca, záruka, revízie, návody, fotky zakrytých rozvodov,
--  * kód otvorí každý, kto stojí pri zariadení, bez prihlásenia (rola anon). Vidí iba to, čo vráti funkcia
--    passport.public_view: pas musí byť zverejnený a súbor musí byť označený ako verejný; interné poznámky,
--    ceny, mená používateľov ani iné údaje firmy sa cez kód nikdy nedostanú von,
--  * token je náhodný (96 bitov) a dá sa vymeniť; starý vytlačený štítok potom prestane platiť.
-- =====================================================================
CREATE SCHEMA IF NOT EXISTS passport;

INSERT INTO core.permissions (code, module, description, is_sensitive) VALUES
  ('passport.read.assigned',    'passport', 'Vidieť pas budovy na pridelených stavbách', false),
  ('passport.read.all',         'passport', 'Vidieť pas budovy na všetkých stavbách', false),
  ('passport.write.assigned',   'passport', 'Dopĺňať zariadenia, revízie a fotky do pasu budovy na pridelených stavbách', false),
  ('passport.write.all',        'passport', 'Dopĺňať zariadenia, revízie a fotky do pasu budovy na všetkých stavbách', false),
  ('passport.publish.assigned', 'passport', 'Zverejniť pas budovy pridelených stavieb cez QR kód', true),
  ('passport.publish.all',      'passport', 'Zverejniť pas budovy všetkých stavieb cez QR kód', true);

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, p.code FROM core.roles r CROSS JOIN core.permissions p
WHERE r.code = 'owner' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, x.code FROM core.roles r
JOIN (VALUES
  ('project_manager', 'passport.read.assigned'), ('project_manager', 'passport.write.assigned'), ('project_manager', 'passport.publish.assigned'),
  ('site_manager', 'passport.read.assigned'), ('site_manager', 'passport.write.assigned'), ('site_manager', 'passport.publish.assigned'),
  ('foreman', 'passport.read.assigned'), ('foreman', 'passport.write.assigned')
) AS x (role_code, code) ON x.role_code = r.code AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- Tabuľky
-- ---------------------------------------------------------------------
CREATE TABLE passport.passports (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL UNIQUE,
  building_name text NOT NULL CHECK (length(btrim(building_name)) BETWEEN 2 AND 200),
  address text CHECK (address IS NULL OR length(address) <= 300),
  handover_date date CHECK (handover_date IS NULL OR handover_date BETWEEN DATE '2000-01-01' AND DATE '2100-12-31'),
  intro text CHECK (intro IS NULL OR length(intro) <= 2000),
  contact_name text CHECK (contact_name IS NULL OR length(contact_name) <= 200),
  contact_phone text CHECK (contact_phone IS NULL OR contact_phone ~ '^\+?[0-9 ]{6,20}$'),
  contact_email text CHECK (contact_email IS NULL OR length(contact_email) <= 200),
  is_published boolean NOT NULL DEFAULT false,
  published_at timestamptz,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  UNIQUE (organization_id, project_id),
  CHECK (is_published = (published_at IS NOT NULL))
);

CREATE TABLE passport.assets (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  kind text NOT NULL DEFAULT 'other' CHECK (kind IN ('boiler', 'heat_pump', 'switchboard', 'hvac', 'water', 'gas', 'solar', 'elevator',
                                                     'fire', 'hidden', 'other')),
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 200),
  location text CHECK (location IS NULL OR length(location) <= 200),
  manufacturer text CHECK (manufacturer IS NULL OR length(manufacturer) <= 200),
  model text CHECK (model IS NULL OR length(model) <= 200),
  serial_number text CHECK (serial_number IS NULL OR length(serial_number) <= 100),
  installed_on date CHECK (installed_on IS NULL OR installed_on BETWEEN DATE '1950-01-01' AND DATE '2100-12-31'),
  warranty_until date CHECK (warranty_until IS NULL OR warranty_until BETWEEN DATE '2000-01-01' AND DATE '2100-12-31'),
  warranty_note text CHECK (warranty_note IS NULL OR length(warranty_note) <= 1000),
  first_revision_due date CHECK (first_revision_due IS NULL OR first_revision_due BETWEEN DATE '2000-01-01' AND DATE '2100-12-31'),
  instructions text CHECK (instructions IS NULL OR length(instructions) <= 4000),
  internal_note text CHECK (internal_note IS NULL OR length(internal_note) <= 4000),   -- cez QR kód sa nikdy nezobrazí
  record_status text NOT NULL DEFAULT 'active' CHECK (record_status IN ('active', 'archived')),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES passport.passports (organization_id, project_id) ON DELETE RESTRICT,
  UNIQUE (organization_id, project_id, id),
  CHECK (warranty_until IS NULL OR installed_on IS NULL OR warranty_until >= installed_on)
);

CREATE TABLE passport.revisions (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  asset_id uuid NOT NULL,
  title text NOT NULL CHECK (length(btrim(title)) BETWEEN 2 AND 200),
  performed_on date NOT NULL CHECK (performed_on >= DATE '1950-01-01'),
  performed_by text CHECK (performed_by IS NULL OR length(performed_by) <= 200),
  result text NOT NULL DEFAULT 'ok' CHECK (result IN ('ok', 'defects', 'failed')),
  next_due date CHECK (next_due IS NULL OR next_due <= DATE '2100-12-31'),
  note text CHECK (note IS NULL OR length(note) <= 2000),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id, asset_id) REFERENCES passport.assets (organization_id, project_id, id) ON DELETE RESTRICT,
  UNIQUE (asset_id, id),
  CHECK (next_due IS NULL OR next_due > performed_on)
);
CREATE INDEX passport_revisions_asset_idx ON passport.revisions (asset_id, performed_on DESC);

-- Súbor je buď nahratý sem (storage_key), alebo prevzatý z denníka stavby (diary_photo_id), kde už fotka zakrytých rozvodov je.
CREATE TABLE passport.files (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  asset_id uuid NOT NULL,
  revision_id uuid,
  category text NOT NULL CHECK (category IN ('hidden', 'photo', 'manual', 'warranty', 'revision', 'other')),
  caption text CHECK (caption IS NULL OR length(caption) <= 300),
  is_public boolean NOT NULL DEFAULT false,
  storage_key text UNIQUE CHECK (storage_key ~ '^org/[0-9a-f-]{36}/projects/[0-9a-f-]{36}/passport/[0-9a-f-]{36}$'),
  diary_photo_id uuid REFERENCES diary.photos (id) ON DELETE CASCADE,
  file_name text NOT NULL CHECK (length(file_name) BETWEEN 1 AND 255),
  mime_type text NOT NULL CHECK (mime_type IN ('application/pdf', 'image/jpeg', 'image/png', 'image/webp')),
  size_bytes bigint NOT NULL CHECK (size_bytes > 0 AND size_bytes <= 26214400),
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'ready', 'failed')),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id, asset_id) REFERENCES passport.assets (organization_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (asset_id, revision_id) REFERENCES passport.revisions (asset_id, id) ON DELETE SET NULL (revision_id),
  UNIQUE (asset_id, diary_photo_id),
  CHECK ((storage_key IS NULL) <> (diary_photo_id IS NULL))
);
CREATE INDEX passport_files_asset_idx ON passport.files (asset_id, created_at);

-- QR kódy: jeden pre celú budovu (asset_id NULL) a jeden pre každé zariadenie.
CREATE TABLE passport.codes (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  asset_id uuid UNIQUE,
  token text NOT NULL UNIQUE DEFAULT encode(extensions.gen_random_bytes(12), 'hex') CHECK (token ~ '^[0-9a-f]{24}$'),
  scan_count integer NOT NULL DEFAULT 0,
  last_scan_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (organization_id, project_id) REFERENCES passport.passports (organization_id, project_id) ON DELETE RESTRICT,
  FOREIGN KEY (organization_id, project_id, asset_id) REFERENCES passport.assets (organization_id, project_id, id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX passport_codes_building_uq ON passport.codes (project_id) WHERE asset_id IS NULL;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['passport.passports', 'passport.assets', 'passport.revisions', 'passport.files'] LOOP
    EXECUTE format('CREATE TRIGGER stamp_creator BEFORE INSERT ON %s FOR EACH ROW EXECUTE FUNCTION core.stamp_creator()', t);
    EXECUTE format('CREATE TRIGGER touch_row BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
    EXECUTE format('CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.audit_row()', t);
  END LOOP;
END $$;
-- Skenovanie audit nezapĺňa (počíta sa v scan_count); výmena kódu sa auditovať musí.
CREATE TRIGGER audit_row AFTER INSERT OR DELETE OR UPDATE OF token ON passport.codes FOR EACH ROW EXECUTE FUNCTION core.audit_row();

CREATE OR REPLACE FUNCTION passport.create_code() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF TG_TABLE_NAME = 'passports' THEN
    INSERT INTO passport.codes (organization_id, project_id) VALUES (NEW.organization_id, NEW.project_id);
  ELSE
    INSERT INTO passport.codes (organization_id, project_id, asset_id) VALUES (NEW.organization_id, NEW.project_id, NEW.id);
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER create_code AFTER INSERT ON passport.passports FOR EACH ROW EXECUTE FUNCTION passport.create_code();
CREATE TRIGGER create_code AFTER INSERT ON passport.assets FOR EACH ROW EXECUTE FUNCTION passport.create_code();

-- Najbližší termín: z každého druhu revízie platí posledná vykonaná; kým žiadna nie je, platí termín prvej revízie.
CREATE OR REPLACE FUNCTION passport.next_due(p_asset uuid) RETURNS date
LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT CASE WHEN EXISTS (SELECT 1 FROM passport.revisions r WHERE r.asset_id = p_asset)
    THEN (SELECT min(x.next_due) FROM (
            SELECT DISTINCT ON (lower(btrim(r.title))) r.next_due FROM passport.revisions r WHERE r.asset_id = p_asset
            ORDER BY lower(btrim(r.title)), r.performed_on DESC, r.created_at DESC) x)
    ELSE (SELECT a.first_revision_due FROM passport.assets a WHERE a.id = p_asset) END
$$;

-- ---------------------------------------------------------------------
-- Postupy v aplikácii
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION passport.set_published(p_project uuid, p_publish boolean, p_version integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE s passport.passports;
BEGIN
  SELECT * INTO s FROM passport.passports WHERE project_id = p_project FOR UPDATE;
  IF s.id IS NULL OR NOT core.has_project_permission(p_project, 'passport.read') THEN
    RAISE EXCEPTION 'Pas budovy neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF NOT core.has_project_permission(p_project, 'passport.publish') THEN
    RAISE EXCEPTION 'Zverejniť pas tejto budovy nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF s.version <> p_version THEN
    RAISE EXCEPTION 'Pas medzitým zmenil iný používateľ. Načítajte ho znova.' USING ERRCODE = 'P0409';
  END IF;
  IF p_publish AND NOT EXISTS (SELECT 1 FROM passport.assets a WHERE a.project_id = p_project AND a.record_status = 'active') THEN
    RAISE EXCEPTION 'Pred zverejnením pridajte aspoň jedno zariadenie alebo miesto.' USING ERRCODE = 'P0422';
  END IF;
  UPDATE passport.passports SET is_published = p_publish, published_at = CASE WHEN p_publish THEN coalesce(published_at, now()) END
   WHERE id = s.id;
END $$;

-- Výmena kódu (p_asset NULL = kód budovy). Starý štítok okamžite prestane fungovať.
CREATE OR REPLACE FUNCTION passport.renew_code(p_project uuid, p_asset uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NOT core.has_project_permission(p_project, 'passport.publish') THEN
    RAISE EXCEPTION 'Vymeniť QR kód nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  UPDATE passport.codes SET token = encode(extensions.gen_random_bytes(12), 'hex'), scan_count = 0, last_scan_at = NULL
   WHERE project_id = p_project AND asset_id IS NOT DISTINCT FROM p_asset;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'QR kód neexistuje.' USING ERRCODE = 'P0404';
  END IF;
END $$;

CREATE OR REPLACE FUNCTION passport._writable_asset(p_asset uuid) RETURNS passport.assets
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE a passport.assets;
BEGIN
  SELECT * INTO a FROM passport.assets WHERE id = p_asset FOR UPDATE;
  IF a.id IS NULL OR NOT core.has_project_permission(a.project_id, 'passport.read') THEN
    RAISE EXCEPTION 'Zariadenie neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF NOT core.has_project_permission(a.project_id, 'passport.write') THEN
    RAISE EXCEPTION 'Dopĺňať pas tejto budovy nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF a.record_status <> 'active' THEN
    RAISE EXCEPTION 'Zariadenie je vyradené z pasu.' USING ERRCODE = 'P0409';
  END IF;
  RETURN a;
END $$;

CREATE OR REPLACE FUNCTION passport.begin_upload(p_asset uuid, p_revision uuid, p_category text, p_caption text, p_public boolean,
                                                 p_file_name text, p_mime text, p_size bigint)
RETURNS TABLE (file_id uuid, storage_key text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE a passport.assets := passport._writable_asset(p_asset); v_id uuid := extensions.gen_random_uuid(); v_key text;
BEGIN
  IF (SELECT count(*) FROM passport.files f WHERE f.asset_id = a.id AND f.status <> 'failed') >= 100 THEN
    RAISE EXCEPTION 'K jednému zariadeniu je možné pridať najviac 100 súborov.' USING ERRCODE = 'P0422';
  END IF;
  v_key := format('org/%s/projects/%s/passport/%s', a.organization_id, a.project_id, v_id);
  INSERT INTO passport.files (id, organization_id, project_id, asset_id, revision_id, category, caption, is_public, storage_key,
                              file_name, mime_type, size_bytes)
  VALUES (v_id, a.organization_id, a.project_id, a.id, p_revision, p_category, nullif(btrim(p_caption), ''), p_public, v_key,
          btrim(p_file_name), lower(p_mime), p_size);
  RETURN QUERY SELECT v_id, v_key;
END $$;

CREATE OR REPLACE FUNCTION passport.finish_upload(p_file uuid, p_ok boolean) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  UPDATE passport.files SET status = CASE WHEN p_ok THEN 'ready' ELSE 'failed' END
   WHERE id = p_file AND created_by = auth.uid() AND status = 'pending';
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Nahrávanie neexistuje alebo už bolo ukončené.' USING ERRCODE = 'P0409';
  END IF;
END $$;

-- Prevzatie fotiek z denníka tej istej stavby; vyžaduje aj právo denník čítať.
CREATE OR REPLACE FUNCTION passport.add_diary_photos(p_asset uuid, p_photos uuid[], p_category text, p_public boolean) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE a passport.assets := passport._writable_asset(p_asset); n integer;
BEGIN
  IF NOT core.has_project_permission(a.project_id, 'diary.read') THEN
    RAISE EXCEPTION 'Denník tejto stavby nemáte oprávnenie čítať.' USING ERRCODE = 'P0403';
  END IF;
  IF (SELECT count(*) FROM passport.files f WHERE f.asset_id = a.id AND f.status <> 'failed') + coalesce(cardinality(p_photos), 0) > 100 THEN
    RAISE EXCEPTION 'K jednému zariadeniu je možné pridať najviac 100 súborov.' USING ERRCODE = 'P0422';
  END IF;
  INSERT INTO passport.files (organization_id, project_id, asset_id, category, caption, is_public, diary_photo_id, file_name,
                              mime_type, size_bytes, status)
  SELECT a.organization_id, a.project_id, a.id, p_category, ph.caption, p_public, ph.id, ph.file_name, ph.mime_type, ph.size_bytes, 'ready'
  FROM diary.photos ph WHERE ph.id = ANY (p_photos) AND ph.project_id = a.project_id AND ph.status = 'ready'
  ON CONFLICT (asset_id, diary_photo_id) DO NOTHING;
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END $$;

-- Kľúč v úložisku pre súbor, ktorý volajúci smie čítať (RLS na passport.files); fotka z denníka má kľúč v denníku.
CREATE OR REPLACE FUNCTION passport.file_key(p_file uuid) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT coalesce(f.storage_key, ph.storage_key) FROM passport.files f LEFT JOIN diary.photos ph ON ph.id = f.diary_photo_id
  WHERE f.id = p_file AND core.has_project_permission(f.project_id, 'passport.read')
$$;

-- ---------------------------------------------------------------------
-- Verejný pohľad po naskenovaní (rola anon)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION passport._public_code(p_token text) RETURNS passport.codes
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE c passport.codes;
BEGIN
  IF p_token ~ '^[0-9a-f]{24}$' THEN
    SELECT k.* INTO c FROM passport.codes k
      JOIN passport.passports s ON s.project_id = k.project_id AND s.is_published
      JOIN projects.projects p ON p.id = k.project_id AND p.record_status = 'active'
      LEFT JOIN passport.assets a ON a.id = k.asset_id
     WHERE k.token = p_token AND (k.asset_id IS NULL OR a.record_status = 'active');
  END IF;
  -- Neznámy, vymenený aj nezverejnený kód vracia rovnakú správu.
  IF c.id IS NULL THEN
    RAISE EXCEPTION 'Pas budovy pre tento kód nie je dostupný.' USING ERRCODE = 'P0410';
  END IF;
  RETURN c;
END $$;

CREATE OR REPLACE FUNCTION passport.public_view(p_token text) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE c passport.codes := passport._public_code(p_token); v jsonb;
BEGIN
  UPDATE passport.codes SET scan_count = scan_count + 1, last_scan_at = now() WHERE id = c.id;
  SELECT jsonb_build_object(
    'building', jsonb_build_object('name', s.building_name, 'address', s.address, 'handover_date', s.handover_date, 'intro', s.intro),
    'company', jsonb_build_object('name', o.name, 'contact_name', s.contact_name, 'phone', s.contact_phone, 'email', s.contact_email))
    INTO v
    FROM passport.passports s JOIN core.organizations o ON o.id = s.organization_id WHERE s.project_id = c.project_id;
  IF c.asset_id IS NULL THEN
    RETURN v || jsonb_build_object('asset', NULL, 'assets', (
      SELECT coalesce(jsonb_agg(jsonb_build_object('token', k.token, 'name', a.name, 'kind', a.kind, 'location', a.location,
                                                   'warranty_until', a.warranty_until, 'next_due', passport.next_due(a.id))
                                ORDER BY a.location NULLS LAST, a.name), '[]'::jsonb)
      FROM passport.assets a JOIN passport.codes k ON k.asset_id = a.id
      WHERE a.project_id = c.project_id AND a.record_status = 'active'));
  END IF;
  RETURN v || jsonb_build_object('assets', '[]'::jsonb, 'asset', (
    SELECT jsonb_build_object(
      'name', a.name, 'kind', a.kind, 'location', a.location, 'manufacturer', a.manufacturer, 'model', a.model,
      'serial_number', a.serial_number, 'installed_on', a.installed_on, 'warranty_until', a.warranty_until,
      'warranty_note', a.warranty_note, 'instructions', a.instructions, 'next_due', passport.next_due(a.id),
      'revisions', coalesce((SELECT jsonb_agg(jsonb_build_object('id', r.id, 'title', r.title, 'performed_on', r.performed_on,
                                'performed_by', r.performed_by, 'result', r.result, 'next_due', r.next_due, 'note', r.note)
                                ORDER BY r.performed_on DESC, r.created_at DESC)
                              FROM passport.revisions r WHERE r.asset_id = a.id), '[]'::jsonb),
      'files', coalesce((SELECT jsonb_agg(jsonb_build_object('id', f.id, 'category', f.category, 'caption', f.caption,
                                'file_name', f.file_name, 'mime_type', f.mime_type, 'size_bytes', f.size_bytes, 'revision_id', f.revision_id)
                                ORDER BY f.created_at, f.id)
                          FROM passport.files f WHERE f.asset_id = a.id AND f.is_public AND f.status = 'ready'), '[]'::jsonb))
    FROM passport.assets a WHERE a.id = c.asset_id));
END $$;

CREATE OR REPLACE FUNCTION passport.public_file(p_token text, p_file uuid)
RETURNS TABLE (storage_key text, mime_type text, file_name text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE c passport.codes := passport._public_code(p_token);
BEGIN
  RETURN QUERY SELECT coalesce(f.storage_key, ph.storage_key), f.mime_type, f.file_name
    FROM passport.files f LEFT JOIN diary.photos ph ON ph.id = f.diary_photo_id
   WHERE f.id = p_file AND f.asset_id = c.asset_id AND f.is_public AND f.status = 'ready';
END $$;

-- ---------------------------------------------------------------------
-- Denná úloha: blížiace sa revízie a končiace záruky (30 dní vopred), bez opakovania rovnakého zoznamu
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION passport.run_daily() RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE s record; u uuid; v_prev text; v_ok boolean; v_lines text; n integer := 0;
BEGIN
  FOR s IN SELECT p.organization_id, p.project_id, p.building_name FROM passport.passports p
             JOIN projects.projects pr ON pr.id = p.project_id AND pr.record_status = 'active' LOOP
    SELECT string_agg(x.line, E'\n' ORDER BY x.due, x.line) INTO v_lines FROM (
      SELECT d.due, '• ' || a.name || ': revízia do ' || to_char(d.due, 'DD.MM.YYYY') AS line
        FROM passport.assets a CROSS JOIN LATERAL (SELECT passport.next_due(a.id) AS due) d
       WHERE a.project_id = s.project_id AND a.record_status = 'active' AND d.due <= current_date + 30
      UNION ALL
      SELECT a.warranty_until, '• ' || a.name || ': záruka končí ' || to_char(a.warranty_until, 'DD.MM.YYYY')
        FROM passport.assets a
       WHERE a.project_id = s.project_id AND a.record_status = 'active' AND a.warranty_until BETWEEN current_date AND current_date + 30) x;
    CONTINUE WHEN v_lines IS NULL;
    FOR u IN SELECT * FROM core._members(s.organization_id, NULL) LOOP
      v_prev := core._act_as(u); v_ok := core.has_project_permission(s.project_id, 'passport.publish'); PERFORM core._act_restore(v_prev);
      IF v_ok THEN
        PERFORM core.inbox_add(s.organization_id, u, 'passport_due', 'Pas budovy: ' || s.building_name, v_lines,
                               '/projects/' || s.project_id || '/passport', 'passport_due:' || s.project_id || ':' || md5(v_lines) || ':' || u);
        n := n + 1;
      END IF;
    END LOOP;
  END LOOP;
  RETURN n;
END $$;

-- ---------------------------------------------------------------------
-- RLS a práva
-- ---------------------------------------------------------------------
ALTER TABLE passport.passports ENABLE ROW LEVEL SECURITY;
ALTER TABLE passport.assets ENABLE ROW LEVEL SECURITY;
ALTER TABLE passport.revisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE passport.files ENABLE ROW LEVEL SECURITY;
ALTER TABLE passport.codes ENABLE ROW LEVEL SECURITY;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['passports', 'assets', 'revisions', 'files', 'codes'] LOOP
    EXECUTE format('CREATE POLICY %1$s_select ON passport.%1$s FOR SELECT USING (core.has_project_permission(project_id, ''passport.read''))', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['passports', 'assets', 'revisions'] LOOP
    EXECUTE format('CREATE POLICY %1$s_insert ON passport.%1$s FOR INSERT WITH CHECK (core.has_project_permission(project_id, ''passport.write''))', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['passports', 'assets', 'files'] LOOP
    EXECUTE format('CREATE POLICY %1$s_update ON passport.%1$s FOR UPDATE USING (core.has_project_permission(project_id, ''passport.write''))'
                   ' WITH CHECK (core.has_project_permission(project_id, ''passport.write''))', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['revisions', 'files'] LOOP
    EXECUTE format('CREATE POLICY %1$s_delete ON passport.%1$s FOR DELETE USING (core.has_project_permission(project_id, ''passport.write''))', t);
  END LOOP;
END $$;

REVOKE ALL ON ALL TABLES IN SCHEMA passport FROM anon, authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA passport FROM PUBLIC, anon, authenticated;
GRANT USAGE ON SCHEMA passport TO anon, authenticated, service_role;
GRANT SELECT ON ALL TABLES IN SCHEMA passport TO authenticated;
GRANT INSERT (id, organization_id, project_id, building_name, address, handover_date, intro, contact_name, contact_phone, contact_email),
  UPDATE (building_name, address, handover_date, intro, contact_name, contact_phone, contact_email) ON passport.passports TO authenticated;
GRANT INSERT (id, organization_id, project_id, kind, name, location, manufacturer, model, serial_number, installed_on, warranty_until,
              warranty_note, first_revision_due, instructions, internal_note),
  UPDATE (kind, name, location, manufacturer, model, serial_number, installed_on, warranty_until, warranty_note, first_revision_due,
          instructions, internal_note, record_status) ON passport.assets TO authenticated;
GRANT INSERT (id, organization_id, project_id, asset_id, title, performed_on, performed_by, result, next_due, note), DELETE
  ON passport.revisions TO authenticated;
GRANT UPDATE (category, caption, is_public), DELETE ON passport.files TO authenticated;
GRANT EXECUTE ON FUNCTION passport.next_due(uuid), passport.set_published(uuid, boolean, integer), passport.renew_code(uuid, uuid),
  passport.begin_upload(uuid, uuid, text, text, boolean, text, text, bigint), passport.finish_upload(uuid, boolean),
  passport.add_diary_photos(uuid, uuid[], text, boolean), passport.file_key(uuid) TO authenticated;
GRANT EXECUTE ON FUNCTION passport.public_view(text), passport.public_file(text, uuid) TO anon;
GRANT EXECUTE ON FUNCTION passport.run_daily() TO service_role;

INSERT INTO core.schema_version (version) VALUES ('20261219003800') ON CONFLICT DO NOTHING;
