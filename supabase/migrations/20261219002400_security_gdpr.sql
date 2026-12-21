-- =====================================================================
-- Etapa 25: dvojfaktorové prihlásenie (2FA), prihlásené zariadenia, uchovávanie a export osobných údajov (GDPR)
--  * firma môže vyžadovať 2FA: bez overenia druhým faktorom (JWT aal2) člen nevidí žiadne údaje firmy –
--    vynucuje to databáza v core.auth_org_ids, na ktorej stoja všetky oprávnenia a RLS
--  * zapnúť povinné 2FA smie iba správca, ktorý sám prihlásený s 2FA (aby sa nezamkol)
--  * používateľ vidí svoje prihlásené zariadenia (relácie Supabase Auth) a môže ich odhlásiť
--  * lehoty uchovávania: staré e-maily, bezpečnostné udalosti, audit (podľa nastavenia firmy), história AI chatu,
--    ukončené zdieľacie odkazy; spúšťa plánovaná úloha
--  * export mojich údajov (právo na prístup, čl. 15 GDPR) – iba vlastné údaje
-- =====================================================================

-- Supabase Auth tabuľky, ktoré funkcie nižšie čítajú (v Supabase existujú; tu iba pre úplnosť typov pri lokálnych testoch).
-- (lokálne ich vytvára supabase/tests/00_local_supabase_stub.sql)

ALTER TABLE core.organization_settings
  ADD COLUMN audit_retention_months integer NOT NULL DEFAULT 60 CHECK (audit_retention_months BETWEEN 24 AND 120),
  ADD COLUMN ai_history_months integer NOT NULL DEFAULT 12 CHECK (ai_history_months BETWEEN 1 AND 60);
GRANT UPDATE (audit_retention_months, ai_history_months) ON core.organization_settings TO authenticated;

CREATE OR REPLACE FUNCTION core.auth_aal2() RETURNS boolean
LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT coalesce(auth.jwt() ->> 'aal', 'aal1') = 'aal2'
$$;

-- Má používateľ nastavený (overený) druhý faktor? Potom musí byť relácia aal2 vo všetkých firmách,
-- inak by si útočník so samotným heslom obišiel 2FA priamym volaním API.
CREATE OR REPLACE FUNCTION core.auth_mfa_needed(p_required boolean) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT NOT core.auth_aal2() AND (coalesce(p_required, false)
    OR EXISTS (SELECT 1 FROM auth.mfa_factors f WHERE f.user_id = auth.uid() AND f.status::text = 'verified'))
$$;
REVOKE ALL ON FUNCTION core.auth_mfa_needed(boolean) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION core.auth_mfa_needed(boolean) TO authenticated;

-- Členstvo platí iba vtedy, ak 2FA netreba (firma ho nevyžaduje a používateľ ho nemá) alebo je relácia overená druhým faktorom.
CREATE OR REPLACE FUNCTION core.auth_org_ids() RETURNS uuid[]
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT coalesce(array_agg(DISTINCT ur.organization_id), '{}')
  FROM core.user_roles ur
  JOIN core.users u ON u.id = ur.user_id AND u.is_active
  JOIN core.organizations o ON o.id = ur.organization_id AND o.record_status = 'active'
  LEFT JOIN core.organization_settings s ON s.organization_id = o.id
  WHERE ur.user_id = auth.uid() AND ur.status = 'active' AND ur.record_status = 'active'
    AND NOT core.auth_mfa_needed(s.mfa_required_for_all)
$$;

