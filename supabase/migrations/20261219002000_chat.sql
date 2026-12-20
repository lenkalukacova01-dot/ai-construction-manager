-- =====================================================================
-- Etapa 21: chat medzi používateľmi (ako Messenger)
--  * súkromné konverzácie 1:1 a skupiny (voliteľne k stavbe), iba medzi aktívnymi členmi tej istej firmy
--  * správy s textom, fotkou alebo PDF prílohou a s odkazom na výkres so značkami
--  * prečítanie (videné), neprečítané správy, stlmenie, e-mailové upozornenie najviac raz za hodinu na konverzáciu
--  * zápis iba cez funkcie, čítanie iba pre členov konverzácie (RLS)
-- =====================================================================
CREATE SCHEMA IF NOT EXISTS chat;
GRANT USAGE ON SCHEMA chat TO authenticated, service_role;

CREATE TABLE chat.conversations (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('direct', 'group')),
  title text CHECK (title IS NULL OR length(btrim(title)) BETWEEN 1 AND 120),
  project_id uuid REFERENCES projects.projects (id) ON DELETE SET NULL,
  direct_key text UNIQUE,
  last_message_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  CHECK ((kind = 'direct') = (direct_key IS NOT NULL)),
  CHECK (kind = 'direct' OR title IS NOT NULL)
);
CREATE INDEX conversations_org_idx ON chat.conversations (organization_id, last_message_at DESC NULLS LAST);

