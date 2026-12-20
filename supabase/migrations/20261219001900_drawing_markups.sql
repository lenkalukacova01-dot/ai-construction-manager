-- =====================================================================
-- Etapa 20: značenie vo výkresoch a jeho zdieľanie
--  * značky (šípka, oblak, obdĺžnik, text, špendlík s poznámkou a fotkou, voľná čiara) na strane konkrétnej verzie výkresu
--  * súradnice sú pomerné (0–1), takže sedia pri akomkoľvek zväčšení; do novej revízie sa dajú preniesť
--  * zo značky vznikne nedostatok alebo úloha (prepojenie sa kontroluje na stavbu)
--  * zdieľanie: odkaz s obmedzenou platnosťou (aj pre sociálne siete), e-mail na adresy aj kolegom; zrušiteľné, auditované
-- =====================================================================
INSERT INTO core.permissions (code, module, description, is_sensitive) VALUES
  ('document.share.all',      'documents', 'Zdieľať výkresy so značkami mimo firmy (všetky stavby)', false),
  ('document.share.assigned', 'documents', 'Zdieľať výkresy so značkami mimo firmy (pridelené stavby)', false)
ON CONFLICT (code) DO NOTHING;

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, p.code FROM core.roles r CROSS JOIN core.permissions p
WHERE r.code = 'owner' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, 'document.share.assigned' FROM core.roles r
WHERE r.organization_id IS NULL AND r.code IN ('project_manager', 'site_manager')
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- Značky
-- ---------------------------------------------------------------------
CREATE TABLE documents.markups (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  document_id uuid NOT NULL,
  version_id uuid NOT NULL REFERENCES documents.document_versions (id) ON DELETE CASCADE,
  page integer NOT NULL DEFAULT 1 CHECK (page BETWEEN 1 AND 2000),
  kind text NOT NULL CHECK (kind IN ('arrow', 'cloud', 'rect', 'text', 'pin', 'freehand')),
  geometry jsonb NOT NULL CHECK (jsonb_typeof(geometry) = 'object' AND length(geometry::text) <= 20000),
  color text NOT NULL DEFAULT '#dc2626' CHECK (color ~ '^#[0-9a-f]{6}$'),
  text text CHECK (text IS NULL OR length(text) <= 2000),
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved')),
  photo_key text,
  photo_mime text CHECK (photo_mime IS NULL OR photo_mime IN ('image/jpeg', 'image/png')),
  photo_size integer CHECK (photo_size IS NULL OR photo_size BETWEEN 1 AND 15728640),
  photo_status text NOT NULL DEFAULT 'none' CHECK (photo_status IN ('none', 'pending', 'ready')),
  issue_id uuid REFERENCES quality.issues (id) ON DELETE SET NULL,
  task_id uuid REFERENCES tasks.tasks (id) ON DELETE SET NULL,
  carried_from uuid REFERENCES documents.markups (id) ON DELETE SET NULL,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id, document_id) REFERENCES documents.documents (organization_id, project_id, id) ON DELETE CASCADE,
  CHECK ((photo_status = 'none') = (photo_key IS NULL))
);
CREATE INDEX markups_version_idx ON documents.markups (version_id, page);
CREATE TRIGGER stamp_creator BEFORE INSERT ON documents.markups FOR EACH ROW EXECUTE FUNCTION core.stamp_creator();
CREATE TRIGGER touch_row BEFORE UPDATE ON documents.markups FOR EACH ROW EXECUTE FUNCTION core.touch_row();
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON documents.markups FOR EACH ROW EXECUTE FUNCTION core.audit_row();

