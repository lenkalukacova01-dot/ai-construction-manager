-- =====================================================================
-- Etapa 36: oprava podpísaného denného záznamu do 7 dní od prvého podpisu.
--
--  * opravuje ten, kto smie denník podpisovať; oprava vyžaduje dôvod a nový vlastnoručný podpis,
--  * záznam zostáva stále podpísaný: oprava a nový podpis prebehnú naraz,
--  * pôvodné znenie s pôvodným podpisom sa uloží do nemennej histórie,
--  * lehota sa počíta od prvého podpisu, ďalšia oprava ju nepredlžuje; potom sa dá pridať iba doplnok.
-- =====================================================================
CREATE TABLE diary.revisions (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  entry_id uuid NOT NULL REFERENCES diary.entries (id) ON DELETE RESTRICT,
  content jsonb NOT NULL,                -- znenie pred opravou
  signature bytea,                       -- podpis pred opravou (staršie záznamy obrázok nemajú)
  signed_at timestamptz NOT NULL,
  signed_by uuid NOT NULL REFERENCES core.users (id),
  reason text NOT NULL CHECK (length(btrim(reason)) BETWEEN 3 AND 500),
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT
);
CREATE INDEX diary_revisions_entry_idx ON diary.revisions (entry_id, created_at);
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON diary.revisions FOR EACH ROW EXECUTE FUNCTION core.audit_image_row();

CREATE OR REPLACE FUNCTION diary.guard_revision() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  RAISE EXCEPTION 'História opráv denníka je nemenná.' USING ERRCODE = 'P0409';
END $$;
CREATE TRIGGER guard_revision BEFORE UPDATE OR DELETE ON diary.revisions FOR EACH ROW EXECUTE FUNCTION diary.guard_revision();

ALTER TABLE diary.revisions ENABLE ROW LEVEL SECURITY;
CREATE POLICY revisions_select ON diary.revisions FOR SELECT USING (core.has_project_permission(project_id, 'diary.read'));
REVOKE ALL ON diary.revisions FROM anon, authenticated;
GRANT SELECT ON diary.revisions TO authenticated;

-- Dokedy sa dá podpísaný záznam opraviť (7 dní od prvého podpisu). Riadi sa právami volajúceho (RLS).
CREATE OR REPLACE FUNCTION diary.correctable_until(p_entry uuid) RETURNS timestamptz
LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT least(e.signed_at, (SELECT min(r.signed_at) FROM diary.revisions r WHERE r.entry_id = e.id)) + interval '7 days'
  FROM diary.entries e WHERE e.id = p_entry
$$;

CREATE OR REPLACE FUNCTION diary.guard_entry() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE v_flow boolean := coalesce(current_setting('app.diary_sign', true), '') = 'on';
  -- Opravu robí iba funkcia diary.correct_entry (beží s právami vlastníka), nie priamy zápis používateľa.
  v_correct boolean := coalesce(current_setting('app.diary_correct', true), '') = 'on' AND current_user <> 'authenticated';
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.status = 'signed' THEN
      RAISE EXCEPTION 'Podpísaný denný záznam nie je možné zmazať.' USING ERRCODE = 'P0409';
    END IF;
    RETURN OLD;
  END IF;
  IF TG_OP = 'INSERT' THEN
    NEW.status := 'draft'; NEW.signed_at := NULL; NEW.signed_by := NULL;
  ELSE
    IF OLD.status = 'signed' AND NOT v_correct THEN
      RAISE EXCEPTION 'Podpísaný denný záznam je uzamknutý. Použite opravu (do 7 dní od podpisu) alebo doplnok.' USING ERRCODE = 'P0409';
    END IF;
    IF NEW.project_id <> OLD.project_id THEN
      RAISE EXCEPTION 'Záznam nie je možné presunúť na inú stavbu.' USING ERRCODE = 'P0422';
    END IF;
    IF NOT v_flow AND NOT v_correct AND (NEW.status, NEW.signed_at, NEW.signed_by) IS DISTINCT FROM (OLD.status, OLD.signed_at, OLD.signed_by) THEN
      RAISE EXCEPTION 'Záznam sa podpisuje iba funkciou podpisu.' USING ERRCODE = 'P0403';
    END IF;
  END IF;
  IF NEW.entry_date > current_date THEN
    RAISE EXCEPTION 'Do denníka nie je možné zapisovať dopredu.' USING ERRCODE = 'P0422';
  END IF;
  RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION diary.guard_signature() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND coalesce(current_setting('app.diary_correct', true), '') = 'on' AND NEW.entry_id = OLD.entry_id THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'Podpis denného záznamu je nemenný.' USING ERRCODE = 'P0409';
END $$;

