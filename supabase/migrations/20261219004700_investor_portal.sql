-- =====================================================================
-- Etapa 49: portál investora – jeden odkaz na stavbu bez prihlásenia.
--
--  * vidí postup a termíny z harmonogramu, vybrané fotky a dokumenty a zmenové listy, ktoré môže podpísať,
--  * nikdy nevidí náklady, rozpočet, faktúry, mená pracovníkov, interné popisy ani predbežné záznamy,
--  * fotky, dokumenty a zmeny sa do portálu dostanú iba výberom človeka; dokument ostáva vo vybranej verzii,
--  * každý príjemca má vlastný odkaz (v databáze iba odtlačok), ktorý sa dá zrušiť; zmenové listy s cenou
--    vidí iba odkaz s právom podpisovať.
-- =====================================================================
CREATE SCHEMA portal;

CREATE TABLE portal.settings (
  project_id uuid PRIMARY KEY,
  organization_id uuid NOT NULL,
  message text CHECK (message IS NULL OR length(message) <= 2000),
  contact_name text CHECK (contact_name IS NULL OR length(contact_name) <= 200),
  contact_phone text CHECK (contact_phone IS NULL OR contact_phone ~ '^[+0-9 ()/-]{5,30}$'),
  contact_email text CHECK (contact_email IS NULL OR (length(contact_email) <= 254 AND contact_email ~ '^[^@[:space:]<>,;"]+@[^@[:space:]<>,;"]+$')),
  show_activities boolean NOT NULL DEFAULT true,   -- false = iba etapy a míľniky
  version integer NOT NULL DEFAULT 1,
  updated_at timestamptz NOT NULL DEFAULT now(),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE CASCADE
);

CREATE TABLE portal.items (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  photo_id uuid REFERENCES diary.photos (id) ON DELETE CASCADE,
  version_id uuid REFERENCES documents.document_versions (id) ON DELETE CASCADE,
  consent_id uuid UNIQUE REFERENCES outbound.documents (id) ON DELETE CASCADE,   -- zmenový list v podobe, v akej sa podpisuje
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL DEFAULT auth.uid() REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE CASCADE,
  CHECK (num_nonnulls(photo_id, version_id, consent_id) = 1),
  UNIQUE (project_id, photo_id),
  UNIQUE (project_id, version_id)
);