-- Integrita: verzia patrí k dokumentu, fotka iba vo vlastnom priečinku značky, nedostatok/úloha z tej istej stavby.
CREATE OR REPLACE FUNCTION documents.guard_markup() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND (NEW.version_id <> OLD.version_id OR NEW.document_id <> OLD.document_id OR NEW.project_id <> OLD.project_id
                           OR NEW.page <> OLD.page OR NEW.carried_from IS DISTINCT FROM OLD.carried_from) THEN
    RAISE EXCEPTION 'Značku nemožno presunúť do iného výkresu.' USING ERRCODE = 'P0422';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM documents.document_versions v WHERE v.id = NEW.version_id AND v.document_id = NEW.document_id
                   AND v.project_id = NEW.project_id AND v.organization_id = NEW.organization_id AND v.status = 'ready') THEN
    RAISE EXCEPTION 'Verzia výkresu nepatrí k dokumentu alebo ešte nie je nahratá.' USING ERRCODE = 'P0422';
  END IF;
  IF NEW.photo_key IS NOT NULL AND NEW.photo_key NOT LIKE
       'org/' || NEW.organization_id || '/projects/' || NEW.project_id || '/markups/' || NEW.id || '/%' THEN
    RAISE EXCEPTION 'Neplatné umiestnenie fotky.' USING ERRCODE = 'P0422';
  END IF;
  IF NEW.issue_id IS NOT NULL AND NEW.issue_id IS DISTINCT FROM (CASE WHEN TG_OP = 'UPDATE' THEN OLD.issue_id END)
     AND NOT EXISTS (SELECT 1 FROM quality.issues i WHERE i.id = NEW.issue_id AND i.project_id = NEW.project_id) THEN
    RAISE EXCEPTION 'Nedostatok patrí k inej stavbe.' USING ERRCODE = 'P0422';
  END IF;
  IF NEW.task_id IS NOT NULL AND NEW.task_id IS DISTINCT FROM (CASE WHEN TG_OP = 'UPDATE' THEN OLD.task_id END)
     AND NOT EXISTS (SELECT 1 FROM tasks.tasks t WHERE t.id = NEW.task_id AND t.project_id = NEW.project_id) THEN
    RAISE EXCEPTION 'Úloha patrí k inej stavbe.' USING ERRCODE = 'P0422';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_markup BEFORE INSERT OR UPDATE ON documents.markups FOR EACH ROW EXECUTE FUNCTION documents.guard_markup();

ALTER TABLE documents.markups ENABLE ROW LEVEL SECURITY;
-- Značiť smie každý, kto výkres vidí (aj majster na stavbe); meniť a mazať autor alebo ten, kto spravuje dokumentáciu.
CREATE POLICY markups_select ON documents.markups FOR SELECT USING (core.has_project_permission(project_id, 'document.read'));
CREATE POLICY markups_insert ON documents.markups FOR INSERT WITH CHECK (
  core.has_project_permission(project_id, 'document.read') AND created_by = auth.uid());
CREATE POLICY markups_update ON documents.markups FOR UPDATE
  USING (created_by = auth.uid() OR core.has_project_permission(project_id, 'document.write'))
  WITH CHECK (core.has_project_permission(project_id, 'document.read'));
CREATE POLICY markups_delete ON documents.markups FOR DELETE
  USING (created_by = auth.uid() OR core.has_project_permission(project_id, 'document.write'));
GRANT SELECT, INSERT, DELETE ON documents.markups TO authenticated;
GRANT UPDATE (geometry, color, text, status, photo_key, photo_mime, photo_size, photo_status, issue_id, task_id)
  ON documents.markups TO authenticated;

-- ---------------------------------------------------------------------
-- Zdieľanie
-- ---------------------------------------------------------------------
CREATE TABLE documents.markup_shares (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  document_id uuid NOT NULL,
  version_id uuid NOT NULL REFERENCES documents.document_versions (id) ON DELETE CASCADE,
  page integer CHECK (page IS NULL OR page BETWEEN 1 AND 2000),
  token_hash bytea NOT NULL UNIQUE,
  label text NOT NULL CHECK (length(btrim(label)) BETWEEN 2 AND 120),
  message text CHECK (message IS NULL OR length(message) <= 1000),
  recipients text[] NOT NULL DEFAULT '{}',
  expires_at timestamptz NOT NULL,
  revoked_at timestamptz,
  revoked_by uuid REFERENCES core.users (id),
  access_count integer NOT NULL DEFAULT 0,
  last_accessed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id, document_id) REFERENCES documents.documents (organization_id, project_id, id) ON DELETE CASCADE,
  CHECK (expires_at <= created_at + interval '30 days 1 minute')
);
CREATE INDEX markup_shares_doc_idx ON documents.markup_shares (document_id, created_at DESC);
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON documents.markup_shares FOR EACH ROW EXECUTE FUNCTION core.audit_row();
ALTER TABLE documents.markup_shares ENABLE ROW LEVEL SECURITY;
CREATE POLICY markup_shares_select ON documents.markup_shares FOR SELECT USING (core.has_project_permission(project_id, 'document.read'));
GRANT SELECT ON documents.markup_shares TO authenticated;     -- vznik a zrušenie iba cez funkcie nižšie

