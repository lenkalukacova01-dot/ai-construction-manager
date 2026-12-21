-- =====================================================================
-- Logo firmy: obrázok (PNG, server ho prevedie a zmenší) uložený v databáze, aby fungoval bez S3
-- aj vo verejne zdieľanom PDF denníka. Číta každý člen firmy, mení iba oprávnenie org.settings.manage.
-- =====================================================================
CREATE TABLE core.organization_logos (
  organization_id uuid PRIMARY KEY REFERENCES core.organizations (id) ON DELETE CASCADE,
  image bytea NOT NULL CHECK (octet_length(image) BETWEEN 8 AND 400000 AND substring(image FROM 1 FOR 8) = '\x89504e470d0a1a0a'::bytea),
  width integer NOT NULL CHECK (width BETWEEN 1 AND 1200),
  height integer NOT NULL CHECK (height BETWEEN 1 AND 1200),
  updated_at timestamptz NOT NULL DEFAULT now(),
  updated_by uuid DEFAULT auth.uid() REFERENCES core.users (id) ON DELETE SET NULL
);
ALTER TABLE core.organization_logos ENABLE ROW LEVEL SECURITY;
CREATE POLICY org_logo_select ON core.organization_logos FOR SELECT USING (core.is_member(organization_id));
CREATE POLICY org_logo_insert ON core.organization_logos FOR INSERT
  WITH CHECK (core.has_permission(organization_id, 'org.settings.manage'));
CREATE POLICY org_logo_update ON core.organization_logos FOR UPDATE
  USING (core.has_permission(organization_id, 'org.settings.manage'))
  WITH CHECK (core.has_permission(organization_id, 'org.settings.manage'));
CREATE POLICY org_logo_delete ON core.organization_logos FOR DELETE
  USING (core.has_permission(organization_id, 'org.settings.manage'));
GRANT SELECT, INSERT, DELETE, UPDATE (image, width, height, updated_at, updated_by) ON core.organization_logos TO authenticated;

-- Podklady PDF denníka obsahujú aj logo zhotoviteľa (base64), aj pre verejný zdieľací odkaz.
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

INSERT INTO core.schema_version (version) VALUES ('20261219003100') ON CONFLICT DO NOTHING;