-- Firmy, kde je používateľ členom, ale chýba mu overenie 2FA (pre UI: „nastavte si 2FA“).
CREATE OR REPLACE FUNCTION core.my_mfa_blocked_orgs() RETURNS TABLE (organization_id uuid, organization_name text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT DISTINCT o.id, o.name
  FROM core.user_roles ur
  JOIN core.organizations o ON o.id = ur.organization_id AND o.record_status = 'active'
  LEFT JOIN core.organization_settings s ON s.organization_id = ur.organization_id
  WHERE ur.user_id = auth.uid() AND ur.status = 'active' AND ur.record_status = 'active'
    AND core.auth_mfa_needed(s.mfa_required_for_all)
$$;

-- Povinné 2FA zapne iba správca prihlásený s 2FA; zmena sa zapíše do bezpečnostných udalostí.
CREATE OR REPLACE FUNCTION core.guard_org_security() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NEW.mfa_required_for_all AND NOT OLD.mfa_required_for_all AND auth.uid() IS NOT NULL AND NOT core.auth_aal2() THEN
    RAISE EXCEPTION 'Povinné dvojfaktorové prihlásenie môžete zapnúť až po tom, čo sa sami prihlásite s 2FA.' USING ERRCODE = 'P0403';
  END IF;
  IF NEW.mfa_required_for_all IS DISTINCT FROM OLD.mfa_required_for_all AND auth.uid() IS NOT NULL THEN
    INSERT INTO core.security_events (organization_id, user_id, event_type, details)
    VALUES (NEW.organization_id, auth.uid(), CASE WHEN NEW.mfa_required_for_all THEN 'mfa_required_on' ELSE 'mfa_required_off' END, '{}');
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_security BEFORE UPDATE ON core.organization_settings FOR EACH ROW EXECUTE FUNCTION core.guard_org_security();

-- ---------------------------------------------------------------- prihlásené zariadenia
CREATE OR REPLACE FUNCTION core.my_sessions()
RETURNS TABLE (id uuid, created_at timestamptz, last_seen_at timestamptz, user_agent text, ip text, aal text, is_current boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT s.id, s.created_at, coalesce(s.refreshed_at, s.updated_at, s.created_at), left(s.user_agent, 300), host(s.ip), s.aal::text,
         s.id::text = coalesce(auth.jwt() ->> 'session_id', '')
  FROM auth.sessions s
  WHERE s.user_id = auth.uid() AND (s.not_after IS NULL OR s.not_after > now())
  ORDER BY 3 DESC
  LIMIT 50
$$;

-- Odhlásenie iného zariadenia: zmaže reláciu (obnovovacie tokeny prestanú platiť; už vydaný prístupový token dobehne do svojej expirácie).
CREATE OR REPLACE FUNCTION core.revoke_session(p_session uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  IF p_session::text = coalesce(auth.jwt() ->> 'session_id', '') THEN
    RAISE EXCEPTION 'Aktuálne zariadenie odhlásite tlačidlom Odhlásiť.' USING ERRCODE = 'P0422';
  END IF;
  DELETE FROM auth.sessions WHERE id = p_session AND user_id = auth.uid();
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Zariadenie neexistuje.' USING ERRCODE = 'P0404';
  END IF;
  INSERT INTO core.security_events (user_id, event_type, details, client_ip, user_agent)
  VALUES (auth.uid(), 'session_revoked', jsonb_build_object('session_id', p_session),
          nullif(current_setting('app.client_ip', true), ''), nullif(current_setting('app.user_agent', true), ''));
END $$;

-- Prehľad pre správcu: kto z členov má zapnuté 2FA (iba áno/nie, žiadne tajomstvá).
CREATE OR REPLACE FUNCTION core.members_mfa(p_org uuid) RETURNS TABLE (user_id uuid, has_mfa boolean)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NOT core.has_permission(p_org, 'users.read') THEN
    RAISE EXCEPTION 'Na prehľad používateľov nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  RETURN QUERY
    SELECT DISTINCT ur.user_id, EXISTS (SELECT 1 FROM auth.mfa_factors f WHERE f.user_id = ur.user_id AND f.status::text = 'verified')
    FROM core.user_roles ur WHERE ur.organization_id = p_org AND ur.record_status = 'active';
END $$;

REVOKE ALL ON FUNCTION core.my_sessions(), core.revoke_session(uuid), core.members_mfa(uuid), core.my_mfa_blocked_orgs() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION core.my_sessions(), core.revoke_session(uuid), core.members_mfa(uuid), core.my_mfa_blocked_orgs() TO authenticated;

-- ---------------------------------------------------------------- lehoty uchovávania
-- Audit a bezpečnostné udalosti zostávajú nemenné; mazať ich smie iba údržbová funkcia po uplynutí lehoty (najmenej 24 mesiacov).
CREATE OR REPLACE FUNCTION core.forbid_change() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF TG_OP = 'DELETE' AND current_setting('app.retention', true) = 'on' AND OLD.created_at < now() - interval '24 months' THEN
    RETURN OLD;
  END IF;
  RAISE EXCEPTION 'Auditné záznamy nie je možné meniť ani mazať.' USING ERRCODE = 'P0403';
END $$;

CREATE OR REPLACE FUNCTION core.run_retention() RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v jsonb := '{}'; n integer;
BEGIN
  DELETE FROM core.email_outbox WHERE status IN ('sent', 'skipped', 'failed') AND created_at < now() - interval '90 days';
  GET DIAGNOSTICS n = ROW_COUNT; v := v || jsonb_build_object('emails', n);
  v := v || jsonb_build_object('inbox', core.purge_inbox());
  DELETE FROM diary.share_links WHERE coalesce(revoked_at, expires_at) < now() - interval '90 days';
  GET DIAGNOSTICS n = ROW_COUNT; v := v || jsonb_build_object('diary_links', n);
  DELETE FROM documents.markup_shares WHERE coalesce(revoked_at, expires_at) < now() - interval '90 days';
  GET DIAGNOSTICS n = ROW_COUNT; v := v || jsonb_build_object('markup_links', n);
  DELETE FROM ai.conversations c USING core.organization_settings s
   WHERE s.organization_id = c.organization_id AND c.updated_at < now() - make_interval(months => s.ai_history_months);
  GET DIAGNOSTICS n = ROW_COUNT; v := v || jsonb_build_object('ai_conversations', n);
  PERFORM set_config('app.retention', 'on', true);
  DELETE FROM core.security_events WHERE created_at < now() - interval '24 months';
  GET DIAGNOSTICS n = ROW_COUNT; v := v || jsonb_build_object('security_events', n);
  DELETE FROM core.audit_logs a USING core.organization_settings s
   WHERE s.organization_id = a.organization_id AND a.created_at < now() - make_interval(months => s.audit_retention_months);
  GET DIAGNOSTICS n = ROW_COUNT; v := v || jsonb_build_object('audit_logs', n);
  PERFORM set_config('app.retention', 'off', true);
  RETURN v;
END $$;
REVOKE ALL ON FUNCTION core.run_retention() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION core.run_retention() TO service_role;

-- ---------------------------------------------------------------- export mojich údajov
CREATE OR REPLACE FUNCTION core.export_my_data() RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE me uuid := auth.uid();
BEGIN
  IF me IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  RETURN jsonb_build_object(
    'generated_at', now(),
    'account', (SELECT to_jsonb(u) - 'id' FROM (SELECT id, email::text, full_name, is_active, created_at FROM core.users WHERE id = me) u),
    'profile', (SELECT to_jsonb(p) - 'user_id' FROM core.user_profiles p WHERE p.user_id = me),
    'memberships', (SELECT coalesce(jsonb_agg(jsonb_build_object('organization', o.name, 'role', r.name, 'status', ur.status,
                       'since', ur.created_at) ORDER BY o.name), '[]')
                    FROM core.user_roles ur JOIN core.organizations o ON o.id = ur.organization_id JOIN core.roles r ON r.id = ur.role_id
                    WHERE ur.user_id = me),
    'notification_settings', (SELECT coalesce(jsonb_agg(to_jsonb(n) - 'user_id'), '[]') FROM core.notification_prefs n WHERE n.user_id = me),
    'notifications', (SELECT coalesce(jsonb_agg(jsonb_build_object('title', i.title, 'body', i.body, 'created_at', i.created_at,
                         'read_at', i.read_at) ORDER BY i.created_at DESC), '[]') FROM core.inbox i WHERE i.user_id = me),
    'employee_records', (SELECT coalesce(jsonb_agg(jsonb_build_object('organization', o.name, 'first_name', e.first_name,
                            'last_name', e.last_name, 'personal_number', e.personal_number, 'position', e.position,
                            'employment_type', e.employment_type, 'active', e.is_active)), '[]')
                         FROM workforce.employees e JOIN core.organizations o ON o.id = e.organization_id WHERE e.user_id = me),
    'time_entries', (SELECT coalesce(jsonb_agg(jsonb_build_object('date', t.work_date, 'hours', t.hours, 'type', t.work_type,
                        'project', p.name, 'note', t.note, 'status', t.status) ORDER BY t.work_date DESC), '[]')
                     FROM workforce.time_entries t JOIN workforce.employees e ON e.id = t.employee_id
                     LEFT JOIN projects.projects p ON p.id = t.project_id WHERE e.user_id = me),
    'leave_requests', (SELECT coalesce(jsonb_agg(jsonb_build_object('type', l.leave_type, 'from', l.date_from, 'to', l.date_to,
                          'days', l.days, 'note', l.note, 'status', l.status) ORDER BY l.date_from DESC), '[]')
                       FROM workforce.leave_requests l JOIN workforce.employees e ON e.id = l.employee_id WHERE e.user_id = me),
    'chat_messages_sent', (SELECT coalesce(jsonb_agg(jsonb_build_object('conversation', coalesce(c.title, 'súkromná konverzácia'),
                              'text', m.body, 'attachment', m.attachment_name, 'created_at', m.created_at) ORDER BY m.created_at DESC), '[]')
                           FROM chat.messages m JOIN chat.conversations c ON c.id = m.conversation_id
                           WHERE m.sender_id = me AND m.deleted_at IS NULL),
    'ai_conversations', (SELECT coalesce(jsonb_agg(jsonb_build_object('title', c.title, 'created_at', c.created_at,
                            'messages', (SELECT coalesce(jsonb_agg(jsonb_build_object('role', m.role, 'content', m.content,
                                           'created_at', m.created_at) ORDER BY m.created_at), '[]')
                                         FROM ai.messages m WHERE m.conversation_id = c.id))), '[]')
                         FROM ai.conversations c WHERE c.user_id = me),
    'security_events', (SELECT coalesce(jsonb_agg(jsonb_build_object('event', s.event_type, 'ip', s.client_ip, 'created_at', s.created_at)
                           ORDER BY s.created_at DESC), '[]')
                        FROM (SELECT * FROM core.security_events WHERE user_id = me ORDER BY created_at DESC LIMIT 1000) s),
    'my_changes_in_audit', (SELECT coalesce(jsonb_agg(jsonb_build_object('table', a.table_schema || '.' || a.table_name,
                               'action', a.action, 'created_at', a.created_at) ORDER BY a.created_at DESC), '[]')
                            FROM (SELECT * FROM core.audit_logs WHERE actor_user_id = me ORDER BY created_at DESC LIMIT 5000) a),
    'note', 'Export obsahuje osobné údaje vedené o vás v aplikácii. Pracovné záznamy firmy (napr. stavebný denník, faktúry) '
            || 'spravuje firma ako prevádzkovateľ; ich kópiu si vyžiadajte u nej.'
  );
END $$;
REVOKE ALL ON FUNCTION core.export_my_data() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION core.export_my_data() TO authenticated;