CREATE TABLE chat.members (
  conversation_id uuid NOT NULL REFERENCES chat.conversations (id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES core.users (id) ON DELETE CASCADE,
  organization_id uuid NOT NULL,
  role text NOT NULL DEFAULT 'member' CHECK (role IN ('admin', 'member')),
  joined_at timestamptz NOT NULL DEFAULT now(),
  left_at timestamptz,
  last_read_at timestamptz NOT NULL DEFAULT now(),
  muted boolean NOT NULL DEFAULT false,
  PRIMARY KEY (conversation_id, user_id)
);
CREATE INDEX members_user_idx ON chat.members (user_id, organization_id) WHERE left_at IS NULL;

CREATE TABLE chat.messages (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  conversation_id uuid NOT NULL REFERENCES chat.conversations (id) ON DELETE CASCADE,
  organization_id uuid NOT NULL,
  sender_id uuid REFERENCES core.users (id),
  kind text NOT NULL DEFAULT 'text' CHECK (kind IN ('text', 'system')),
  body text CHECK (body IS NULL OR length(body) <= 4000),
  markup_version_id uuid REFERENCES documents.document_versions (id) ON DELETE SET NULL,
  markup_page integer CHECK (markup_page IS NULL OR markup_page BETWEEN 1 AND 2000),
  attachment_key text,
  attachment_name text CHECK (attachment_name IS NULL OR length(attachment_name) <= 200),
  attachment_mime text CHECK (attachment_mime IS NULL OR attachment_mime IN ('image/jpeg', 'image/png', 'application/pdf')),
  attachment_size integer CHECK (attachment_size IS NULL OR attachment_size BETWEEN 1 AND 26214400),
  attachment_status text NOT NULL DEFAULT 'none' CHECK (attachment_status IN ('none', 'pending', 'ready')),
  edited_at timestamptz,
  deleted_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK ((attachment_status = 'none') = (attachment_key IS NULL)),
  CHECK (deleted_at IS NOT NULL OR kind = 'system' OR body IS NOT NULL OR markup_version_id IS NOT NULL OR attachment_key IS NOT NULL)
);
CREATE INDEX messages_conv_idx ON chat.messages (conversation_id, created_at DESC);

-- Je prihlásený používateľ aktívnym členom konverzácie (a stále členom firmy)?
CREATE OR REPLACE FUNCTION chat.is_member(p_conv uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (SELECT 1 FROM chat.members m WHERE m.conversation_id = p_conv AND m.user_id = auth.uid() AND m.left_at IS NULL
                   AND core.is_member(m.organization_id))
$$;

ALTER TABLE chat.conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat.members ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat.messages ENABLE ROW LEVEL SECURITY;
CREATE POLICY conversations_select ON chat.conversations FOR SELECT USING (chat.is_member(id));
CREATE POLICY members_select ON chat.members FOR SELECT USING (chat.is_member(conversation_id));
-- Rozpracovanú prílohu vidí iba odosielateľ.
CREATE POLICY messages_select ON chat.messages FOR SELECT
  USING (chat.is_member(conversation_id) AND (attachment_status <> 'pending' OR sender_id = auth.uid()));
GRANT SELECT ON chat.conversations, chat.members, chat.messages TO authenticated;   -- zápis iba cez funkcie nižšie

CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON chat.conversations FOR EACH ROW EXECUTE FUNCTION core.audit_row();
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON chat.members FOR EACH ROW EXECUTE FUNCTION core.audit_row();

-- E-mailové upozornenie na chat sa dá vypnúť v „Moje upozornenia“.
ALTER TABLE core.notification_prefs ADD COLUMN email_chat boolean NOT NULL DEFAULT true;
GRANT UPDATE (email_chat) ON core.notification_prefs TO authenticated;

CREATE OR REPLACE FUNCTION core.enqueue_email(p_org uuid, p_user uuid, p_kind text, p_subject text, p_body text,
                                              p_link text, p_dedup text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE pr core.notification_prefs; v_on boolean;
BEGIN
  IF p_user IS NULL OR NOT EXISTS (SELECT 1 FROM core.user_roles ur WHERE ur.organization_id = p_org AND ur.user_id = p_user
                                     AND ur.status = 'active' AND ur.record_status = 'active') THEN
    RETURN;
  END IF;
  SELECT * INTO pr FROM core.notification_prefs WHERE organization_id = p_org AND user_id = p_user;
  v_on := CASE WHEN p_kind IN ('leave_request', 'leave_decision') THEN pr.email_leave
               WHEN p_kind = 'hr_expiry' THEN pr.email_hr_expiry
               WHEN p_kind IN ('quality_issue', 'safety_report') THEN pr.email_quality
               WHEN p_kind = 'chat_message' THEN pr.email_chat
               ELSE pr.email_purchase END;
  IF pr.user_id IS NOT NULL AND NOT v_on THEN
    RETURN;
  END IF;
  INSERT INTO core.email_outbox (organization_id, user_id, kind, subject, body, link_path, dedup_key)
  VALUES (p_org, p_user, p_kind, left(p_subject, 200), p_body, p_link, p_dedup)
  ON CONFLICT (dedup_key) DO NOTHING;
END $$;
REVOKE ALL ON FUNCTION core.enqueue_email(uuid, uuid, text, text, text, text, text) FROM PUBLIC, anon, authenticated;

-- Aktívny člen firmy?
CREATE OR REPLACE FUNCTION chat._org_user(p_org uuid, p_user uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (SELECT 1 FROM core.user_roles ur WHERE ur.organization_id = p_org AND ur.user_id = p_user
                   AND ur.status = 'active' AND ur.record_status = 'active')
$$;

CREATE OR REPLACE FUNCTION chat._require_member(p_conv uuid) RETURNS chat.conversations
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE c chat.conversations;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  SELECT * INTO c FROM chat.conversations WHERE id = p_conv;
  IF c.id IS NULL OR NOT chat.is_member(p_conv) THEN
    RAISE EXCEPTION 'Konverzácia neexistuje alebo v nej nie ste.' USING ERRCODE = 'P0404';
  END IF;
  RETURN c;
END $$;

CREATE OR REPLACE FUNCTION chat._system(p_conv uuid, p_org uuid, p_text text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = '' AS $$
  INSERT INTO chat.messages (conversation_id, organization_id, sender_id, kind, body) VALUES (p_conv, p_org, auth.uid(), 'system', p_text)
$$;

-- Konverzácia 1:1 (existujúca sa znovu použije; kto ju opustil, vráti sa do nej).
CREATE OR REPLACE FUNCTION chat.start_direct(p_org uuid, p_user uuid) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_key text; v_id uuid;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  IF NOT core.is_member(p_org) THEN
    RAISE EXCEPTION 'Organizácia neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF p_user = auth.uid() OR NOT chat._org_user(p_org, p_user) THEN
    RAISE EXCEPTION 'Kolega nie je aktívnym členom firmy.' USING ERRCODE = 'P0422';
  END IF;
  v_key := p_org || ':' || least(auth.uid(), p_user) || ':' || greatest(auth.uid(), p_user);
  SELECT id INTO v_id FROM chat.conversations WHERE direct_key = v_key;
  IF v_id IS NULL THEN
    INSERT INTO chat.conversations (organization_id, kind, direct_key, created_by) VALUES (p_org, 'direct', v_key, auth.uid())
    ON CONFLICT (direct_key) DO NOTHING RETURNING id INTO v_id;
    IF v_id IS NULL THEN
      SELECT id INTO v_id FROM chat.conversations WHERE direct_key = v_key;
    END IF;
  END IF;
  INSERT INTO chat.members (conversation_id, user_id, organization_id, role)
  VALUES (v_id, auth.uid(), p_org, 'admin'), (v_id, p_user, p_org, 'admin')
  ON CONFLICT (conversation_id, user_id) DO UPDATE SET left_at = NULL WHERE chat.members.user_id = auth.uid();
  RETURN v_id;
END $$;

-- Skupina (napr. tím stavby). Stavbu môže pripojiť iba ten, kto ju vidí.
CREATE OR REPLACE FUNCTION chat.create_group(p_org uuid, p_title text, p_users uuid[], p_project uuid) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_id uuid; v_user uuid; v_n integer := 0;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  IF NOT core.is_member(p_org) THEN
    RAISE EXCEPTION 'Organizácia neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF length(btrim(coalesce(p_title, ''))) NOT BETWEEN 1 AND 120 THEN
    RAISE EXCEPTION 'Zadajte názov skupiny (najviac 120 znakov).' USING ERRCODE = 'P0422';
  END IF;
  IF coalesce(array_length(p_users, 1), 0) > 100 THEN
    RAISE EXCEPTION 'Skupina môže mať najviac 100 členov.' USING ERRCODE = 'P0422';
  END IF;
  IF p_project IS NOT NULL AND NOT EXISTS (SELECT 1 FROM projects.projects p WHERE p.id = p_project AND p.organization_id = p_org
                                             AND core.has_project_permission(p.id, 'project.read')) THEN
    RAISE EXCEPTION 'Stavba neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0422';
  END IF;
  INSERT INTO chat.conversations (organization_id, kind, title, project_id, created_by)
  VALUES (p_org, 'group', btrim(p_title), p_project, auth.uid()) RETURNING id INTO v_id;
  INSERT INTO chat.members (conversation_id, user_id, organization_id, role) VALUES (v_id, auth.uid(), p_org, 'admin');
  FOREACH v_user IN ARRAY coalesce(p_users, '{}') LOOP
    IF v_user <> auth.uid() AND chat._org_user(p_org, v_user) THEN
      INSERT INTO chat.members (conversation_id, user_id, organization_id) VALUES (v_id, v_user, p_org) ON CONFLICT DO NOTHING;
      v_n := v_n + 1;
    END IF;
  END LOOP;
  IF v_n = 0 THEN
    RAISE EXCEPTION 'Pridajte do skupiny aspoň jedného kolegu z firmy.' USING ERRCODE = 'P0422';
  END IF;
  PERFORM chat._system(v_id, p_org, 'vytvoril(a) skupinu');
  RETURN v_id;
END $$;

CREATE OR REPLACE FUNCTION chat.add_members(p_conv uuid, p_users uuid[]) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE c chat.conversations := chat._require_member(p_conv); v_user uuid; v_n integer := 0;
BEGIN
  IF c.kind <> 'group' THEN
    RAISE EXCEPTION 'Do konverzácie 1:1 nemožno pridávať ľudí. Vytvorte skupinu.' USING ERRCODE = 'P0422';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM chat.members WHERE conversation_id = p_conv AND user_id = auth.uid() AND role = 'admin') THEN
    RAISE EXCEPTION 'Členov pridáva správca skupiny.' USING ERRCODE = 'P0403';
  END IF;
  FOREACH v_user IN ARRAY coalesce(p_users, '{}') LOOP
    IF chat._org_user(c.organization_id, v_user) THEN
      INSERT INTO chat.members (conversation_id, user_id, organization_id) VALUES (p_conv, v_user, c.organization_id)
      ON CONFLICT (conversation_id, user_id) DO UPDATE SET left_at = NULL, joined_at = now() WHERE chat.members.left_at IS NOT NULL;
      v_n := v_n + 1;
    END IF;
  END LOOP;
  IF v_n > 0 THEN
    PERFORM chat._system(p_conv, c.organization_id, 'pridal(a) do skupiny ' || v_n || ' kolegov');
  END IF;
  RETURN v_n;
END $$;

CREATE OR REPLACE FUNCTION chat.leave(p_conv uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE c chat.conversations := chat._require_member(p_conv);
BEGIN
  IF c.kind = 'group' THEN
    PERFORM chat._system(p_conv, c.organization_id, 'opustil(a) skupinu');
    -- posledný správca odovzdá správu najstaršiemu členovi
    IF NOT EXISTS (SELECT 1 FROM chat.members WHERE conversation_id = p_conv AND role = 'admin' AND left_at IS NULL AND user_id <> auth.uid()) THEN
      UPDATE chat.members SET role = 'admin' WHERE conversation_id = p_conv AND user_id = (
        SELECT user_id FROM chat.members WHERE conversation_id = p_conv AND left_at IS NULL AND user_id <> auth.uid()
        ORDER BY joined_at LIMIT 1);
    END IF;
  END IF;
  UPDATE chat.members SET left_at = now() WHERE conversation_id = p_conv AND user_id = auth.uid();
END $$;

CREATE OR REPLACE FUNCTION chat.mark_read(p_conv uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  PERFORM chat._require_member(p_conv);
  UPDATE chat.members SET last_read_at = greatest(last_read_at, now()) WHERE conversation_id = p_conv AND user_id = auth.uid();
END $$;

CREATE OR REPLACE FUNCTION chat.set_muted(p_conv uuid, p_muted boolean) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  PERFORM chat._require_member(p_conv);
  UPDATE chat.members SET muted = coalesce(p_muted, false) WHERE conversation_id = p_conv AND user_id = auth.uid();
END $$;

-- Po zverejnení správy: posun konverzácie a e-mail ostatným (najviac 1 za hodinu na konverzáciu, nie stlmeným).
CREATE OR REPLACE FUNCTION chat._after_send(p_msg uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE m chat.messages; c chat.conversations; r record; v_from text; v_title text; v_what text;
BEGIN
  SELECT * INTO m FROM chat.messages WHERE id = p_msg;
  SELECT * INTO c FROM chat.conversations WHERE id = m.conversation_id;
  UPDATE chat.conversations SET last_message_at = m.created_at WHERE id = c.id AND (last_message_at IS NULL OR last_message_at < m.created_at);
  UPDATE chat.members SET last_read_at = greatest(last_read_at, now()) WHERE conversation_id = c.id AND user_id = m.sender_id;
  SELECT full_name INTO v_from FROM core.users WHERE id = m.sender_id;
  v_title := CASE WHEN c.kind = 'group' THEN 'v skupine „' || c.title || '“' ELSE 'v súkromnej správe' END;
  v_what := CASE WHEN m.body IS NOT NULL THEN left(m.body, 160) || CASE WHEN length(m.body) > 160 THEN '…' ELSE '' END
                 WHEN m.markup_version_id IS NOT NULL THEN 'Poslal(a) výkres so značkami.'
                 ELSE 'Poslal(a) prílohu.' END;
  FOR r IN SELECT mb.user_id FROM chat.members mb WHERE mb.conversation_id = c.id AND mb.left_at IS NULL AND NOT mb.muted
             AND mb.user_id <> m.sender_id LOOP
    PERFORM core.enqueue_email(c.organization_id, r.user_id, 'chat_message',
      'Nová správa od ' || coalesce(v_from, 'kolegu') || CASE WHEN c.kind = 'group' THEN ' (' || c.title || ')' ELSE '' END,
      coalesce(v_from, 'Kolega') || ' vám napísal(a) ' || v_title || E':\n\n' || v_what,
      '/chat/' || c.id, 'chat:' || c.id || ':' || r.user_id || ':' || to_char(now() AT TIME ZONE 'UTC', 'YYYYMMDDHH24'));
  END LOOP;
END $$;

-- Odoslanie správy. Príloha sa nahrá priamo do úložiska a zverejní až po overení (chat.finish_attachment).
CREATE OR REPLACE FUNCTION chat.send_message(p_id uuid, p_conv uuid, p_body text, p_markup_version uuid, p_markup_page integer,
                                             p_att_key text, p_att_name text, p_att_mime text, p_att_size integer) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE c chat.conversations := chat._require_member(p_conv); v documents.document_versions; v_body text := nullif(btrim(coalesce(p_body, '')), '');
  v_recent integer;
BEGIN
  IF v_body IS NULL AND p_markup_version IS NULL AND p_att_key IS NULL THEN
    RAISE EXCEPTION 'Správa je prázdna.' USING ERRCODE = 'P0422';
  END IF;
  IF length(v_body) > 4000 THEN
    RAISE EXCEPTION 'Správa môže mať najviac 4000 znakov.' USING ERRCODE = 'P0422';
  END IF;
  -- ochrana pred zahltením: najviac 30 správ za minútu od jedného používateľa
  SELECT count(*) INTO v_recent FROM chat.messages WHERE sender_id = auth.uid() AND created_at > now() - interval '1 minute';
  IF v_recent >= 30 THEN
    RAISE EXCEPTION 'Posielate príliš veľa správ. Počkajte chvíľu.' USING ERRCODE = 'P0429';
  END IF;
  IF p_markup_version IS NOT NULL THEN
    SELECT * INTO v FROM documents.document_versions WHERE id = p_markup_version;
    IF v.id IS NULL OR v.organization_id <> c.organization_id OR v.status <> 'ready'
       OR NOT core.has_project_permission(v.project_id, 'document.read') THEN
      RAISE EXCEPTION 'Výkres neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0422';
    END IF;
  END IF;
  IF p_att_key IS NOT NULL AND p_att_key NOT LIKE 'org/' || c.organization_id || '/chat/' || c.id || '/' || p_id || '/%' THEN
    RAISE EXCEPTION 'Neplatné umiestnenie prílohy.' USING ERRCODE = 'P0422';
  END IF;
  INSERT INTO chat.messages (id, conversation_id, organization_id, sender_id, body, markup_version_id, markup_page,
                             attachment_key, attachment_name, attachment_mime, attachment_size, attachment_status)
  VALUES (p_id, c.id, c.organization_id, auth.uid(), v_body, p_markup_version, CASE WHEN p_markup_version IS NOT NULL THEN p_markup_page END,
          p_att_key, CASE WHEN p_att_key IS NOT NULL THEN left(p_att_name, 200) END, CASE WHEN p_att_key IS NOT NULL THEN p_att_mime END,
          CASE WHEN p_att_key IS NOT NULL THEN p_att_size END, CASE WHEN p_att_key IS NOT NULL THEN 'pending' ELSE 'none' END);
  IF p_att_key IS NULL THEN
    PERFORM chat._after_send(p_id);
  END IF;
  RETURN p_id;
END $$;

-- Dokončenie prílohy: p_ok = súbor overený (veľkosť a obsah), inak sa rozpracovaná správa zahodí.
CREATE OR REPLACE FUNCTION chat.finish_attachment(p_msg uuid, p_ok boolean) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE m chat.messages;
BEGIN
  SELECT * INTO m FROM chat.messages WHERE id = p_msg;
  IF m.id IS NULL OR m.sender_id IS DISTINCT FROM auth.uid() OR NOT chat.is_member(m.conversation_id) THEN
    RAISE EXCEPTION 'Správa neexistuje.' USING ERRCODE = 'P0404';
  END IF;
  IF m.attachment_status <> 'pending' THEN
    RAISE EXCEPTION 'Príloha sa práve nenahráva.' USING ERRCODE = 'P0409';
  END IF;
  IF p_ok THEN
    -- správa sa zaradí podľa času zverejnenia, nie začiatku nahrávania
    UPDATE chat.messages SET attachment_status = 'ready', created_at = now() WHERE id = p_msg;
    PERFORM chat._after_send(p_msg);
  ELSE
    DELETE FROM chat.messages WHERE id = p_msg;
  END IF;
END $$;

-- Úprava a zmazanie vlastnej správy (zmazaná ostane ako „správa bola odstránená“).
CREATE OR REPLACE FUNCTION chat.edit_message(p_msg uuid, p_body text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE m chat.messages; v_body text := nullif(btrim(coalesce(p_body, '')), '');
BEGIN
  SELECT * INTO m FROM chat.messages WHERE id = p_msg;
  IF m.id IS NULL OR NOT chat.is_member(m.conversation_id) THEN
    RAISE EXCEPTION 'Správa neexistuje.' USING ERRCODE = 'P0404';
  END IF;
  IF m.sender_id IS DISTINCT FROM auth.uid() OR m.kind <> 'text' OR m.deleted_at IS NOT NULL THEN
    RAISE EXCEPTION 'Upraviť môžete iba vlastnú správu.' USING ERRCODE = 'P0403';
  END IF;
  IF m.created_at < now() - interval '24 hours' THEN
    RAISE EXCEPTION 'Správu možno upraviť iba do 24 hodín.' USING ERRCODE = 'P0409';
  END IF;
  IF (v_body IS NULL AND m.markup_version_id IS NULL AND m.attachment_key IS NULL) OR length(v_body) > 4000 THEN
    RAISE EXCEPTION 'Správa nemôže byť prázdna a môže mať najviac 4000 znakov.' USING ERRCODE = 'P0422';
  END IF;
  UPDATE chat.messages SET body = v_body, edited_at = now() WHERE id = p_msg;
END $$;

CREATE OR REPLACE FUNCTION chat.delete_message(p_msg uuid) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE m chat.messages;
BEGIN
  SELECT * INTO m FROM chat.messages WHERE id = p_msg;
  IF m.id IS NULL OR NOT chat.is_member(m.conversation_id) THEN
    RAISE EXCEPTION 'Správa neexistuje.' USING ERRCODE = 'P0404';
  END IF;
  IF m.sender_id IS DISTINCT FROM auth.uid() OR m.kind <> 'text' THEN
    RAISE EXCEPTION 'Zmazať môžete iba vlastnú správu.' USING ERRCODE = 'P0403';
  END IF;
  UPDATE chat.messages SET body = NULL, markup_version_id = NULL, markup_page = NULL, attachment_key = NULL, attachment_name = NULL,
         attachment_mime = NULL, attachment_size = NULL, attachment_status = 'none', deleted_at = coalesce(deleted_at, now())
   WHERE id = p_msg;
  RETURN m.attachment_key;     -- API zmaže súbor z úložiska
END $$;

-- Kolegovia, ktorým možno písať (iba meno; e-mail nie).
CREATE OR REPLACE FUNCTION chat.colleagues(p_org uuid) RETURNS TABLE (user_id uuid, full_name text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT DISTINCT u.id, coalesce(nullif(btrim(u.full_name), ''), 'Používateľ')
  FROM core.user_roles ur JOIN core.users u ON u.id = ur.user_id
  WHERE core.is_member(p_org) AND ur.organization_id = p_org AND ur.status = 'active' AND ur.record_status = 'active'
    AND ur.user_id <> auth.uid()
  ORDER BY 2
$$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA chat FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION chat.is_member(uuid), chat.start_direct(uuid, uuid), chat.create_group(uuid, text, uuid[], uuid),
  chat.add_members(uuid, uuid[]), chat.leave(uuid), chat.mark_read(uuid), chat.set_muted(uuid, boolean),
  chat.send_message(uuid, uuid, text, uuid, integer, text, text, text, integer), chat.finish_attachment(uuid, boolean),
  chat.edit_message(uuid, text), chat.delete_message(uuid), chat.colleagues(uuid) TO authenticated;
