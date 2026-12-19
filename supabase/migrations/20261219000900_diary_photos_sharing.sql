-- =====================================================================
-- Stavebný denník: fotografie k záznamom, export do PDF a zdieľanie odkazom.
--
--  * fotky (JPEG/PNG) sa nahrávajú priamo do úložiska cez podpísanú URL;
--    po overení sú nemenné; zmazať ich možno iba pri nepodpísanom zázname,
--  * fotka pridaná po podpise sa v exporte označí ako dodatočná,
--  * zdieľací odkaz: náhodný token (v DB iba jeho SHA-256), platnosť najviac 90 dní,
--    možnosť zrušenia, počíta sa každé otvorenie; zdieľajú sa iba podpísané záznamy.
-- =====================================================================

INSERT INTO core.permissions (code, module, description, is_sensitive) VALUES
  ('diary.share.assigned', 'diary', 'Zdieľať denník pridelených stavieb odkazom', true),
  ('diary.share.all',      'diary', 'Zdieľať denník všetkých stavieb odkazom', true);

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, p.code FROM core.roles r CROSS JOIN core.permissions p
WHERE r.code = 'owner' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, x.code FROM core.roles r
JOIN (VALUES ('project_manager', 'diary.share.assigned'), ('site_manager', 'diary.share.assigned'))
  AS x (role_code, code) ON x.role_code = r.code AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

CREATE TYPE diary.photo_status AS ENUM ('pending', 'ready', 'failed');

CREATE TABLE diary.photos (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  entry_id uuid NOT NULL REFERENCES diary.entries (id) ON DELETE RESTRICT,
  storage_key text NOT NULL UNIQUE CHECK (storage_key ~ '^org/[0-9a-f-]{36}/projects/[0-9a-f-]{36}/diary/[0-9a-f-]{36}/[0-9a-f-]{36}$'),
  file_name text NOT NULL CHECK (length(file_name) BETWEEN 1 AND 255 AND file_name !~ '[/\\]'),
  mime_type text NOT NULL CHECK (mime_type IN ('image/jpeg', 'image/png')),
  size_bytes bigint NOT NULL CHECK (size_bytes > 0 AND size_bytes <= 15728640),
  caption text CHECK (caption IS NULL OR length(caption) <= 300),
  status diary.photo_status NOT NULL DEFAULT 'pending',
  uploaded_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  CHECK ((status = 'ready') = (uploaded_at IS NOT NULL))
);
CREATE INDEX diary_photos_entry_idx ON diary.photos (entry_id, created_at);
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON diary.photos FOR EACH ROW EXECUTE FUNCTION core.audit_row();

CREATE OR REPLACE FUNCTION diary.guard_photo() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.status = 'ready' AND EXISTS (SELECT 1 FROM diary.entries e WHERE e.id = OLD.entry_id AND e.status = 'signed') THEN
      RAISE EXCEPTION 'Fotku k podpísanému záznamu nie je možné zmazať.' USING ERRCODE = 'P0409';
    END IF;
    RETURN OLD;
  END IF;
  -- Jediná povolená zmena: dokončenie nahrávania (pending -> ready/failed) vo funkcii finish_photo.
  IF coalesce(current_setting('app.diary_photo', true), '') <> 'on' OR OLD.status <> 'pending'
     OR (NEW.storage_key, NEW.entry_id, NEW.file_name, NEW.mime_type, NEW.size_bytes, NEW.caption, NEW.created_by)
        IS DISTINCT FROM (OLD.storage_key, OLD.entry_id, OLD.file_name, OLD.mime_type, OLD.size_bytes, OLD.caption, OLD.created_by) THEN
    RAISE EXCEPTION 'Fotka denníka je nemenná.' USING ERRCODE = 'P0409';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_photo BEFORE UPDATE OR DELETE ON diary.photos FOR EACH ROW EXECUTE FUNCTION diary.guard_photo();

