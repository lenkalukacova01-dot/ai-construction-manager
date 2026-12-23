-- Etapa 47: prepojenia medzi časťami aplikácie: import bankového výpisu, neprítomnosti v harmonograme a odber kalendára.

-- Úhrada z výpisu nesie odkaz na pohyb v banke, preto sa ten istý výpis nedá zapísať dvakrát.
ALTER TABLE finance.payments ADD COLUMN bank_ref text CHECK (bank_ref IS NULL OR length(bank_ref) BETWEEN 8 AND 100);
CREATE UNIQUE INDEX payments_bank_ref_key ON finance.payments (organization_id, bank_ref) WHERE bank_ref IS NOT NULL;
GRANT INSERT (bank_ref) ON finance.payments TO authenticated;

-- Kto plánuje, vidí, že zodpovedný v čase činnosti chýba. Druh neprítomnosti sa nezobrazuje.
CREATE FUNCTION schedule.absences(p_project uuid) RETURNS TABLE (activity_id uuid, date_from date, date_to date)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT a.id, r.date_from, r.date_to
  FROM schedule.activities a
  JOIN workforce.employees e ON e.user_id = a.responsible_id AND e.organization_id = a.organization_id
  JOIN workforce.leave_requests r ON r.employee_id = e.id AND r.status = 'approved' AND r.date_from <= a.end_date AND r.date_to >= a.start_date
  WHERE a.project_id = p_project AND a.status::text NOT IN ('done', 'approved') AND r.date_to >= current_date
    AND core.has_project_permission(p_project, 'schedule.manage')
  ORDER BY r.date_from
$$;

-- Odber harmonogramu v kalendári telefónu alebo Outlooku. Odkaz je osobný a prestane fungovať, keď jeho autor stratí prístup k stavbe.
CREATE TABLE schedule.calendar_links (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  project_id uuid NOT NULL REFERENCES projects.projects (id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES core.users (id) ON DELETE CASCADE,
  token_hash bytea NOT NULL UNIQUE,
  last_accessed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (project_id, user_id)
);
ALTER TABLE schedule.calendar_links ENABLE ROW LEVEL SECURITY;
CREATE POLICY calendar_links_select ON schedule.calendar_links FOR SELECT USING (user_id = auth.uid());
CREATE POLICY calendar_links_delete ON schedule.calendar_links FOR DELETE USING (user_id = auth.uid());
REVOKE ALL ON schedule.calendar_links FROM PUBLIC, anon, authenticated;
GRANT SELECT (id, organization_id, project_id, user_id, last_accessed_at, created_at), DELETE ON schedule.calendar_links TO authenticated;

CREATE FUNCTION schedule.create_calendar_link(p_project uuid) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_org uuid; v_token text := encode(extensions.gen_random_bytes(32), 'hex');
BEGIN
  SELECT organization_id INTO v_org FROM projects.projects WHERE id = p_project AND record_status = 'active';
  IF auth.uid() IS NULL OR v_org IS NULL OR NOT core.has_project_permission(p_project, 'schedule.read') THEN
    RAISE EXCEPTION 'Stavba neexistuje alebo k jej harmonogramu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  INSERT INTO schedule.calendar_links (organization_id, project_id, user_id, token_hash)
  VALUES (v_org, p_project, auth.uid(), extensions.digest(v_token, 'sha256'))
  ON CONFLICT (project_id, user_id) DO UPDATE SET token_hash = excluded.token_hash, created_at = now(), last_accessed_at = NULL;
  RETURN v_token;
END $$;

CREATE FUNCTION schedule.calendar_feed(p_token text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE l schedule.calendar_links; v_claims text; v_ok boolean;
BEGIN
  IF p_token ~ '^[0-9a-f]{64}$' THEN
    SELECT * INTO l FROM schedule.calendar_links WHERE token_hash = extensions.digest(p_token, 'sha256');
  END IF;
  IF l.id IS NOT NULL THEN
    v_claims := core._act_as(l.user_id);
    v_ok := core.has_project_permission(l.project_id, 'schedule.read');
    PERFORM core._act_restore(v_claims);
  END IF;
  IF v_ok IS NOT TRUE THEN
    RAISE EXCEPTION 'Odkaz je neplatný alebo jeho platnosť skončila.' USING ERRCODE = 'P0410';
  END IF;
  UPDATE schedule.calendar_links SET last_accessed_at = now() WHERE id = l.id;
  RETURN (SELECT jsonb_build_object('project', p.project_number || ' ' || p.name, 'activities', coalesce((
      SELECT jsonb_agg(jsonb_build_object('id', a.id, 'version', a.version, 'name', a.name, 'start_date', a.start_date, 'end_date', a.end_date,
        'is_milestone', a.is_milestone, 'team', a.team, 'description', a.description,
        'responsible_name', (SELECT u.full_name FROM core.users u WHERE u.id = a.responsible_id)) ORDER BY a.start_date)
      FROM schedule.activities a WHERE a.project_id = p.id), '[]'::jsonb))
    FROM projects.projects p WHERE p.id = l.project_id);
END $$;

REVOKE ALL ON FUNCTION schedule.absences(uuid), schedule.create_calendar_link(uuid), schedule.calendar_feed(text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION schedule.absences(uuid), schedule.create_calendar_link(uuid) TO authenticated;
GRANT USAGE ON SCHEMA schedule TO anon;
GRANT EXECUTE ON FUNCTION schedule.calendar_feed(text) TO anon;

INSERT INTO core.schema_version (version) VALUES ('20261219004600') ON CONFLICT DO NOTHING;