CREATE OR REPLACE FUNCTION diary.correct_entry(p_id uuid, p_expected_version integer, p_changes jsonb, p_reason text, p_image bytea)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  e diary.entries; n diary.entries; v_old jsonb; v_new jsonb;
  c_fields CONSTANT text[] := ARRAY['entry_date', 'weather', 'temperature_min', 'temperature_max', 'workers_count',
                                    'work_description', 'materials', 'machinery', 'inspections', 'events'];
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  SELECT * INTO e FROM diary.entries WHERE id = p_id FOR UPDATE;
  IF e.id IS NULL OR NOT core.has_project_permission(e.project_id, 'diary.read') THEN
    RAISE EXCEPTION 'Záznam neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF NOT core.has_project_permission(e.project_id, 'diary.sign') THEN
    RAISE EXCEPTION 'Opraviť podpísaný záznam môže iba ten, kto smie denník podpisovať.' USING ERRCODE = 'P0403';
  END IF;
  IF e.status <> 'signed' THEN
    RAISE EXCEPTION 'Nepodpísaný záznam upravte priamo.' USING ERRCODE = 'P0409';
  END IF;
  IF now() > diary.correctable_until(p_id) THEN
    RAISE EXCEPTION 'Lehota 7 dní na opravu uplynula. Opravu zapíšte ako doplnok.' USING ERRCODE = 'P0409';
  END IF;
  IF e.version <> p_expected_version THEN
    RAISE EXCEPTION 'Záznam medzitým zmenil iný používateľ. Načítajte ho znova a opravu zopakujte.' USING ERRCODE = 'P0409';
  END IF;
  IF length(btrim(coalesce(p_reason, ''))) < 3 THEN
    RAISE EXCEPTION 'Uveďte dôvod opravy.' USING ERRCODE = 'P0422';
  END IF;
  IF p_image IS NULL THEN
    RAISE EXCEPTION 'Podpíšte sa do vyznačeného poľa.' USING ERRCODE = 'P0422';
  END IF;
  SELECT jsonb_object_agg(key, value) INTO v_old FROM jsonb_each(to_jsonb(e)) WHERE key = ANY (c_fields);
  SELECT coalesce(jsonb_object_agg(key, value), '{}') INTO v_new FROM jsonb_each(p_changes) WHERE key = ANY (c_fields);
  n := jsonb_populate_record(e, v_new);
  IF (n.entry_date, n.weather, n.temperature_min, n.temperature_max, n.workers_count, n.work_description, n.materials,
      n.machinery, n.inspections, n.events)
     IS NOT DISTINCT FROM
     (e.entry_date, e.weather, e.temperature_min, e.temperature_max, e.workers_count, e.work_description, e.materials,
      e.machinery, e.inspections, e.events) THEN
    RAISE EXCEPTION 'V zázname nie je žiadna zmena.' USING ERRCODE = 'P0422';
  END IF;

  INSERT INTO diary.revisions (organization_id, project_id, entry_id, content, signature, signed_at, signed_by, reason, created_by)
  VALUES (e.organization_id, e.project_id, e.id, v_old, (SELECT s.image FROM diary.signatures s WHERE s.entry_id = e.id),
          e.signed_at, e.signed_by, btrim(p_reason), auth.uid());
  PERFORM set_config('app.diary_correct', 'on', true);
  UPDATE diary.entries SET entry_date = n.entry_date, weather = n.weather, temperature_min = n.temperature_min,
         temperature_max = n.temperature_max, workers_count = n.workers_count, work_description = n.work_description,
         materials = n.materials, machinery = n.machinery, inspections = n.inspections, events = n.events,
         signed_at = now(), signed_by = auth.uid()
   WHERE id = p_id;
  INSERT INTO diary.signatures (entry_id, organization_id, project_id, image, created_by)
  VALUES (e.id, e.organization_id, e.project_id, p_image, auth.uid())
  ON CONFLICT (entry_id) DO UPDATE SET image = EXCLUDED.image, created_at = now(), created_by = EXCLUDED.created_by;
  PERFORM set_config('app.diary_correct', '', true);
END $$;
REVOKE ALL ON FUNCTION diary.correct_entry(uuid, integer, jsonb, text, bytea), diary.correctable_until(uuid), diary.guard_revision()
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION diary.correct_entry(uuid, integer, jsonb, text, bytea), diary.correctable_until(uuid) TO authenticated;

-- PDF denníka uvedie pri opravenom zázname, kto, kedy a prečo ho opravil (aj cez zdieľací odkaz).
CREATE OR REPLACE FUNCTION diary._export_json(p_project uuid, p_from date, p_to date, p_signed_only boolean, p_photos boolean)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT jsonb_build_object(
    'project', (SELECT jsonb_build_object('project_number', p.project_number, 'name', p.name, 'site_address', p.site_address,
                                          'client_name', p.client_name, 'organization_name', o.name, 'organization_ico', o.ico,
                                          'logo', (SELECT encode(l.image, 'base64') FROM core.organization_logos l WHERE l.organization_id = o.id))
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
        'signature', (SELECT encode(s.image, 'base64') FROM diary.signatures s WHERE s.entry_id = e.id),
        'corrections', coalesce((SELECT jsonb_agg(jsonb_build_object('reason', r.reason, 'created_at', r.created_at,
                                   'author_name', (SELECT coalesce(nullif(btrim(u.full_name), ''), 'Používateľ') FROM core.users u WHERE u.id = r.created_by))
                                   ORDER BY r.created_at) FROM diary.revisions r WHERE r.entry_id = e.id), '[]'::jsonb),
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

INSERT INTO core.schema_version (version) VALUES ('20261219003700') ON CONFLICT DO NOTHING;