CREATE OR REPLACE FUNCTION diary.begin_photo(p_entry uuid, p_file_name text, p_mime text, p_size bigint, p_caption text)
RETURNS TABLE (photo_id uuid, storage_key text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE e diary.entries; v_id uuid := extensions.gen_random_uuid(); v_key text; v_count integer;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  SELECT * INTO e FROM diary.entries WHERE id = p_entry FOR UPDATE;
  IF e.id IS NULL OR NOT core.has_project_permission(e.project_id, 'diary.read') THEN
    RAISE EXCEPTION 'Záznam neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF NOT core.has_project_permission(e.project_id, 'diary.write') THEN
    RAISE EXCEPTION 'Do denníka tejto stavby nemáte oprávnenie zapisovať.' USING ERRCODE = 'P0403';
  END IF;
  SELECT count(*) INTO v_count FROM diary.photos WHERE entry_id = p_entry AND status <> 'failed';
  IF v_count >= 30 THEN
    RAISE EXCEPTION 'K jednému záznamu je možné pridať najviac 30 fotiek.' USING ERRCODE = 'P0422';
  END IF;
  v_key := format('org/%s/projects/%s/diary/%s/%s', e.organization_id, e.project_id, e.id, v_id);
  INSERT INTO diary.photos (id, organization_id, project_id, entry_id, storage_key, file_name, mime_type, size_bytes, caption, created_by)
  VALUES (v_id, e.organization_id, e.project_id, e.id, v_key, btrim(p_file_name), p_mime, p_size, nullif(btrim(p_caption), ''), auth.uid());
  RETURN QUERY SELECT v_id, v_key;
END $$;

CREATE OR REPLACE FUNCTION diary.finish_photo(p_id uuid, p_ok boolean) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE ph diary.photos;
BEGIN
  SELECT * INTO ph FROM diary.photos WHERE id = p_id FOR UPDATE;
  IF ph.id IS NULL OR ph.created_by IS DISTINCT FROM auth.uid() THEN
    RAISE EXCEPTION 'Nahrávanie neexistuje alebo ho dokončiť nemôžete.' USING ERRCODE = 'P0404';
  END IF;
  IF ph.status <> 'pending' THEN
    RAISE EXCEPTION 'Nahrávanie tejto fotky už bolo ukončené.' USING ERRCODE = 'P0409';
  END IF;
  PERFORM set_config('app.diary_photo', 'on', true);
  UPDATE diary.photos SET status = CASE WHEN p_ok THEN 'ready' ELSE 'failed' END::diary.photo_status,
         uploaded_at = CASE WHEN p_ok THEN now() END
   WHERE id = p_id;
  PERFORM set_config('app.diary_photo', '', true);
END $$;

-- ---------------------------------------------------------------------
-- Zdieľanie
-- ---------------------------------------------------------------------
CREATE TABLE diary.share_links (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  token_hash bytea NOT NULL UNIQUE,
  label text NOT NULL CHECK (length(btrim(label)) BETWEEN 2 AND 120),
  date_from date,
  date_to date,
  include_photos boolean NOT NULL DEFAULT true,
  expires_at timestamptz NOT NULL,
  revoked_at timestamptz,
  revoked_by uuid REFERENCES core.users (id),
  access_count integer NOT NULL DEFAULT 0,
  last_accessed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT,
  CHECK (date_from IS NULL OR date_to IS NULL OR date_from <= date_to),
  CHECK (expires_at <= created_at + interval '90 days 1 minute')
);
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON diary.share_links FOR EACH ROW EXECUTE FUNCTION core.audit_row();

CREATE OR REPLACE FUNCTION diary.create_share(p_project uuid, p_label text, p_from date, p_to date,
                                              p_include_photos boolean, p_days integer)
RETURNS TABLE (share_id uuid, token text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_org uuid; v_token text := encode(extensions.gen_random_bytes(32), 'hex'); v_id uuid := extensions.gen_random_uuid();
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  SELECT organization_id INTO v_org FROM projects.projects WHERE id = p_project AND record_status = 'active';
  IF v_org IS NULL OR NOT core.has_project_permission(p_project, 'diary.share') THEN
    RAISE EXCEPTION 'Zdieľať denník tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF p_days IS NULL OR p_days < 1 OR p_days > 90 THEN
    RAISE EXCEPTION 'Platnosť odkazu musí byť 1 až 90 dní.' USING ERRCODE = 'P0422';
  END IF;
  INSERT INTO diary.share_links (id, organization_id, project_id, token_hash, label, date_from, date_to, include_photos,
                                 expires_at, created_by)
  VALUES (v_id, v_org, p_project, extensions.digest(v_token, 'sha256'), btrim(p_label), p_from, p_to,
          coalesce(p_include_photos, true), now() + make_interval(days => p_days), auth.uid());
  RETURN QUERY SELECT v_id, v_token;
END $$;

CREATE OR REPLACE FUNCTION diary.revoke_share(p_id uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE s diary.share_links;
BEGIN
  SELECT * INTO s FROM diary.share_links WHERE id = p_id FOR UPDATE;
  IF s.id IS NULL OR NOT core.has_project_permission(s.project_id, 'diary.share') THEN
    RAISE EXCEPTION 'Odkaz neexistuje alebo ho nemáte oprávnenie zrušiť.' USING ERRCODE = 'P0404';
  END IF;
  IF s.revoked_at IS NULL THEN
    UPDATE diary.share_links SET revoked_at = now(), revoked_by = auth.uid() WHERE id = p_id;
  END IF;
END $$;

-- Interná funkcia: podklady pre PDF (bez kontroly oprávnení – volajú ju iba obaly nižšie).
CREATE OR REPLACE FUNCTION diary._export_json(p_project uuid, p_from date, p_to date, p_signed_only boolean, p_photos boolean)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT jsonb_build_object(
    'project', (SELECT jsonb_build_object('project_number', p.project_number, 'name', p.name, 'site_address', p.site_address,
                                          'client_name', p.client_name, 'organization_name', o.name, 'organization_ico', o.ico)
                FROM projects.projects p JOIN core.organizations o ON o.id = p.organization_id WHERE p.id = p_project),
    'date_from', p_from, 'date_to', p_to, 'signed_only', p_signed_only,
    'entries', coalesce((
      SELECT jsonb_agg(jsonb_build_object(
        'id', e.id, 'entry_date', e.entry_date, 'weather', e.weather, 'temperature_min', e.temperature_min::text,
        'temperature_max', e.temperature_max::text, 'workers_count', e.workers_count, 'work_description', e.work_description,
        'materials', e.materials, 'machinery', e.machinery, 'inspections', e.inspections, 'events', e.events,
        'status', e.status, 'signed_at', e.signed_at,
        'signed_by_name', (SELECT coalesce(nullif(btrim(u.full_name), ''), 'Používateľ') FROM core.users u WHERE u.id = e.signed_by),
        'author_name', (SELECT coalesce(nullif(btrim(u.full_name), ''), 'Používateľ') FROM core.users u WHERE u.id = e.created_by),
        'addenda', coalesce((SELECT jsonb_agg(jsonb_build_object('text', a.text, 'created_at', a.created_at,
                                   'author_name', (SELECT coalesce(nullif(btrim(u.full_name), ''), 'Používateľ') FROM core.users u WHERE u.id = a.created_by))
                                   ORDER BY a.created_at) FROM diary.addenda a WHERE a.entry_id = e.id), '[]'::jsonb),
        'photos', CASE WHEN p_photos THEN coalesce((SELECT jsonb_agg(jsonb_build_object('storage_key', ph.storage_key,
                                   'mime_type', ph.mime_type, 'caption', ph.caption,
                                   'after_signing', e.signed_at IS NOT NULL AND ph.created_at > e.signed_at)
                                   ORDER BY ph.created_at)
                                 FROM diary.photos ph WHERE ph.entry_id = e.id AND ph.status = 'ready'), '[]'::jsonb)
                       ELSE '[]'::jsonb END)
        ORDER BY e.entry_date)
      FROM diary.entries e
      WHERE e.project_id = p_project AND (p_from IS NULL OR e.entry_date >= p_from) AND (p_to IS NULL OR e.entry_date <= p_to)
        AND (NOT p_signed_only OR e.status = 'signed')), '[]'::jsonb))
$$;
REVOKE ALL ON FUNCTION diary._export_json(uuid, date, date, boolean, boolean) FROM PUBLIC, anon, authenticated;

CREATE OR REPLACE FUNCTION diary.export_data(p_project uuid, p_from date, p_to date, p_signed_only boolean)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NOT core.has_project_permission(p_project, 'diary.read') THEN
    RAISE EXCEPTION 'Stavebný denník tejto stavby nemáte oprávnenie čítať.' USING ERRCODE = 'P0403';
  END IF;
  RETURN diary._export_json(p_project, p_from, p_to, coalesce(p_signed_only, false), true);
END $$;

-- Verejný prístup cez token (rola anon). Neplatný, zrušený aj expirovaný odkaz vracia rovnakú chybu.
CREATE OR REPLACE FUNCTION diary.shared_export(p_token text) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE s diary.share_links; v jsonb;
BEGIN
  IF p_token IS NULL OR p_token !~ '^[0-9a-f]{64}$' THEN
    RAISE EXCEPTION 'Odkaz je neplatný alebo jeho platnosť skončila.' USING ERRCODE = 'P0410';
  END IF;
  SELECT * INTO s FROM diary.share_links WHERE token_hash = extensions.digest(p_token, 'sha256') FOR UPDATE;
  IF s.id IS NULL OR s.revoked_at IS NOT NULL OR s.expires_at < now() THEN
    RAISE EXCEPTION 'Odkaz je neplatný alebo jeho platnosť skončila.' USING ERRCODE = 'P0410';
  END IF;
  UPDATE diary.share_links SET access_count = access_count + 1, last_accessed_at = now() WHERE id = s.id;
  v := diary._export_json(s.project_id, s.date_from, s.date_to, true, s.include_photos);
  RETURN v || jsonb_build_object('shared_label', s.label, 'expires_at', s.expires_at);
END $$;

ALTER TABLE diary.photos ENABLE ROW LEVEL SECURITY;
ALTER TABLE diary.share_links ENABLE ROW LEVEL SECURITY;
CREATE POLICY photos_select ON diary.photos FOR SELECT USING (core.has_project_permission(project_id, 'diary.read'));
CREATE POLICY photos_delete ON diary.photos FOR DELETE USING (core.has_project_permission(project_id, 'diary.write'));
CREATE POLICY share_select ON diary.share_links FOR SELECT USING (core.has_project_permission(project_id, 'diary.share'));

REVOKE ALL ON diary.photos, diary.share_links FROM anon, authenticated;
GRANT SELECT, DELETE ON diary.photos TO authenticated;
-- token_hash zámerne nie je čitateľný ani pre oprávnených.
GRANT SELECT (id, organization_id, project_id, label, date_from, date_to, include_photos, expires_at, revoked_at,
              access_count, last_accessed_at, created_at, created_by) ON diary.share_links TO authenticated;

REVOKE ALL ON FUNCTION diary.begin_photo(uuid, text, text, bigint, text), diary.finish_photo(uuid, boolean),
  diary.create_share(uuid, text, date, date, boolean, integer), diary.revoke_share(uuid),
  diary.export_data(uuid, date, date, boolean), diary.shared_export(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION diary.begin_photo(uuid, text, text, bigint, text), diary.finish_photo(uuid, boolean),
  diary.create_share(uuid, text, date, date, boolean, integer), diary.revoke_share(uuid),
  diary.export_data(uuid, date, date, boolean) TO authenticated;
GRANT USAGE ON SCHEMA diary TO anon;
GRANT EXECUTE ON FUNCTION diary.shared_export(text) TO anon;
