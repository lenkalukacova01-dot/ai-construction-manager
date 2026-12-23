-- =====================================================================
-- Etapa 41: mazanie fotografií z dochádzkového panela.
--
--  * predvolená lehota uchovávania je 90 dní; firme, ktorá fotenie nemá zapnuté a nechala pôvodných 60 dní, sa zmení tiež,
--  * zoznam uložených fotografií vidí ten, kto smie vidieť fotografie danej stavby,
--  * ručne (po jednej aj hromadne) maže iba ten, kto spravuje nastavenie panela (vlastník, HR); každé zmazanie je v audite,
--  * maže sa iba fotografia, záznam o príchode a odchode ostáva bez zmeny.
-- =====================================================================
ALTER TABLE attendance.settings ALTER COLUMN photo_retention_days SET DEFAULT 90;
UPDATE attendance.settings SET photo_retention_days = 90 WHERE photo_retention_days = 60 AND NOT photo_enabled;

ALTER TABLE attendance.photos ADD COLUMN deleted_by uuid REFERENCES core.users (id);
CREATE INDEX attendance_photos_org_idx ON attendance.photos (organization_id) WHERE deleted_at IS NULL;

CREATE OR REPLACE FUNCTION attendance.list_photos(p_org uuid, p_from date, p_to date, p_project uuid, p_employee uuid, p_limit integer, p_offset integer)
RETURNS TABLE (event_id uuid, employee_id uuid, employee_name text, kind text, occurred_at timestamptz, project_name text, size_bytes integer,
               delete_after timestamptz, total bigint, total_bytes bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  WITH sites AS MATERIALIZED (
    SELECT p.id, p.name FROM projects.projects p WHERE p.organization_id = p_org AND core.has_project_permission(p.id, 'attendance.photos')
  )
  SELECT e.id, e.employee_id, w.last_name || ' ' || w.first_name, e.kind::text, e.occurred_at, s.name, f.size_bytes, f.delete_after,
         count(*) OVER (), sum(f.size_bytes) OVER ()
  FROM attendance.photos f JOIN attendance.events e ON e.id = f.event_id JOIN sites s ON s.id = e.project_id
  JOIN workforce.employees w ON w.id = e.employee_id
  WHERE f.organization_id = p_org AND f.deleted_at IS NULL AND f.delete_after >= now()
    AND (p_from IS NULL OR (e.occurred_at AT TIME ZONE attendance._tz(p_org))::date >= p_from)
    AND (p_to IS NULL OR (e.occurred_at AT TIME ZONE attendance._tz(p_org))::date <= p_to)
    AND (p_project IS NULL OR e.project_id = p_project) AND (p_employee IS NULL OR e.employee_id = p_employee)
  ORDER BY e.occurred_at DESC, e.id LIMIT p_limit OFFSET p_offset
$$;

-- Zmazanie má dva kroky: najprv súbory z úložiska (robí API), potom zápis. Čo sa v úložisku zmazať nepodarí, ostane v zozname.
CREATE OR REPLACE FUNCTION attendance.photos_to_delete(p_org uuid, p_events uuid[]) RETURNS TABLE (event_id uuid, storage_key text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NOT core.has_permission(p_org, 'attendance.settings.manage') THEN
    RAISE EXCEPTION 'Fotografie môže mazať vlastník alebo HR.' USING ERRCODE = 'P0403';
  END IF;
  RETURN QUERY SELECT f.event_id, f.storage_key FROM attendance.photos f
    WHERE f.organization_id = p_org AND f.event_id = ANY (p_events) AND f.deleted_at IS NULL;
END $$;

CREATE OR REPLACE FUNCTION attendance.delete_photos(p_org uuid, p_events uuid[]) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_done uuid[];
BEGIN
  IF NOT core.has_permission(p_org, 'attendance.settings.manage') THEN
    RAISE EXCEPTION 'Fotografie môže mazať vlastník alebo HR.' USING ERRCODE = 'P0403';
  END IF;
  WITH d AS (
    UPDATE attendance.photos f SET deleted_at = now(), deleted_by = auth.uid(), storage_key = NULL
      WHERE f.organization_id = p_org AND f.event_id = ANY (p_events) AND f.deleted_at IS NULL RETURNING f.event_id
  ) SELECT coalesce(array_agg(d.event_id), '{}') INTO v_done FROM d;
  UPDATE attendance.events SET photo_status = 'deleted' WHERE id = ANY (v_done);
  INSERT INTO core.audit_logs (organization_id, table_schema, table_name, record_id, action, old_values, actor_user_id, request_id, client_ip, user_agent)
  SELECT p_org, 'attendance', 'photos', e.id::text, 'DELETE',
         jsonb_build_object('employee', attendance.employee_name(e.employee_id), 'kind', e.kind, 'occurred_at', e.occurred_at), auth.uid(),
         nullif(current_setting('app.request_id', true), ''), nullif(current_setting('app.client_ip', true), ''), nullif(current_setting('app.user_agent', true), '')
  FROM attendance.events e WHERE e.id = ANY (v_done);
  RETURN cardinality(v_done);
END $$;

-- Fotografia mohla byť zmazaná aj ručne, preto správa už nehovorí iba o lehote.
CREATE OR REPLACE FUNCTION attendance.open_photo(p_event uuid) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE e attendance.events; f attendance.photos;
BEGIN
  SELECT * INTO e FROM attendance.events WHERE id = p_event;
  IF NOT FOUND OR NOT (core.has_project_permission(e.project_id, 'attendance.photos') OR workforce.is_own_employee(e.employee_id)) THEN
    RAISE EXCEPTION 'Fotografia neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  SELECT * INTO f FROM attendance.photos WHERE event_id = p_event;
  IF NOT FOUND OR f.deleted_at IS NOT NULL OR f.delete_after < now() THEN RAISE EXCEPTION 'Fotografia už bola zmazaná.' USING ERRCODE = 'P0410'; END IF;
  INSERT INTO attendance.photo_views (organization_id, event_id, viewed_by) VALUES (e.organization_id, p_event, auth.uid());
  RETURN f.storage_key;
END $$;

REVOKE ALL ON FUNCTION attendance.list_photos(uuid, date, date, uuid, uuid, integer, integer), attendance.photos_to_delete(uuid, uuid[]),
  attendance.delete_photos(uuid, uuid[]) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION attendance.list_photos(uuid, date, date, uuid, uuid, integer, integer), attendance.photos_to_delete(uuid, uuid[]),
  attendance.delete_photos(uuid, uuid[]) TO authenticated;

INSERT INTO core.schema_version (version) VALUES ('20261219004100') ON CONFLICT DO NOTHING;