-- E-maily aj na adresy mimo aplikácie (zdieľanie výkresu) a na správy v chate.
ALTER TABLE core.email_outbox ALTER COLUMN user_id DROP NOT NULL;
ALTER TABLE core.email_outbox ADD COLUMN to_email text CHECK (to_email IS NULL OR (length(to_email) <= 254
  AND to_email ~ '^[^@[:space:]<>,;"]+@[^@[:space:]<>,;"]+\.[^@[:space:]<>,;"]+$'));
ALTER TABLE core.email_outbox ADD CONSTRAINT email_outbox_recipient CHECK ((user_id IS NULL) <> (to_email IS NULL));
ALTER TABLE core.email_outbox DROP CONSTRAINT email_outbox_kind_check;
ALTER TABLE core.email_outbox ADD CONSTRAINT email_outbox_kind_check
  CHECK (kind IN ('leave_request', 'leave_decision', 'hr_expiry', 'purchase_request', 'purchase_decision', 'quality_issue',
                  'safety_report', 'markup_share', 'chat_message'));
CREATE INDEX email_outbox_external_idx ON core.email_outbox (organization_id, created_at) WHERE to_email IS NOT NULL;

DROP FUNCTION core.claim_emails(integer);
CREATE FUNCTION core.claim_emails(p_limit integer DEFAULT 50)
RETURNS TABLE (id uuid, to_email text, to_name text, subject text, body text, link_path text, attempts integer, external boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  RETURN QUERY
  WITH picked AS (
    SELECT x.id FROM core.email_outbox x
    WHERE x.status IN ('pending', 'sending') AND x.next_attempt_at <= now()
    ORDER BY x.next_attempt_at LIMIT least(greatest(p_limit, 1), 200)
    FOR UPDATE SKIP LOCKED)
  UPDATE core.email_outbox x SET status = 'sending', attempts = x.attempts + 1, next_attempt_at = now() + interval '15 minutes'
  FROM picked LEFT JOIN core.email_outbox o ON o.id = picked.id LEFT JOIN core.users u ON u.id = o.user_id
  WHERE x.id = picked.id
  RETURNING x.id, coalesce(u.email::text, x.to_email), u.full_name, x.subject, x.body, x.link_path, x.attempts, x.to_email IS NOT NULL;
END $$;
REVOKE ALL ON FUNCTION core.claim_emails(integer) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION core.claim_emails(integer) TO service_role;

-- Vytvorí zdieľací odkaz a pošle ho e-mailom (adresám aj kolegom, ktorí výkres smú vidieť). Vráti token iba raz.
CREATE OR REPLACE FUNCTION documents.create_markup_share(p_version uuid, p_page integer, p_label text, p_days integer,
                                                         p_message text, p_emails text[], p_users uuid[])
RETURNS TABLE (share_id uuid, token text, emailed integer, skipped integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  v documents.document_versions; d documents.documents; v_token text := encode(extensions.gen_random_bytes(32), 'hex');
  v_id uuid := extensions.gen_random_uuid(); v_email text; v_user uuid; v_prev text; v_ok boolean; v_sent integer := 0;
  v_skip integer := 0; v_from text; v_proj text; v_today integer; v_emails text[];
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  SELECT * INTO v FROM documents.document_versions WHERE id = p_version;
  IF v.id IS NULL OR NOT core.has_project_permission(v.project_id, 'document.read') THEN
    RAISE EXCEPTION 'Výkres neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF NOT core.has_project_permission(v.project_id, 'document.share') THEN
    RAISE EXCEPTION 'Zdieľať výkresy tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF v.status <> 'ready' THEN
    RAISE EXCEPTION 'Verzia výkresu ešte nie je nahratá.' USING ERRCODE = 'P0409';
  END IF;
  IF p_days IS NULL OR p_days < 1 OR p_days > 30 THEN
    RAISE EXCEPTION 'Platnosť odkazu musí byť 1 až 30 dní.' USING ERRCODE = 'P0422';
  END IF;
  v_emails := ARRAY(SELECT DISTINCT lower(btrim(e)) FROM unnest(coalesce(p_emails, '{}')) e WHERE btrim(e) <> '');
  IF coalesce(array_length(v_emails, 1), 0) + coalesce(array_length(p_users, 1), 0) > 20 THEN
    RAISE EXCEPTION 'Naraz možno poslať najviac 20 príjemcom.' USING ERRCODE = 'P0422';
  END IF;
  -- ochrana pred zneužitím: najviac 100 e-mailov mimo aplikácie za deň na firmu
  SELECT count(*) INTO v_today FROM core.email_outbox
   WHERE organization_id = v.organization_id AND to_email IS NOT NULL AND created_at > now() - interval '1 day';
  IF v_today + coalesce(array_length(v_emails, 1), 0) > 100 THEN
    RAISE EXCEPTION 'Denný limit e-mailov mimo aplikácie (100) je vyčerpaný. Skúste to zajtra.' USING ERRCODE = 'P0429';
  END IF;
  SELECT * INTO d FROM documents.documents WHERE id = v.document_id;
  SELECT project_number INTO v_proj FROM projects.projects WHERE id = v.project_id;
  SELECT full_name INTO v_from FROM core.users WHERE id = auth.uid();

  INSERT INTO documents.markup_shares (id, organization_id, project_id, document_id, version_id, page, token_hash, label, message,
                                       recipients, expires_at, created_by)
  VALUES (v_id, v.organization_id, v.project_id, v.document_id, v.id, p_page, extensions.digest(v_token, 'sha256'), btrim(p_label),
          nullif(btrim(coalesce(p_message, '')), ''), v_emails, now() + make_interval(days => p_days), auth.uid());

  FOREACH v_email IN ARRAY v_emails LOOP
    IF v_email !~ '^[^@[:space:]<>,;"]+@[^@[:space:]<>,;"]+\.[^@[:space:]<>,;"]+$' OR length(v_email) > 254 THEN
      RAISE EXCEPTION 'Neplatná e-mailová adresa: %', left(v_email, 60) USING ERRCODE = 'P0422';
    END IF;
    INSERT INTO core.email_outbox (organization_id, to_email, kind, subject, body, link_path, dedup_key)
    VALUES (v.organization_id, v_email, 'markup_share', left(coalesce(v_from, 'Kolega') || ' vám posiela výkres ' || d.title, 200),
            coalesce(v_from, 'Kolega') || ' vám zdieľa výkres „' || d.title || '“ (stavba ' || v_proj || ', verzia ' || v.version_no
              || ') so značkami.' || coalesce(E'\n\nSpráva: ' || nullif(btrim(coalesce(p_message, '')), ''), '')
              || E'\n\nOdkaz platí do ' || to_char((now() + make_interval(days => p_days)) AT TIME ZONE 'Europe/Bratislava', 'DD.MM.YYYY')
              || '. Nepreposielajte ho ďalej, ak to odosielateľ nepovolil.',
            '/share/markup/' || v_token, 'markup_share:' || v_id || ':' || v_email);
    v_sent := v_sent + 1;
  END LOOP;

  FOREACH v_user IN ARRAY coalesce(p_users, '{}') LOOP
    v_ok := EXISTS (SELECT 1 FROM core.user_roles ur WHERE ur.organization_id = v.organization_id AND ur.user_id = v_user
                     AND ur.status = 'active' AND ur.record_status = 'active');
    IF v_ok THEN
      v_prev := core._act_as(v_user);
      v_ok := core.has_project_permission(v.project_id, 'document.read');
      PERFORM core._act_restore(v_prev);
    END IF;
    IF v_ok THEN
      INSERT INTO core.email_outbox (organization_id, user_id, kind, subject, body, link_path, dedup_key)
      VALUES (v.organization_id, v_user, 'markup_share', left(coalesce(v_from, 'Kolega') || ' vám posiela výkres ' || d.title, 200),
              coalesce(v_from, 'Kolega') || ' vás upozorňuje na značky vo výkrese „' || d.title || '“ (stavba ' || v_proj || ').'
                || coalesce(E'\n\nSpráva: ' || nullif(btrim(coalesce(p_message, '')), ''), ''),
              '/projects/' || v.project_id || '/documents/' || v.document_id || '/markup?version=' || v.id
                || coalesce('&page=' || p_page, ''),
              'markup_share:' || v_id || ':' || v_user)
      ON CONFLICT (dedup_key) DO NOTHING;
      v_sent := v_sent + 1;
    ELSE
      v_skip := v_skip + 1;      -- kolega výkres vidieť nesmie (alebo nie je členom firmy)
    END IF;
  END LOOP;
  RETURN QUERY SELECT v_id, v_token, v_sent, v_skip;
END $$;

CREATE OR REPLACE FUNCTION documents.revoke_markup_share(p_share uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE s documents.markup_shares;
BEGIN
  SELECT * INTO s FROM documents.markup_shares WHERE id = p_share;
  IF s.id IS NULL OR NOT core.has_project_permission(s.project_id, 'document.read') THEN
    RAISE EXCEPTION 'Odkaz neexistuje.' USING ERRCODE = 'P0404';
  END IF;
  IF s.created_by <> auth.uid() AND NOT core.has_project_permission(s.project_id, 'document.share') THEN
    RAISE EXCEPTION 'Zrušiť odkaz môže jeho autor alebo ten, kto smie výkresy zdieľať.' USING ERRCODE = 'P0403';
  END IF;
  UPDATE documents.markup_shares SET revoked_at = coalesce(revoked_at, now()), revoked_by = coalesce(revoked_by, auth.uid())
   WHERE id = p_share;
END $$;

-- Verejný prístup cez token: vráti výkres a značky (aj úložiskový kľúč – ten API klientovi nikdy nevráti).
CREATE OR REPLACE FUNCTION documents.shared_markups(p_token text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE s documents.markup_shares; v documents.document_versions; r jsonb;
BEGIN
  SELECT * INTO s FROM documents.markup_shares WHERE token_hash = extensions.digest(p_token, 'sha256');
  IF s.id IS NULL OR s.revoked_at IS NOT NULL OR s.expires_at < now() THEN
    RAISE EXCEPTION 'Odkaz neexistuje, vypršal alebo bol zrušený.' USING ERRCODE = 'P0404';
  END IF;
  UPDATE documents.markup_shares SET access_count = access_count + 1, last_accessed_at = now() WHERE id = s.id;
  SELECT * INTO v FROM documents.document_versions WHERE id = s.version_id;
  SELECT jsonb_build_object(
    'label', s.label, 'message', s.message, 'page', s.page, 'expires_at', s.expires_at,
    'organization', (SELECT name FROM core.organizations WHERE id = s.organization_id),
    'project', (SELECT jsonb_build_object('number', p.project_number, 'name', p.name) FROM projects.projects p WHERE p.id = s.project_id),
    'document', (SELECT title FROM documents.documents WHERE id = s.document_id),
    'version_no', v.version_no, 'file_name', v.file_name, 'mime_type', v.mime_type, 'storage_key', v.storage_key,
    'shared_by', (SELECT full_name FROM core.users WHERE id = s.created_by),
    'markups', coalesce((SELECT jsonb_agg(jsonb_build_object(
        'id', m.id, 'page', m.page, 'kind', m.kind, 'geometry', m.geometry, 'color', m.color, 'text', m.text, 'status', m.status,
        'photo_key', CASE WHEN m.photo_status = 'ready' THEN m.photo_key END, 'photo_mime', m.photo_mime) ORDER BY m.created_at)
      FROM documents.markups m WHERE m.version_id = s.version_id AND (s.page IS NULL OR m.page = s.page)), '[]'::jsonb))
  INTO r;
  RETURN r;
END $$;
REVOKE ALL ON FUNCTION documents.shared_markups(text) FROM PUBLIC, anon, authenticated;

-- Anonymný prístup ide iba cez samostatnú schému s jedinou funkciou, aby anon nevidel ostatné funkcie schémy documents.
CREATE SCHEMA IF NOT EXISTS sharing;
REVOKE ALL ON SCHEMA sharing FROM PUBLIC;
CREATE OR REPLACE FUNCTION sharing.markups(p_token text) RETURNS jsonb
LANGUAGE sql SECURITY DEFINER SET search_path = '' AS $$ SELECT documents.shared_markups(p_token) $$;
REVOKE ALL ON FUNCTION sharing.markups(text) FROM PUBLIC;
GRANT USAGE ON SCHEMA sharing TO anon, authenticated;
GRANT EXECUTE ON FUNCTION sharing.markups(text) TO anon, authenticated;
GRANT EXECUTE ON FUNCTION documents.create_markup_share(uuid, integer, text, integer, text, text[], uuid[]),
                          documents.revoke_markup_share(uuid) TO authenticated;