CREATE TABLE portal.links (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  label text NOT NULL CHECK (length(btrim(label)) BETWEEN 2 AND 120),
  can_sign boolean NOT NULL DEFAULT false,
  token_hash bytea NOT NULL UNIQUE,
  expires_at timestamptz NOT NULL,
  revoked_at timestamptz,
  access_count integer NOT NULL DEFAULT 0,
  last_accessed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL DEFAULT auth.uid() REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX portal_links_project_idx ON portal.links (project_id, created_at DESC);

CREATE TRIGGER audit_row AFTER INSERT OR DELETE ON portal.items FOR EACH ROW EXECUTE FUNCTION core.audit_row();
-- Otvorenie odkazu audit nezapĺňa (počíta sa v access_count); vytvorenie a zrušenie sa auditovať musí.
CREATE TRIGGER audit_row AFTER INSERT OR DELETE OR UPDATE OF revoked_at ON portal.links FOR EACH ROW EXECUTE FUNCTION core.audit_row();

-- ---------------------------------------------------------------------
-- Správa portálu v aplikácii (kto smie zdieľať denník stavby)
-- ---------------------------------------------------------------------
CREATE FUNCTION portal._manage(p_project uuid) RETURNS uuid
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_org uuid;
BEGIN
  IF auth.uid() IS NULL THEN RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401'; END IF;
  SELECT p.organization_id INTO v_org FROM projects.projects p WHERE p.id = p_project AND p.record_status = 'active';
  IF v_org IS NULL OR NOT core.has_project_permission(p_project, 'project.read') THEN
    RAISE EXCEPTION 'Stavba neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF NOT core.has_project_permission(p_project, 'diary.share') THEN
    RAISE EXCEPTION 'Portál tejto stavby nemáte oprávnenie spravovať.' USING ERRCODE = 'P0403';
  END IF;
  RETURN v_org;
END $$;

CREATE FUNCTION portal.save_settings(p_project uuid, p_message text, p_name text, p_phone text, p_email text, p_activities boolean, p_version integer)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_org uuid := portal._manage(p_project);
BEGIN
  INSERT INTO portal.settings (project_id, organization_id, updated_by) VALUES (p_project, v_org, auth.uid()) ON CONFLICT DO NOTHING;
  -- Verzia 0 = formulár otvorený skôr, než nastavenie vzniklo.
  UPDATE portal.settings SET message = nullif(btrim(p_message), ''), contact_name = nullif(btrim(p_name), ''), contact_phone = nullif(btrim(p_phone), ''),
         contact_email = nullif(btrim(p_email), ''), show_activities = p_activities, version = version + 1, updated_at = now(), updated_by = auth.uid()
   WHERE project_id = p_project AND version = greatest(p_version, 1);
  IF NOT FOUND THEN RAISE EXCEPTION 'Nastavenie medzitým zmenil iný používateľ. Načítajte stránku znova.' USING ERRCODE = 'P0409'; END IF;
END $$;

CREATE FUNCTION portal.add_photos(p_project uuid, p_photos uuid[]) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_org uuid := portal._manage(p_project); n integer;
BEGIN
  IF NOT core.has_project_permission(p_project, 'diary.read') THEN
    RAISE EXCEPTION 'Denník tejto stavby nemáte oprávnenie čítať.' USING ERRCODE = 'P0403';
  END IF;
  IF (SELECT count(*) FROM portal.items i WHERE i.project_id = p_project AND i.photo_id IS NOT NULL) + coalesce(cardinality(p_photos), 0) > 200 THEN
    RAISE EXCEPTION 'V portáli môže byť najviac 200 fotiek. Staršie odoberte.' USING ERRCODE = 'P0422';
  END IF;
  INSERT INTO portal.items (organization_id, project_id, photo_id)
  SELECT v_org, p_project, ph.id FROM diary.photos ph WHERE ph.id = ANY (p_photos) AND ph.project_id = p_project AND ph.status = 'ready'
  ON CONFLICT DO NOTHING;
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END $$;

-- Pridá aktuálnu verziu dokumentu; staršia verzia toho istého dokumentu sa nahradí.
CREATE FUNCTION portal.add_document(p_project uuid, p_document uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_org uuid := portal._manage(p_project); v_category text; v_version uuid;
BEGIN
  SELECT d.category::text, v.id INTO v_category, v_version FROM documents.documents d
    JOIN documents.document_versions v ON v.document_id = d.id AND v.version_no = d.current_version_no AND v.status = 'ready'
   WHERE d.id = p_document AND d.project_id = p_project AND d.record_status = 'active';
  IF v_version IS NULL OR NOT core.has_project_permission(p_project, 'document.read') THEN
    RAISE EXCEPTION 'Dokument neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF v_category IN ('invoice', 'correspondence') THEN
    RAISE EXCEPTION 'Faktúry a korešpondencia sa v portáli nezobrazujú.' USING ERRCODE = 'P0422';
  END IF;
  DELETE FROM portal.items i USING documents.document_versions v
   WHERE v.id = i.version_id AND v.document_id = p_document AND i.version_id <> v_version;
  INSERT INTO portal.items (organization_id, project_id, version_id) VALUES (v_org, p_project, v_version) ON CONFLICT DO NOTHING;
END $$;

ALTER TABLE outbound.send_log DROP CONSTRAINT send_log_channel_check, DROP CONSTRAINT send_log_subject_type_check,
  ADD CONSTRAINT send_log_channel_check CHECK (channel IN ('email', 'mailto', 'sms', 'whatsapp', 'link', 'portal')),
  ADD CONSTRAINT send_log_subject_type_check CHECK (subject_type IN ('invoice', 'purchase_order', 'invitation', 'diary_share', 'change_order',
    'quality_issue', 'project_report', 'timesheet', 'transfer', 'portal_link'));

-- Zmenový list sa uloží ako PDF v podobe, ktorú objednávateľ podpíše. Kto ho smie poslať, rozhoduje outbound._target.
CREATE FUNCTION portal.add_change(p_project uuid, p_change uuid, p_title text, p_file_name text, p_content bytea) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_org uuid := portal._manage(p_project); t record; v_doc uuid;
BEGIN
  SELECT * INTO t FROM outbound._target('change_order', p_change);
  IF t.project <> p_project THEN RAISE EXCEPTION 'Zmenový list patrí k inej stavbe.' USING ERRCODE = 'P0422'; END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('portal-change:' || p_change, 0));
  IF EXISTS (SELECT 1 FROM portal.items i JOIN outbound.documents d ON d.id = i.consent_id WHERE d.subject_id = p_change AND d.response IS DISTINCT FROM 'rejected') THEN
    RAISE EXCEPTION 'Zmenový list už v portáli je.' USING ERRCODE = 'P0409';
  END IF;
  -- Po zamietnutí sa dá ten istý list ponúknuť znova; pôvodná odpoveď ostáva v histórii.
  DELETE FROM portal.items i USING outbound.documents d WHERE d.id = i.consent_id AND d.subject_id = p_change;
  SELECT c.document_id INTO v_doc FROM outbound.create_document('change_order', p_change, p_title, p_file_name, p_content, 90) c;
  -- Dokument sa otvára iba cez portál, preto platí dovtedy, kým ho firma z portálu neodoberie.
  UPDATE outbound.documents SET expires_at = now() + interval '3 years' WHERE id = v_doc;
  INSERT INTO portal.items (organization_id, project_id, consent_id) VALUES (v_org, p_project, v_doc);
  INSERT INTO outbound.send_log (organization_id, project_id, subject_type, subject_id, channel, recipient_name, document_id, created_by)
  VALUES (v_org, p_project, 'change_order', p_change, 'portal', 'Portál investora', v_doc, auth.uid());
END $$;

CREATE FUNCTION portal.remove_item(p_id uuid) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE i portal.items;
BEGIN
  SELECT * INTO i FROM portal.items WHERE id = p_id;
  IF i.id IS NULL THEN RAISE EXCEPTION 'Položka v portáli už nie je.' USING ERRCODE = 'P0404'; END IF;
  PERFORM portal._manage(i.project_id);
  DELETE FROM portal.items WHERE id = p_id;
  UPDATE outbound.documents SET revoked_at = now() WHERE id = i.consent_id AND revoked_at IS NULL;
  RETURN i.project_id;
END $$;

CREATE FUNCTION portal.create_link(p_project uuid, p_label text, p_can_sign boolean, p_days integer) RETURNS TABLE (link_id uuid, token text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_org uuid := portal._manage(p_project); v_id uuid := extensions.gen_random_uuid(); v_token text := encode(extensions.gen_random_bytes(32), 'hex');
BEGIN
  IF p_days IS NULL OR p_days NOT BETWEEN 1 AND 730 THEN RAISE EXCEPTION 'Platnosť odkazu môže byť najviac 2 roky.' USING ERRCODE = 'P0422'; END IF;
  -- Podpisuje sa cena, preto taký odkaz vytvorí iba ten, kto smie so zmenovými listami pracovať.
  IF p_can_sign AND NOT (core.has_project_permission(p_project, 'change.read')
       AND (core.has_project_permission(p_project, 'change.write') OR core.has_project_permission(p_project, 'change.approve'))) THEN
    RAISE EXCEPTION 'Odkaz na podpisovanie zmien nemáte oprávnenie vytvoriť.' USING ERRCODE = 'P0403';
  END IF;
  INSERT INTO portal.links (id, organization_id, project_id, label, can_sign, token_hash, expires_at)
  VALUES (v_id, v_org, p_project, btrim(p_label), p_can_sign, extensions.digest(v_token, 'sha256'), now() + make_interval(days => p_days));
  RETURN QUERY SELECT v_id, v_token;
END $$;

CREATE FUNCTION portal.revoke_link(p_id uuid) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_project uuid;
BEGIN
  SELECT project_id INTO v_project FROM portal.links WHERE id = p_id;
  IF v_project IS NULL THEN RAISE EXCEPTION 'Odkaz neexistuje.' USING ERRCODE = 'P0404'; END IF;
  PERFORM portal._manage(v_project);
  UPDATE portal.links SET revoked_at = now() WHERE id = p_id AND revoked_at IS NULL;
  RETURN v_project;
END $$;

-- ---------------------------------------------------------------------
-- Poslanie odkazu na portál tlačidlom Poslať
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION outbound.can_see(p_type text, p_org uuid, p_project uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT CASE p_type WHEN 'invoice' THEN core.has_project_permission(p_project, 'invoice.read')
                     WHEN 'purchase_order' THEN core.has_project_permission(p_project, 'purchase.read')
                     WHEN 'diary_share' THEN core.has_project_permission(p_project, 'diary.share')
                     WHEN 'portal_link' THEN core.has_project_permission(p_project, 'diary.share')
                     WHEN 'change_order' THEN core.has_project_permission(p_project, 'change.read')
                     WHEN 'quality_issue' THEN core.has_project_permission(p_project, 'quality.read')
                     WHEN 'project_report' THEN core.has_project_permission(p_project, 'diary.share')
                     WHEN 'transfer' THEN core.has_project_permission(p_project, 'attendance.approve')
                     WHEN 'timesheet' THEN core.has_permission(p_org, 'attendance.read.all')
                     WHEN 'invitation' THEN core.has_permission(p_org, 'users.invite') ELSE false END
$$;

ALTER FUNCTION outbound._target(text, uuid) RENAME TO _target_record;
CREATE FUNCTION outbound._target(p_type text, p_id uuid, OUT org uuid, OUT project uuid)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF p_type <> 'portal_link' THEN
    SELECT t.org, t.project INTO org, project FROM outbound._target_record(p_type, p_id) t;
    RETURN;
  END IF;
  SELECT l.organization_id, l.project_id INTO org, project FROM portal.links l WHERE l.id = p_id AND l.revoked_at IS NULL AND l.expires_at > now();
  IF org IS NULL THEN RAISE EXCEPTION 'Odkaz neexistuje alebo už neplatí.' USING ERRCODE = 'P0404'; END IF;
  PERFORM portal._manage(project);
END $$;

CREATE OR REPLACE FUNCTION outbound.token_ok(p_type text, p_id uuid, p_token text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT CASE p_type
    WHEN 'invitation' THEN EXISTS (SELECT 1 FROM core.invitations i WHERE i.id = p_id AND i.token_hash = encode(extensions.digest(p_token, 'sha256'), 'hex'))
    WHEN 'diary_share' THEN EXISTS (SELECT 1 FROM diary.share_links s WHERE s.id = p_id AND s.token_hash = extensions.digest(p_token, 'sha256'))
    WHEN 'portal_link' THEN EXISTS (SELECT 1 FROM portal.links l WHERE l.id = p_id AND l.token_hash = extensions.digest(p_token, 'sha256'))
    ELSE false END
$$;

-- ---------------------------------------------------------------------
-- Verejný pohľad (rola anon)
-- ---------------------------------------------------------------------
CREATE FUNCTION portal._by_token(p_token text) RETURNS portal.links
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE l portal.links;
BEGIN
  IF p_token ~ '^[0-9a-f]{64}$' THEN
    SELECT x.* INTO l FROM portal.links x JOIN projects.projects p ON p.id = x.project_id AND p.record_status = 'active'
     WHERE x.token_hash = extensions.digest(p_token, 'sha256') AND x.revoked_at IS NULL AND x.expires_at > now();
  END IF;
  IF l.id IS NULL THEN RAISE EXCEPTION 'Odkaz je neplatný alebo jeho platnosť skončila.' USING ERRCODE = 'P0410'; END IF;
  RETURN l;
END $$;

-- Zmenové listy v portáli. Podpis platí aj vtedy, keď ho objednávateľ dal cez iný odkaz na ten istý list.
CREATE FUNCTION portal._changes(p_project uuid)
RETURNS TABLE (item_id uuid, change_id uuid, code text, title text, total_net numeric, currency text, days_extension integer, added_at timestamptz,
               response text, response_name text, response_note text, responded_at timestamptz, can_respond boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT i.id, c.id, 'ZL-' || lpad(c.number::text, 2, '0'), c.title, c.total_net, c.currency::text, c.days_extension, i.created_at,
         r.response, r.response_name, r.response_note, r.responded_at, r.response IS NULL AND c.status = 'approved'
  FROM portal.items i JOIN outbound.documents d ON d.id = i.consent_id JOIN changes.change_orders c ON c.id = d.subject_id
  LEFT JOIN LATERAL (SELECT x.* FROM outbound.documents x WHERE x.subject_type = 'change_order' AND x.subject_id = c.id
                       AND (x.response = 'approved' OR (x.id = d.id AND x.responded_at IS NOT NULL))
                     ORDER BY x.response = 'approved' DESC, x.responded_at DESC LIMIT 1) r ON true
  WHERE i.project_id = p_project
$$;

CREATE FUNCTION portal.view(p_token text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE l portal.links := portal._by_token(p_token); s portal.settings; v_all boolean;
BEGIN
  UPDATE portal.links SET access_count = access_count + 1, last_accessed_at = now() WHERE id = l.id;
  SELECT * INTO s FROM portal.settings WHERE project_id = l.project_id;
  v_all := coalesce(s.show_activities, true);
  RETURN (SELECT jsonb_build_object('organization', o.name, 'name', p.name, 'address', p.site_address, 'message', s.message,
      'contact_name', s.contact_name, 'contact_phone', s.contact_phone, 'contact_email', s.contact_email, 'can_sign', l.can_sign, 'expires_at', l.expires_at)
    FROM projects.projects p JOIN core.organizations o ON o.id = p.organization_id WHERE p.id = l.project_id)
  || (SELECT jsonb_build_object('start_date', min(a.start_date), 'end_date', max(a.end_date),
        'progress_pct', round(sum(a.progress_pct * a.duration_days) / nullif(sum(a.duration_days), 0))) FROM schedule.activities a WHERE a.project_id = l.project_id)
  || jsonb_build_object(
    'phases', coalesce((SELECT jsonb_agg(x.j ORDER BY x.position NULLS LAST, x.start_date) FROM (
        SELECT ph.position, min(a.start_date) AS start_date, jsonb_build_object('id', ph.id, 'name', coalesce(ph.name, 'Práce'),
          'start_date', min(a.start_date), 'end_date', max(a.end_date), 'progress_pct', round(sum(a.progress_pct * a.duration_days) / sum(a.duration_days)),
          'activities', coalesce(jsonb_agg(jsonb_build_object('id', a.id, 'name', a.name, 'start_date', a.start_date, 'end_date', a.end_date,
              'progress_pct', round(a.progress_pct), 'is_milestone', a.is_milestone, 'done', a.status IN ('done', 'approved'))
              ORDER BY a.start_date, a.end_date, a.name) FILTER (WHERE v_all OR a.is_milestone), '[]'::jsonb)) AS j
        FROM schedule.activities a LEFT JOIN schedule.phases ph ON ph.id = a.phase_id WHERE a.project_id = l.project_id
        GROUP BY ph.id, ph.name, ph.position) x), '[]'::jsonb),
    'photos', coalesce((SELECT jsonb_agg(jsonb_build_object('id', i.id, 'caption', f.caption, 'taken_on', e.entry_date) ORDER BY e.entry_date DESC, f.created_at DESC)
        FROM portal.items i JOIN diary.photos f ON f.id = i.photo_id JOIN diary.entries e ON e.id = f.entry_id WHERE i.project_id = l.project_id), '[]'::jsonb),
    'documents', coalesce((SELECT jsonb_agg(jsonb_build_object('id', i.id, 'title', d.title, 'category', d.category, 'version_no', v.version_no,
          'uploaded_at', v.uploaded_at, 'size_bytes', v.size_bytes) ORDER BY d.category, d.title)
        FROM portal.items i JOIN documents.document_versions v ON v.id = i.version_id JOIN documents.documents d ON d.id = v.document_id
        WHERE i.project_id = l.project_id AND d.record_status = 'active'), '[]'::jsonb),
    'changes', CASE WHEN l.can_sign THEN coalesce((SELECT jsonb_agg(jsonb_build_object('id', c.item_id, 'code', c.code, 'title', c.title,
          'total_net', c.total_net::text, 'currency', c.currency, 'days_extension', c.days_extension, 'response', c.response,
          'response_name', c.response_name, 'responded_at', c.responded_at, 'can_respond', c.can_respond) ORDER BY c.can_respond DESC, c.code DESC)
        FROM portal._changes(l.project_id) c), '[]'::jsonb) ELSE '[]'::jsonb END);
END $$;

CREATE FUNCTION portal.file(p_token text, p_item uuid) RETURNS TABLE (kind text, storage_key text, mime_type text, file_name text, content bytea)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE l portal.links := portal._by_token(p_token); i portal.items;
BEGIN
  SELECT * INTO i FROM portal.items x WHERE x.id = p_item AND x.project_id = l.project_id;
  IF i.photo_id IS NOT NULL THEN
    RETURN QUERY SELECT 'photo', f.storage_key, f.mime_type, f.file_name, NULL::bytea FROM diary.photos f WHERE f.id = i.photo_id AND f.status = 'ready';
  ELSIF i.version_id IS NOT NULL THEN
    RETURN QUERY SELECT 'document', v.storage_key, v.mime_type, v.file_name, NULL::bytea FROM documents.document_versions v
      JOIN documents.documents d ON d.id = v.document_id AND d.record_status = 'active' WHERE v.id = i.version_id;
  ELSIF i.consent_id IS NOT NULL AND l.can_sign THEN
    UPDATE outbound.documents SET access_count = access_count + 1, last_accessed_at = now() WHERE id = i.consent_id;
    RETURN QUERY SELECT 'change', NULL::text, 'application/pdf', d.file_name, d.content FROM outbound.documents d WHERE d.id = i.consent_id AND d.content IS NOT NULL;
  END IF;
END $$;

-- Podpis alebo zamietnutie zmeny. Pravidlá aj upozornenie firmy sú tie isté ako pri zmenovom liste poslanom odkazom.
CREATE FUNCTION portal.answer(p_token text, p_item uuid, p_response text, p_name text, p_note text, p_signature bytea) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE l portal.links := portal._by_token(p_token); v_doc uuid; v_change uuid; v_once text := encode(extensions.gen_random_bytes(32), 'hex');
BEGIN
  SELECT d.id, d.subject_id INTO v_doc, v_change FROM portal.items i JOIN outbound.documents d ON d.id = i.consent_id
   WHERE i.id = p_item AND i.project_id = l.project_id AND l.can_sign FOR UPDATE OF d;
  IF v_doc IS NULL THEN RAISE EXCEPTION 'Zmenový list v portáli nie je.' USING ERRCODE = 'P0404'; END IF;
  IF EXISTS (SELECT 1 FROM outbound.documents d WHERE d.subject_type = 'change_order' AND d.subject_id = v_change AND d.response = 'approved') THEN
    RAISE EXCEPTION 'Tento zmenový list je už schválený.' USING ERRCODE = 'P0409';
  END IF;
  -- Jednorazový token existuje iba v tejto transakcii; outbound.answer dokument otvára výlučne cez token.
  UPDATE outbound.documents SET token_hash = extensions.digest(v_once, 'sha256') WHERE id = v_doc;
  PERFORM outbound.answer(v_once, p_response, NULL, p_name, p_note, p_signature);
END $$;

-- ---------------------------------------------------------------------
-- RLS a práva
-- ---------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['settings', 'items', 'links'] LOOP
    EXECUTE format('ALTER TABLE portal.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY %1$s_select ON portal.%1$I FOR SELECT USING (core.has_project_permission(project_id, ''diary.share''))', t);
  END LOOP;
END $$;
-- Zmenové listy v správe portálu: iba pre toho, kto ich smie vidieť.
CREATE FUNCTION portal.changes(p_project uuid) RETURNS SETOF jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT to_jsonb(c) FROM portal._changes(p_project) c
  WHERE core.has_project_permission(p_project, 'diary.share') AND core.has_project_permission(p_project, 'change.read') ORDER BY c.code DESC
$$;

REVOKE ALL ON ALL TABLES IN SCHEMA portal FROM PUBLIC, anon, authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA portal FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION outbound._target(text, uuid), outbound._target_record(text, uuid) FROM PUBLIC, anon, authenticated;
GRANT USAGE ON SCHEMA portal TO anon, authenticated, service_role;
GRANT SELECT ON portal.settings, portal.items TO authenticated;
-- token_hash zámerne nie je čitateľný ani pre oprávnených.
GRANT SELECT (id, organization_id, project_id, label, can_sign, expires_at, revoked_at, access_count, last_accessed_at, created_at, created_by) ON portal.links TO authenticated;
GRANT EXECUTE ON FUNCTION portal.save_settings(uuid, text, text, text, text, boolean, integer), portal.add_photos(uuid, uuid[]), portal.add_document(uuid, uuid),
  portal.add_change(uuid, uuid, text, text, bytea), portal.remove_item(uuid), portal.create_link(uuid, text, boolean, integer), portal.revoke_link(uuid),
  portal.changes(uuid) TO authenticated;
GRANT EXECUTE ON FUNCTION portal.view(text), portal.file(text, uuid), portal.answer(text, uuid, text, text, text, bytea) TO anon;

INSERT INTO core.schema_version (version) VALUES ('20261219004700') ON CONFLICT DO NOTHING;
