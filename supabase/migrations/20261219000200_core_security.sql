-- =====================================================================
-- Autorizácia: pomocné funkcie, RLS politiky, audit, chránené operácie.
-- Zásada: každá tabuľka s organization_id má RLS; aplikácia (aj FastAPI)
-- pristupuje ako rola "authenticated" s JWT nárokmi v request.jwt.claims.
-- =====================================================================

-- ---------------------------------------------------------------------
-- Pomocné funkcie (SECURITY DEFINER, aby ich mohli volať RLS politiky
-- bez rekurzie; vždy s prázdnym search_path)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION core.auth_org_ids() RETURNS uuid[]
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT coalesce(array_agg(DISTINCT ur.organization_id), '{}')
  FROM core.user_roles ur
  JOIN core.users u ON u.id = ur.user_id AND u.is_active
  JOIN core.organizations o ON o.id = ur.organization_id AND o.record_status = 'active'
  WHERE ur.user_id = auth.uid() AND ur.status = 'active' AND ur.record_status = 'active'
$$;

CREATE OR REPLACE FUNCTION core.is_member(p_org uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT p_org = ANY (core.auth_org_ids())
$$;

-- Má používateľ oprávnenie v organizácii (voliteľne pre konkrétny projekt)?
-- Odoberajúca výnimka má prednosť pred rolou aj pred pridávajúcou výnimkou.
CREATE OR REPLACE FUNCTION core.has_permission(p_org uuid, p_code text, p_project uuid DEFAULT NULL)
RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT core.is_member(p_org)
    AND NOT EXISTS (
      SELECT 1 FROM core.user_permission_overrides o
      WHERE o.organization_id = p_org AND o.user_id = auth.uid() AND o.permission_code = p_code
        AND o.effect = 'deny' AND o.record_status = 'active'
        AND (o.valid_until IS NULL OR o.valid_until > now())
        AND (o.project_id IS NULL OR o.project_id = p_project))
    AND (
      EXISTS (
        SELECT 1 FROM core.user_roles ur
        JOIN core.role_permissions rp ON rp.role_id = ur.role_id
        WHERE ur.organization_id = p_org AND ur.user_id = auth.uid()
          AND ur.status = 'active' AND ur.record_status = 'active' AND rp.permission_code = p_code)
      OR EXISTS (
        SELECT 1 FROM core.user_permission_overrides o
        WHERE o.organization_id = p_org AND o.user_id = auth.uid() AND o.permission_code = p_code
          AND o.effect = 'grant' AND o.record_status = 'active'
          AND (o.valid_until IS NULL OR o.valid_until > now())
          AND (o.project_id IS NULL OR o.project_id = p_project))
    )
$$;

CREATE OR REPLACE FUNCTION core.is_assigned(p_project uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (
    SELECT 1 FROM core.user_project_assignments a
    WHERE a.project_id = p_project AND a.user_id = auth.uid() AND a.record_status = 'active'
      AND (a.valid_from IS NULL OR a.valid_from <= current_date)
      AND (a.valid_until IS NULL OR a.valid_until >= current_date))
$$;

-- Oprávnenie na projekt: "<akcia>.all" v celej firme, alebo "<akcia>.assigned" na pridelenej stavbe.
-- Príklad: core.has_project_permission(id, 'budget.read')
CREATE OR REPLACE FUNCTION core.has_project_permission(p_project uuid, p_action text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (
    SELECT 1 FROM projects.projects p
    WHERE p.id = p_project
      AND (core.has_permission(p.organization_id, p_action || '.all', p.id)
           OR (core.has_permission(p.organization_id, p_action || '.assigned', p.id) AND core.is_assigned(p.id))))
$$;

CREATE OR REPLACE FUNCTION core.my_permissions(p_org uuid) RETURNS text[]
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT coalesce(array_agg(p.code ORDER BY p.code), '{}')
  FROM core.permissions p
  WHERE core.has_permission(p_org, p.code)
$$;

-- ---------------------------------------------------------------------
-- Audit: generický trigger, zapisuje starú a novú hodnotu zmenených stĺpcov
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION core.audit_row() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  v_old jsonb := CASE WHEN TG_OP IN ('UPDATE', 'DELETE') THEN to_jsonb(OLD) END;
  v_new jsonb := CASE WHEN TG_OP IN ('INSERT', 'UPDATE') THEN to_jsonb(NEW) END;
  v_rec jsonb := coalesce(v_new, v_old);
  v_org uuid;
  v_old_diff jsonb;
  v_new_diff jsonb;
  k text;
BEGIN
  v_org := CASE WHEN TG_TABLE_NAME = 'organizations' THEN (v_rec ->> 'id')::uuid
                ELSE (v_rec ->> 'organization_id')::uuid END;
  IF TG_OP = 'UPDATE' THEN
    v_old_diff := '{}'; v_new_diff := '{}';
    FOR k IN SELECT jsonb_object_keys(v_new) LOOP
      IF k NOT IN ('updated_at', 'updated_by', 'version') AND (v_new -> k) IS DISTINCT FROM (v_old -> k) THEN
        v_old_diff := v_old_diff || jsonb_build_object(k, v_old -> k);
        v_new_diff := v_new_diff || jsonb_build_object(k, v_new -> k);
      END IF;
    END LOOP;
    IF v_new_diff = '{}'::jsonb THEN RETURN NULL; END IF;
  ELSE
    v_old_diff := v_old; v_new_diff := v_new;
  END IF;
  -- Citlivé polia sa do auditu neukladajú v čitateľnej podobe.
  v_old_diff := v_old_diff - 'token_hash';
  v_new_diff := v_new_diff - 'token_hash';

  INSERT INTO core.audit_logs (organization_id, table_schema, table_name, record_id, action,
                               old_values, new_values, actor_user_id, request_id, client_ip, user_agent)
  VALUES (v_org, TG_TABLE_SCHEMA, TG_TABLE_NAME, v_rec ->> 'id', TG_OP, v_old_diff, v_new_diff, auth.uid(),
          nullif(current_setting('app.request_id', true), ''),
          nullif(current_setting('app.client_ip', true), ''),
          nullif(current_setting('app.user_agent', true), ''));
  RETURN NULL;
END $$;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['core.organizations', 'core.organization_settings', 'core.roles', 'core.role_permissions',
                           'core.user_roles', 'core.user_permission_overrides', 'core.user_project_assignments',
                           'core.invitations', 'projects.projects'] LOOP
    EXECUTE format('CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.audit_row()', t);
  END LOOP;
END $$;

-- Audit a bezpečnostné udalosti sú nemenné pre každého okrem vlastníka databázy pri údržbe.
CREATE OR REPLACE FUNCTION core.forbid_change() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  RAISE EXCEPTION 'Auditné záznamy nie je možné meniť ani mazať.' USING ERRCODE = 'P0403';
END $$;
CREATE TRIGGER audit_logs_immutable BEFORE UPDATE OR DELETE ON core.audit_logs
  FOR EACH ROW EXECUTE FUNCTION core.forbid_change();
CREATE TRIGGER security_events_immutable BEFORE UPDATE OR DELETE ON core.security_events
  FOR EACH ROW EXECUTE FUNCTION core.forbid_change();
CREATE TRIGGER audit_logs_no_truncate BEFORE TRUNCATE ON core.audit_logs
  FOR EACH STATEMENT EXECUTE FUNCTION core.forbid_change();

-- ---------------------------------------------------------------------
-- Biznis pravidlá chránené v databáze
-- ---------------------------------------------------------------------
-- 1. Rolu vlastníka môže prideliť iba ten, kto má org.owner.assign.
-- 2. Rola musí byť systémová alebo patriť tej istej organizácii.
-- 3. Organizácia nesmie prísť o posledného aktívneho vlastníka.
CREATE OR REPLACE FUNCTION core.guard_user_roles() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  v_role core.roles;
  v_owner_role uuid := (SELECT id FROM core.roles WHERE code = 'owner' AND organization_id IS NULL);
  v_remaining int;
BEGIN
  IF TG_OP IN ('INSERT', 'UPDATE') THEN
    SELECT * INTO v_role FROM core.roles WHERE id = NEW.role_id;
    IF v_role.organization_id IS NOT NULL AND v_role.organization_id <> NEW.organization_id THEN
      RAISE EXCEPTION 'Rola nepatrí tejto organizácii.' USING ERRCODE = 'P0403';
    END IF;
    IF NEW.role_id = v_owner_role
       AND (TG_OP = 'INSERT' OR OLD.role_id IS DISTINCT FROM NEW.role_id)
       AND coalesce(current_setting('app.bootstrap_owner', true), '') <> 'on'
       AND NOT core.has_permission(NEW.organization_id, 'org.owner.assign') THEN
      RAISE EXCEPTION 'Rolu vlastníka môže prideliť iba vlastník organizácie.' USING ERRCODE = 'P0403';
    END IF;
  END IF;
  IF TG_OP IN ('UPDATE', 'DELETE') AND OLD.role_id = v_owner_role AND OLD.status = 'active'
     AND (TG_OP = 'DELETE' OR NEW.status <> 'active' OR NEW.role_id <> v_owner_role OR NEW.record_status <> 'active') THEN
    SELECT count(*) INTO v_remaining FROM core.user_roles
    WHERE organization_id = OLD.organization_id AND role_id = v_owner_role AND status = 'active'
      AND record_status = 'active' AND id <> OLD.id;
    IF v_remaining = 0 THEN
      RAISE EXCEPTION 'Organizácia musí mať aspoň jedného aktívneho vlastníka.' USING ERRCODE = 'P0409';
    END IF;
  END IF;
  RETURN coalesce(NEW, OLD);
END $$;
CREATE TRIGGER guard_user_roles BEFORE INSERT OR UPDATE OR DELETE ON core.user_roles
  FOR EACH ROW EXECUTE FUNCTION core.guard_user_roles();

CREATE OR REPLACE FUNCTION core.guard_invitation_role() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_role core.roles;
BEGIN
  SELECT * INTO v_role FROM core.roles WHERE id = NEW.role_id;
  IF v_role.organization_id IS NOT NULL AND v_role.organization_id <> NEW.organization_id THEN
    RAISE EXCEPTION 'Rola nepatrí tejto organizácii.' USING ERRCODE = 'P0403';
  END IF;
  IF v_role.code = 'owner' AND v_role.organization_id IS NULL
     AND NOT core.has_permission(NEW.organization_id, 'org.owner.assign') THEN
    RAISE EXCEPTION 'Pozvať vlastníka môže iba vlastník organizácie.' USING ERRCODE = 'P0403';
  END IF;
  IF EXISTS (SELECT 1 FROM unnest(NEW.project_ids) pid
             WHERE NOT EXISTS (SELECT 1 FROM projects.projects p WHERE p.id = pid AND p.organization_id = NEW.organization_id)) THEN
    RAISE EXCEPTION 'Pozvánka odkazuje na projekt inej organizácie.' USING ERRCODE = 'P0403';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_invitation_role BEFORE INSERT OR UPDATE ON core.invitations
  FOR EACH ROW EXECUTE FUNCTION core.guard_invitation_role();

-- Systémové roly a ich oprávnenia sa cez aplikáciu nemenia.
CREATE OR REPLACE FUNCTION core.guard_system_role_permissions() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF current_user IN ('authenticated', 'anon')
     AND EXISTS (SELECT 1 FROM core.roles r WHERE r.id = coalesce(NEW.role_id, OLD.role_id) AND r.is_system) THEN
    RAISE EXCEPTION 'Systémové roly nie je možné upravovať. Vytvorte vlastnú rolu.' USING ERRCODE = 'P0403';
  END IF;
  RETURN coalesce(NEW, OLD);
END $$;
CREATE TRIGGER guard_system_role_permissions BEFORE INSERT OR UPDATE OR DELETE ON core.role_permissions
  FOR EACH ROW EXECUTE FUNCTION core.guard_system_role_permissions();

-- História stavov projektu a automatické priradenie autora projektu.
CREATE OR REPLACE FUNCTION projects.after_project_change() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    INSERT INTO projects.project_status_history (organization_id, project_id, old_status, new_status, changed_by)
    VALUES (NEW.organization_id, NEW.id, NULL, NEW.status, auth.uid());
    IF auth.uid() IS NOT NULL THEN
      INSERT INTO core.user_project_assignments (organization_id, user_id, project_id, project_role)
      VALUES (NEW.organization_id, auth.uid(), NEW.id, 'creator') ON CONFLICT DO NOTHING;
    END IF;
  ELSIF NEW.status IS DISTINCT FROM OLD.status THEN
    INSERT INTO projects.project_status_history (organization_id, project_id, old_status, new_status, changed_by)
    VALUES (NEW.organization_id, NEW.id, OLD.status, NEW.status, auth.uid());
  END IF;
  -- Vedúce osoby projektu musia byť členmi tej istej organizácie a dostanú priradenie.
  IF NEW.project_manager_id IS NOT NULL THEN
    PERFORM projects.ensure_member_assignment(NEW, NEW.project_manager_id, 'project_manager');
  END IF;
  IF NEW.site_manager_id IS NOT NULL THEN
    PERFORM projects.ensure_member_assignment(NEW, NEW.site_manager_id, 'site_manager');
  END IF;
  IF NEW.foreman_id IS NOT NULL THEN
    PERFORM projects.ensure_member_assignment(NEW, NEW.foreman_id, 'foreman');
  END IF;
  RETURN NULL;
END $$;

CREATE OR REPLACE FUNCTION projects.ensure_member_assignment(p projects.projects, p_user uuid, p_role text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM core.user_roles ur WHERE ur.organization_id = p.organization_id
                 AND ur.user_id = p_user AND ur.status = 'active' AND ur.record_status = 'active') THEN
    RAISE EXCEPTION 'Vybraná osoba nie je aktívnym členom organizácie.' USING ERRCODE = 'P0422';
  END IF;
  INSERT INTO core.user_project_assignments (organization_id, user_id, project_id, project_role)
  VALUES (p.organization_id, p_user, p.id, p_role) ON CONFLICT DO NOTHING;
END $$;

CREATE TRIGGER after_project_change AFTER INSERT OR UPDATE ON projects.projects
  FOR EACH ROW EXECUTE FUNCTION projects.after_project_change();

-- ---------------------------------------------------------------------
-- Chránené operácie volané z API
-- ---------------------------------------------------------------------
-- Registrácia stavebnej spoločnosti: prvý používateľ sa stáva vlastníkom.
CREATE OR REPLACE FUNCTION core.register_organization(p jsonb) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  v_uid uuid := auth.uid();
  v_org uuid;
BEGIN
  IF v_uid IS NULL THEN
    RAISE EXCEPTION 'Na registráciu organizácie sa musíte prihlásiť.' USING ERRCODE = 'P0401';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM core.users WHERE id = v_uid AND is_active) THEN
    RAISE EXCEPTION 'Používateľský účet neexistuje alebo je deaktivovaný.' USING ERRCODE = 'P0403';
  END IF;
  INSERT INTO core.organizations (name, ico, dic, ic_dph, street, city, postal_code, country, contact_person,
                                  email, phone, bank_iban, bank_swift, billing_details, responsible_persons)
  VALUES (btrim(p ->> 'name'), p ->> 'ico', nullif(p ->> 'dic', ''), nullif(p ->> 'ic_dph', ''),
          nullif(p ->> 'street', ''), nullif(p ->> 'city', ''), nullif(p ->> 'postal_code', ''),
          coalesce(nullif(p ->> 'country', ''), 'SK'), nullif(p ->> 'contact_person', ''),
          nullif(p ->> 'email', ''), nullif(p ->> 'phone', ''), nullif(p ->> 'bank_iban', ''),
          nullif(p ->> 'bank_swift', ''), coalesce(p -> 'billing_details', '{}'), coalesce(p -> 'responsible_persons', '[]'))
  RETURNING id INTO v_org;
  INSERT INTO core.organization_settings (organization_id, updated_by) VALUES (v_org, v_uid);
  PERFORM set_config('app.bootstrap_owner', 'on', true);
  INSERT INTO core.user_roles (organization_id, user_id, role_id)
  SELECT v_org, v_uid, r.id FROM core.roles r WHERE r.code = 'owner' AND r.organization_id IS NULL;
  PERFORM set_config('app.bootstrap_owner', '', true);
  INSERT INTO core.security_events (organization_id, user_id, event_type)
  VALUES (v_org, v_uid, 'organization_registered');
  RETURN v_org;
END $$;

-- Vytvorenie pozvánky: vracia jednorazový token (v DB je iba jeho hash).
CREATE OR REPLACE FUNCTION core.create_invitation(p_org uuid, p_email text, p_role uuid, p_project_ids uuid[] DEFAULT '{}')
RETURNS TABLE (invitation_id uuid, token text)
LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
DECLARE
  v_token text := encode(extensions.gen_random_bytes(32), 'hex');
  v_id uuid := extensions.gen_random_uuid();
BEGIN
  IF NOT core.has_permission(p_org, 'users.invite') THEN
    RAISE EXCEPTION 'Nemáte oprávnenie pozývať používateľov.' USING ERRCODE = 'P0403';
  END IF;
  INSERT INTO core.invitations (id, organization_id, email, role_id, project_ids, token_hash)
  VALUES (v_id, p_org, lower(btrim(p_email)), p_role, coalesce(p_project_ids, '{}'),
          encode(extensions.digest(v_token, 'sha256'), 'hex'));
  RETURN QUERY SELECT v_id, v_token;
END $$;

-- Prijatie pozvánky: e-mail prihláseného účtu sa musí zhodovať s pozvánkou.
CREATE OR REPLACE FUNCTION core.accept_invitation(p_token text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  v_uid uuid := auth.uid();
  v_inv core.invitations;
  v_email text;
  pid uuid;
BEGIN
  IF v_uid IS NULL THEN
    RAISE EXCEPTION 'Na prijatie pozvánky sa musíte prihlásiť.' USING ERRCODE = 'P0401';
  END IF;
  SELECT * INTO v_inv FROM core.invitations
  WHERE token_hash = encode(extensions.digest(p_token, 'sha256'), 'hex') FOR UPDATE;
  IF NOT FOUND OR v_inv.status <> 'pending' THEN
    RAISE EXCEPTION 'Pozvánka neexistuje alebo už bola použitá.' USING ERRCODE = 'P0404';
  END IF;
  IF v_inv.expires_at < now() THEN
    UPDATE core.invitations SET status = 'expired' WHERE id = v_inv.id;
    RAISE EXCEPTION 'Platnosť pozvánky vypršala. Požiadajte o novú.' USING ERRCODE = 'P0410';
  END IF;
  SELECT email INTO v_email FROM core.users WHERE id = v_uid AND is_active;
  IF v_email IS NULL OR lower(v_email) <> lower(v_inv.email) THEN
    RAISE EXCEPTION 'Pozvánka je určená pre inú e-mailovú adresu.' USING ERRCODE = 'P0403';
  END IF;
  PERFORM set_config('app.bootstrap_owner', 'on', true); -- rola bola overená pri vytvorení pozvánky
  INSERT INTO core.user_roles (organization_id, user_id, role_id, created_by)
  VALUES (v_inv.organization_id, v_uid, v_inv.role_id, v_inv.created_by)
  ON CONFLICT (organization_id, user_id, role_id) DO UPDATE SET status = 'active', record_status = 'active';
  PERFORM set_config('app.bootstrap_owner', '', true);
  FOREACH pid IN ARRAY v_inv.project_ids LOOP
    INSERT INTO core.user_project_assignments (organization_id, user_id, project_id)
    VALUES (v_inv.organization_id, v_uid, pid) ON CONFLICT DO NOTHING;
  END LOOP;
  UPDATE core.invitations SET status = 'accepted', accepted_at = now(), accepted_by = v_uid WHERE id = v_inv.id;
  INSERT INTO core.security_events (organization_id, user_id, event_type, details)
  VALUES (v_inv.organization_id, v_uid, 'invitation_accepted', jsonb_build_object('invitation_id', v_inv.id));
  RETURN v_inv.organization_id;
END $$;

-- Zápis bezpečnostnej udalosti (prihlásenie, odhlásenie zo všetkých zariadení, ...).
CREATE OR REPLACE FUNCTION core.log_security_event(p_type text, p_org uuid DEFAULT NULL, p_details jsonb DEFAULT '{}')
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  IF p_org IS NOT NULL AND NOT core.is_member(p_org) THEN
    RAISE EXCEPTION 'Nie ste členom organizácie.' USING ERRCODE = 'P0403';
  END IF;
  INSERT INTO core.security_events (organization_id, user_id, event_type, details, client_ip, user_agent)
  VALUES (p_org, auth.uid(), p_type, coalesce(p_details, '{}'),
          nullif(current_setting('app.client_ip', true), ''), nullif(current_setting('app.user_agent', true), ''));
END $$;

-- ---------------------------------------------------------------------
-- RLS politiky
-- ---------------------------------------------------------------------
ALTER TABLE core.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.user_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.organization_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.permissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.roles ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.role_permissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.user_roles ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.user_permission_overrides ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.user_project_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.invitations ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.security_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE projects.projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE projects.project_status_history ENABLE ROW LEVEL SECURITY;

-- Používatelia: seba vidí každý, ostatných iba s users.read v spoločnej firme.
CREATE POLICY users_select ON core.users FOR SELECT USING (
  id = auth.uid() OR EXISTS (
    SELECT 1 FROM core.user_roles ur
    WHERE ur.user_id = core.users.id AND ur.record_status = 'active'
      AND core.has_permission(ur.organization_id, 'users.read')));
CREATE POLICY users_update_self ON core.users FOR UPDATE USING (id = auth.uid()) WITH CHECK (id = auth.uid());

CREATE POLICY profiles_select ON core.user_profiles FOR SELECT USING (
  user_id = auth.uid() OR EXISTS (
    SELECT 1 FROM core.user_roles ur
    WHERE ur.user_id = core.user_profiles.user_id AND ur.record_status = 'active'
      AND core.has_permission(ur.organization_id, 'users.read')));
CREATE POLICY profiles_update_self ON core.user_profiles FOR UPDATE
  USING (user_id = auth.uid()) WITH CHECK (user_id = auth.uid());

-- Organizácie: čítajú členovia, upravuje org.settings.manage, vznik iba cez register_organization.
CREATE POLICY organizations_select ON core.organizations FOR SELECT USING (core.is_member(id));
CREATE POLICY organizations_update ON core.organizations FOR UPDATE
  USING (core.has_permission(id, 'org.settings.manage'))
  WITH CHECK (core.has_permission(id, 'org.settings.manage'));

CREATE POLICY org_settings_select ON core.organization_settings FOR SELECT USING (core.is_member(organization_id));
CREATE POLICY org_settings_update ON core.organization_settings FOR UPDATE
  USING (core.has_permission(organization_id, 'org.settings.manage'))
  WITH CHECK (core.has_permission(organization_id, 'org.settings.manage'));

-- Katalóg oprávnení a roly.
CREATE POLICY permissions_select ON core.permissions FOR SELECT USING (auth.uid() IS NOT NULL);
CREATE POLICY roles_select ON core.roles FOR SELECT USING (
  (organization_id IS NULL AND auth.uid() IS NOT NULL) OR core.is_member(organization_id));
CREATE POLICY roles_insert ON core.roles FOR INSERT WITH CHECK (
  NOT is_system AND core.has_permission(organization_id, 'roles.manage'));
CREATE POLICY roles_update ON core.roles FOR UPDATE
  USING (NOT is_system AND core.has_permission(organization_id, 'roles.manage'))
  WITH CHECK (NOT is_system AND core.has_permission(organization_id, 'roles.manage'));
CREATE POLICY roles_delete ON core.roles FOR DELETE USING (
  NOT is_system AND core.has_permission(organization_id, 'roles.manage'));

CREATE POLICY role_permissions_select ON core.role_permissions FOR SELECT USING (
  EXISTS (SELECT 1 FROM core.roles r WHERE r.id = role_id
          AND ((r.organization_id IS NULL AND auth.uid() IS NOT NULL) OR core.is_member(r.organization_id))));
CREATE POLICY role_permissions_write ON core.role_permissions FOR ALL
  USING (EXISTS (SELECT 1 FROM core.roles r WHERE r.id = role_id AND NOT r.is_system
                 AND core.has_permission(r.organization_id, 'roles.manage')))
  WITH CHECK (EXISTS (SELECT 1 FROM core.roles r WHERE r.id = role_id AND NOT r.is_system
                      AND core.has_permission(r.organization_id, 'roles.manage')));

-- Členstvá.
CREATE POLICY user_roles_select ON core.user_roles FOR SELECT USING (
  (user_id = auth.uid()) OR core.has_permission(organization_id, 'users.read'));
CREATE POLICY user_roles_insert ON core.user_roles FOR INSERT WITH CHECK (
  core.has_permission(organization_id, 'users.manage'));
CREATE POLICY user_roles_update ON core.user_roles FOR UPDATE
  USING (core.has_permission(organization_id, 'users.manage'))
  WITH CHECK (core.has_permission(organization_id, 'users.manage'));
CREATE POLICY user_roles_delete ON core.user_roles FOR DELETE USING (
  core.has_permission(organization_id, 'users.manage'));

CREATE POLICY overrides_select ON core.user_permission_overrides FOR SELECT USING (
  user_id = auth.uid() OR core.has_permission(organization_id, 'users.manage'));
CREATE POLICY overrides_write ON core.user_permission_overrides FOR ALL
  USING (core.has_permission(organization_id, 'users.manage'))
  WITH CHECK (core.has_permission(organization_id, 'users.manage') AND user_id <> auth.uid());

CREATE POLICY assignments_select ON core.user_project_assignments FOR SELECT USING (
  user_id = auth.uid()
  OR core.has_permission(organization_id, 'users.read')
  OR core.has_project_permission(project_id, 'project.members.manage'));
CREATE POLICY assignments_write ON core.user_project_assignments FOR ALL
  USING (core.has_project_permission(project_id, 'project.members.manage'))
  WITH CHECK (core.has_project_permission(project_id, 'project.members.manage'));

CREATE POLICY invitations_select ON core.invitations FOR SELECT USING (core.has_permission(organization_id, 'users.invite'));
CREATE POLICY invitations_insert ON core.invitations FOR INSERT WITH CHECK (core.has_permission(organization_id, 'users.invite'));
CREATE POLICY invitations_update ON core.invitations FOR UPDATE
  USING (core.has_permission(organization_id, 'users.invite'))
  WITH CHECK (core.has_permission(organization_id, 'users.invite'));

-- Audit: iba čítanie s audit.read; zápis výlučne cez triggery.
CREATE POLICY audit_select ON core.audit_logs FOR SELECT USING (core.has_permission(organization_id, 'audit.read'));
CREATE POLICY security_events_select ON core.security_events FOR SELECT USING (
  user_id = auth.uid() OR core.has_permission(organization_id, 'audit.read'));

-- Projekty.
CREATE POLICY projects_select ON projects.projects FOR SELECT USING (core.has_project_permission(id, 'project.read'));
CREATE POLICY projects_insert ON projects.projects FOR INSERT WITH CHECK (core.has_permission(organization_id, 'project.create'));
CREATE POLICY projects_update ON projects.projects FOR UPDATE
  USING (core.has_project_permission(id, 'project.update'))
  WITH CHECK (core.has_project_permission(id, 'project.update'));
CREATE POLICY project_history_select ON projects.project_status_history FOR SELECT USING (
  core.has_project_permission(project_id, 'project.read'));

-- ---------------------------------------------------------------------
-- Práva rolí PostgreSQL
-- ---------------------------------------------------------------------
REVOKE ALL ON ALL TABLES IN SCHEMA core, projects FROM anon, authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA core, projects FROM PUBLIC, anon;
GRANT USAGE ON SCHEMA core, projects TO authenticated, service_role;

GRANT SELECT, UPDATE (full_name) ON core.users TO authenticated;
GRANT SELECT, UPDATE (phone, avatar_path, locale, timezone) ON core.user_profiles TO authenticated;
GRANT SELECT ON core.organizations TO authenticated;
GRANT UPDATE (name, dic, ic_dph, street, city, postal_code, country, contact_person, email, phone, logo_path,
              bank_iban, bank_swift, billing_details, responsible_persons) ON core.organizations TO authenticated;
GRANT SELECT, UPDATE (default_currency, default_locale, timezone, mfa_required_for_all, audit_document_views, settings)
  ON core.organization_settings TO authenticated;
GRANT SELECT ON core.permissions TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON core.roles, core.role_permissions TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON core.user_roles, core.user_permission_overrides, core.user_project_assignments TO authenticated;
GRANT SELECT, INSERT, UPDATE ON core.invitations TO authenticated;
GRANT SELECT ON core.audit_logs, core.security_events TO authenticated;
GRANT SELECT, INSERT, UPDATE ON projects.projects TO authenticated;
GRANT SELECT ON projects.project_status_history TO authenticated;

GRANT EXECUTE ON FUNCTION core.auth_org_ids(), core.is_member(uuid), core.has_permission(uuid, text, uuid),
  core.is_assigned(uuid), core.has_project_permission(uuid, text), core.my_permissions(uuid),
  core.register_organization(jsonb), core.create_invitation(uuid, text, uuid, uuid[]),
  core.accept_invitation(text), core.log_security_event(text, uuid, jsonb) TO authenticated;
