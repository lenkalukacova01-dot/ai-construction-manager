-- =====================================================================
-- Etapa 43: spojenie aplikácie von
--  * adresár kontaktov stavby a firmy (investor, objednávateľ, dozor, účtovníčka …)
--  * zdieľané dokumenty: PDF uložené v okamihu odoslania, dostupné cez odkaz s obmedzenou platnosťou
--    (v databáze je iba odtlačok tokenu); dodávateľ môže cez odkaz potvrdiť termín objednávky
--  * záznam o odoslaní: kto, čo, komu, akým kanálom a kedy
--  * upozornenia k úlohám, faktúram, denníku a hodinám
-- =====================================================================
CREATE SCHEMA IF NOT EXISTS outbound;

-- ---------------------------------------------------------------------
-- Adresár kontaktov
-- ---------------------------------------------------------------------
CREATE TABLE outbound.contacts (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  project_id uuid,                       -- NULL = kontakt celej firmy (napr. účtovníčka)
  kind text NOT NULL CHECK (kind IN ('client', 'investor', 'supervisor', 'designer', 'safety', 'authority', 'accountant', 'other')),
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 200),
  company text CHECK (company IS NULL OR length(company) <= 200),
  email text CHECK (email IS NULL OR (length(email) <= 254 AND email ~ '^[^@[:space:]<>,;"]+@[^@[:space:]<>,;"]+\.[^@[:space:]<>,;"]+$')),
  phone text CHECK (phone IS NULL OR phone ~ '^[+0-9 ()/-]{5,30}$'),
  note text CHECK (note IS NULL OR length(note) <= 500),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  CHECK (email IS NOT NULL OR phone IS NOT NULL),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX contacts_project_idx ON outbound.contacts (organization_id, project_id);
CREATE TRIGGER stamp_creator BEFORE INSERT ON outbound.contacts FOR EACH ROW EXECUTE FUNCTION core.stamp_creator();
CREATE TRIGGER touch_row BEFORE UPDATE ON outbound.contacts FOR EACH ROW EXECUTE FUNCTION core.touch_row();
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON outbound.contacts FOR EACH ROW EXECUTE FUNCTION core.audit_row();
ALTER TABLE outbound.contacts ENABLE ROW LEVEL SECURITY;

CREATE FUNCTION outbound.can_manage_contacts(p_org uuid, p_project uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT CASE WHEN p_project IS NULL THEN core.has_permission(p_org, 'project.update.all') OR core.has_permission(p_org, 'invoice.write.all')
              ELSE core.has_project_permission(p_project, 'project.update') OR core.has_project_permission(p_project, 'invoice.write') END
$$;
CREATE FUNCTION outbound.can_see_contacts(p_org uuid, p_project uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT outbound.can_manage_contacts(p_org, p_project)
      OR (p_project IS NOT NULL AND core.has_project_permission(p_project, 'diary.share'))
$$;
CREATE POLICY contacts_select ON outbound.contacts FOR SELECT USING (outbound.can_see_contacts(organization_id, project_id));
CREATE POLICY contacts_insert ON outbound.contacts FOR INSERT WITH CHECK (outbound.can_manage_contacts(organization_id, project_id));
CREATE POLICY contacts_update ON outbound.contacts FOR UPDATE USING (outbound.can_manage_contacts(organization_id, project_id))
  WITH CHECK (outbound.can_manage_contacts(organization_id, project_id));
CREATE POLICY contacts_delete ON outbound.contacts FOR DELETE USING (outbound.can_manage_contacts(organization_id, project_id));

-- ---------------------------------------------------------------------
-- Zdieľané dokumenty (PDF v podobe, v akej odišlo) a záznam o odoslaní
-- ---------------------------------------------------------------------
CREATE TABLE outbound.documents (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  project_id uuid,
  subject_type text NOT NULL CHECK (subject_type IN ('invoice', 'purchase_order')),
  subject_id uuid NOT NULL,
  token_hash bytea NOT NULL UNIQUE,
  title text NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
  file_name text NOT NULL CHECK (file_name ~ '^[A-Za-z0-9._-]{1,120}$'),
  content bytea,                          -- po skončení platnosti sa vymaže
  expires_at timestamptz NOT NULL,
  revoked_at timestamptz,
  access_count integer NOT NULL DEFAULT 0,
  last_accessed_at timestamptz,
  response text CHECK (response IN ('confirmed', 'other_date')),
  response_date date,
  response_name text CHECK (response_name IS NULL OR length(response_name) <= 120),
  response_note text CHECK (response_note IS NULL OR length(response_note) <= 1000),
  responded_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL REFERENCES core.users (id),
  CHECK (content IS NULL OR octet_length(content) <= 10485760)
);
CREATE INDEX documents_subject_idx ON outbound.documents (subject_type, subject_id, created_at DESC);
ALTER TABLE outbound.documents ENABLE ROW LEVEL SECURITY;

CREATE TABLE outbound.send_log (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  project_id uuid,
  subject_type text NOT NULL CHECK (subject_type IN ('invoice', 'purchase_order', 'invitation', 'diary_share')),
  subject_id uuid NOT NULL,
  channel text NOT NULL CHECK (channel IN ('email', 'mailto', 'sms', 'whatsapp', 'link')),
  recipient text CHECK (recipient IS NULL OR length(recipient) <= 254),
  recipient_name text CHECK (recipient_name IS NULL OR length(recipient_name) <= 200),
  document_id uuid REFERENCES outbound.documents (id) ON DELETE SET NULL,
  email_id uuid REFERENCES core.email_outbox (id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL REFERENCES core.users (id)
);
CREATE INDEX send_log_subject_idx ON outbound.send_log (subject_type, subject_id, created_at DESC);
CREATE INDEX send_log_org_idx ON outbound.send_log (organization_id, created_at DESC);
ALTER TABLE outbound.send_log ENABLE ROW LEVEL SECURITY;

CREATE FUNCTION outbound.can_see(p_type text, p_org uuid, p_project uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT CASE p_type WHEN 'invoice' THEN core.has_project_permission(p_project, 'invoice.read')
                     WHEN 'purchase_order' THEN core.has_project_permission(p_project, 'purchase.read')
                     WHEN 'diary_share' THEN core.has_project_permission(p_project, 'diary.share')
                     WHEN 'invitation' THEN core.has_permission(p_org, 'users.invite') ELSE false END
$$;
CREATE POLICY documents_select ON outbound.documents FOR SELECT USING (outbound.can_see(subject_type, organization_id, project_id));
CREATE POLICY send_log_select ON outbound.send_log FOR SELECT USING (outbound.can_see(subject_type, organization_id, project_id));

-- Overí, že používateľ smie daný záznam poslať mimo firmy, a vráti jeho firmu a stavbu.
CREATE FUNCTION outbound._target(p_type text, p_id uuid, OUT org uuid, OUT project uuid)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_ok boolean := false; v_state text;
BEGIN
  IF auth.uid() IS NULL THEN RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401'; END IF;
  IF p_type = 'invoice' THEN
    SELECT i.organization_id, i.project_id, CASE WHEN i.direction = 'received' THEN 'received' ELSE i.status::text END INTO org, project, v_state
      FROM finance.invoices i WHERE i.id = p_id;
    IF org IS NOT NULL AND core.has_project_permission(project, 'invoice.read') THEN
      IF v_state <> 'approved' THEN
        RAISE EXCEPTION 'Poslať možno iba vystavenú faktúru.' USING ERRCODE = 'P0409';
      END IF;
      v_ok := core.has_project_permission(project, 'invoice.write') OR core.has_project_permission(project, 'invoice.approve');
    ELSE org := NULL; END IF;
  ELSIF p_type = 'purchase_order' THEN
    SELECT o.organization_id, o.project_id, o.status::text INTO org, project, v_state FROM procurement.purchase_orders o WHERE o.id = p_id;
    IF org IS NOT NULL AND core.has_project_permission(project, 'purchase.read') THEN
      IF v_state NOT IN ('approved', 'partially_received', 'received', 'closed') THEN
        RAISE EXCEPTION 'Poslať možno iba schválenú objednávku.' USING ERRCODE = 'P0409';
      END IF;
      v_ok := core.has_project_permission(project, 'purchase.write') OR core.has_project_permission(project, 'purchase.approve');
    ELSE org := NULL; END IF;
  ELSIF p_type = 'diary_share' THEN
    SELECT s.organization_id, s.project_id INTO org, project FROM diary.share_links s
     WHERE s.id = p_id AND s.revoked_at IS NULL AND s.expires_at > now();
    v_ok := org IS NOT NULL AND core.has_project_permission(project, 'diary.share');
    IF NOT v_ok THEN org := NULL; END IF;
  ELSIF p_type = 'invitation' THEN
    SELECT i.organization_id INTO org FROM core.invitations i WHERE i.id = p_id AND i.status = 'pending' AND i.expires_at > now();
    v_ok := org IS NOT NULL AND core.has_permission(org, 'users.invite');
    IF NOT v_ok THEN org := NULL; END IF;
  END IF;
  IF org IS NULL THEN RAISE EXCEPTION 'Záznam neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404'; END IF;
  IF NOT v_ok THEN RAISE EXCEPTION 'Tento záznam nemáte oprávnenie posielať.' USING ERRCODE = 'P0403'; END IF;
END $$;

CREATE FUNCTION outbound.check_target(p_type text, p_id uuid) RETURNS void
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN PERFORM outbound._target(p_type, p_id); END $$;

-- Token pozvánky a odkazu na denník databáza nepozná, iba ho porovná s uloženým odtlačkom.
CREATE FUNCTION outbound.token_ok(p_type text, p_id uuid, p_token text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT CASE p_type
    WHEN 'invitation' THEN EXISTS (SELECT 1 FROM core.invitations i WHERE i.id = p_id AND i.token_hash = encode(extensions.digest(p_token, 'sha256'), 'hex'))
    WHEN 'diary_share' THEN EXISTS (SELECT 1 FROM diary.share_links s WHERE s.id = p_id AND s.token_hash = extensions.digest(p_token, 'sha256'))
    ELSE false END
$$;

CREATE FUNCTION outbound.create_document(p_type text, p_id uuid, p_title text, p_file_name text, p_content bytea, p_days integer)
RETURNS TABLE (document_id uuid, token text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE t record; v_token text := encode(extensions.gen_random_bytes(32), 'hex'); v_id uuid := extensions.gen_random_uuid();
BEGIN
  SELECT * INTO t FROM outbound._target(p_type, p_id);
  IF p_days IS NULL OR p_days NOT BETWEEN 1 AND 90 THEN
    RAISE EXCEPTION 'Platnosť odkazu musí byť 1 až 90 dní.' USING ERRCODE = 'P0422';
  END IF;
  IF p_content IS NULL OR substring(p_content FROM 1 FOR 5) <> '%PDF-'::bytea THEN
    RAISE EXCEPTION 'Zdieľať možno iba PDF.' USING ERRCODE = 'P0422';
  END IF;
  INSERT INTO outbound.documents (id, organization_id, project_id, subject_type, subject_id, token_hash, title, file_name, content, expires_at, created_by)
  VALUES (v_id, t.org, t.project, p_type, p_id, extensions.digest(v_token, 'sha256'), left(p_title, 200), p_file_name, p_content,
          now() + make_interval(days => p_days), auth.uid());
  RETURN QUERY SELECT v_id, v_token;
END $$;

ALTER TABLE core.email_outbox DROP CONSTRAINT email_outbox_kind_check,
  ADD CONSTRAINT email_outbox_kind_check CHECK (kind ~ '^[a-z_]{2,40}$'),
  ADD COLUMN document_id uuid REFERENCES outbound.documents (id) ON DELETE SET NULL,
  ADD COLUMN reply_to text CHECK (reply_to IS NULL OR (length(reply_to) <= 254 AND reply_to ~ '^[^@[:space:]<>,;"]+@[^@[:space:]<>,;"]+\.[^@[:space:]<>,;"]+$'));

-- Zapíše odoslanie. Pri p_queue zaradí aj e-mail z firemnej schránky (s PDF v prílohe, ak je dokument).
CREATE FUNCTION outbound.record_send(p_type text, p_id uuid, p_channel text, p_to text, p_name text, p_document uuid,
                                     p_queue boolean, p_subject text, p_body text, p_link text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE t record; v_id uuid := extensions.gen_random_uuid(); v_mail uuid; v_today integer; v_reply text;
BEGIN
  SELECT * INTO t FROM outbound._target(p_type, p_id);
  IF p_document IS NOT NULL AND NOT EXISTS (SELECT 1 FROM outbound.documents d WHERE d.id = p_document AND d.subject_type = p_type
                                              AND d.subject_id = p_id AND d.created_by = auth.uid()) THEN
    RAISE EXCEPTION 'Dokument k tomuto záznamu nepatrí.' USING ERRCODE = 'P0422';
  END IF;
  IF p_queue THEN
    IF p_channel <> 'email' OR p_to IS NULL OR p_to !~ '^[^@[:space:]<>,;"]+@[^@[:space:]<>,;"]+\.[^@[:space:]<>,;"]+$' THEN
      RAISE EXCEPTION 'Neplatná e-mailová adresa.' USING ERRCODE = 'P0422';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('outbound:' || t.org, 0));
    SELECT count(*) INTO v_today FROM core.email_outbox
     WHERE organization_id = t.org AND to_email IS NOT NULL AND created_at > now() - interval '1 day';
    IF v_today >= 100 THEN
      RAISE EXCEPTION 'Denný limit e-mailov mimo aplikácie (100) je vyčerpaný. Skúste to zajtra.' USING ERRCODE = 'P0429';
    END IF;
    SELECT u.email::text INTO v_reply FROM core.users u WHERE u.id = auth.uid();
    v_mail := extensions.gen_random_uuid();
    INSERT INTO core.email_outbox (id, organization_id, to_email, kind, subject, body, link_path, dedup_key, document_id, reply_to)
    VALUES (v_mail, t.org, lower(btrim(p_to)), 'outbound_' || p_type, left(p_subject, 200), p_body, p_link, 'outbound:' || v_id, p_document,
            CASE WHEN v_reply ~ '^[^@[:space:]<>,;"]+@[^@[:space:]<>,;"]+\.[^@[:space:]<>,;"]+$' THEN v_reply END);
  END IF;
  INSERT INTO outbound.send_log (id, organization_id, project_id, subject_type, subject_id, channel, recipient, recipient_name, document_id, email_id, created_by)
  VALUES (v_id, t.org, t.project, p_type, p_id, p_channel, nullif(btrim(coalesce(p_to, '')), ''), nullif(btrim(coalesce(p_name, '')), ''),
          p_document, v_mail, auth.uid());
  RETURN v_id;
END $$;

-- Stav e-mailu pre záznam o odoslaní (fronta samotná ostáva používateľovi neprístupná).
CREATE FUNCTION outbound.history(p_type text, p_id uuid)
RETURNS TABLE (id uuid, channel text, recipient text, recipient_name text, sent_by text, created_at timestamptz, email_status text,
               opened integer, response text, response_date date, response_name text, response_note text, responded_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT l.id, l.channel, l.recipient, l.recipient_name, core.colleague_name(l.organization_id, l.created_by), l.created_at, m.status,
         coalesce(d.access_count, 0), d.response, d.response_date, d.response_name, d.response_note, d.responded_at
  FROM outbound.send_log l LEFT JOIN core.email_outbox m ON m.id = l.email_id LEFT JOIN outbound.documents d ON d.id = l.document_id
  WHERE l.subject_type = p_type AND l.subject_id = p_id AND outbound.can_see(l.subject_type, l.organization_id, l.project_id)
  ORDER BY l.created_at DESC LIMIT 50
$$;

-- Export údajov firmy sa zapíše do auditu (kto, čo a kedy stiahol).
CREATE FUNCTION outbound.log_export(p_org uuid, p_what text, p_details jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF auth.uid() IS NULL OR NOT core.is_member(p_org) THEN RAISE EXCEPTION 'Nie ste členom tejto firmy.' USING ERRCODE = 'P0403'; END IF;
  INSERT INTO core.audit_logs (organization_id, table_schema, table_name, record_id, action, new_values, actor_user_id, request_id, client_ip, user_agent)
  VALUES (p_org, 'outbound', 'export', left(p_what, 60), 'EXPORT', p_details, auth.uid(), nullif(current_setting('app.request_id', true), ''),
          nullif(current_setting('app.client_ip', true), ''), nullif(current_setting('app.user_agent', true), ''));
END $$;

-- Verejný prístup podľa tokenu.
CREATE FUNCTION outbound._by_token(p_token text) RETURNS outbound.documents
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE d outbound.documents;
BEGIN
  IF p_token ~ '^[0-9a-f]{64}$' THEN
    SELECT * INTO d FROM outbound.documents WHERE token_hash = extensions.digest(p_token, 'sha256');
  END IF;
  IF d.id IS NULL OR d.revoked_at IS NOT NULL OR d.expires_at < now() OR d.content IS NULL THEN
    RAISE EXCEPTION 'Odkaz je neplatný alebo jeho platnosť skončila.' USING ERRCODE = 'P0410';
  END IF;
  RETURN d;
END $$;

CREATE FUNCTION outbound.open_document(p_token text) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE d outbound.documents := outbound._by_token(p_token); v_state text; v_date date;
BEGIN
  IF d.subject_type = 'invoice' THEN
    SELECT i.status::text INTO v_state FROM finance.invoices i WHERE i.id = d.subject_id;
  ELSE
    SELECT o.status::text, o.delivery_date INTO v_state, v_date FROM procurement.purchase_orders o WHERE o.id = d.subject_id;
  END IF;
  RETURN jsonb_build_object('type', d.subject_type, 'title', d.title, 'file_name', d.file_name, 'expires_at', d.expires_at,
    'organization', (SELECT o.name FROM core.organizations o WHERE o.id = d.organization_id), 'cancelled', v_state = 'cancelled',
    'delivery_date', v_date, 'can_respond', d.subject_type = 'purchase_order' AND v_state IN ('approved', 'partially_received') AND d.responded_at IS NULL,
    'response', d.response, 'response_date', d.response_date, 'responded_at', d.responded_at);
END $$;

CREATE FUNCTION outbound.document_file(p_token text) RETURNS TABLE (file_name text, content bytea)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE d outbound.documents := outbound._by_token(p_token);
BEGIN
  UPDATE outbound.documents SET access_count = access_count + 1, last_accessed_at = now() WHERE id = d.id;
  RETURN QUERY SELECT d.file_name, d.content;
END $$;

-- Dodávateľ potvrdí termín alebo navrhne iný. Odpovedať sa dá raz; termín v objednávke mení iba firma.
CREATE FUNCTION outbound.respond(p_token text, p_date date, p_name text, p_note text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE d outbound.documents := outbound._by_token(p_token); o procurement.purchase_orders; u uuid; v_same boolean; v_sup text;
BEGIN
  PERFORM 1 FROM outbound.documents x WHERE x.id = d.id FOR UPDATE;
  IF EXISTS (SELECT 1 FROM outbound.documents x WHERE x.id = d.id AND x.responded_at IS NOT NULL) THEN
    RAISE EXCEPTION 'Na objednávku ste už odpovedali. Zmenu dohodnite s odosielateľom.' USING ERRCODE = 'P0409';
  END IF;
  IF d.subject_type = 'purchase_order' THEN
    SELECT * INTO o FROM procurement.purchase_orders WHERE id = d.subject_id;
  END IF;
  IF o.id IS NULL OR o.status NOT IN ('approved', 'partially_received') THEN
    RAISE EXCEPTION 'Na tento dokument sa už nedá odpovedať.' USING ERRCODE = 'P0409';
  END IF;
  IF length(btrim(coalesce(p_name, ''))) < 2 THEN RAISE EXCEPTION 'Napíšte svoje meno.' USING ERRCODE = 'P0422'; END IF;
  IF p_date IS NULL OR p_date < current_date OR p_date > current_date + 730 THEN
    RAISE EXCEPTION 'Zadajte termín dodania, ktorý je dnes alebo neskôr.' USING ERRCODE = 'P0422';
  END IF;
  v_same := p_date IS NOT DISTINCT FROM o.delivery_date;
  UPDATE outbound.documents SET response = CASE WHEN v_same THEN 'confirmed' ELSE 'other_date' END, response_date = p_date,
         response_name = left(btrim(p_name), 120), response_note = nullif(left(btrim(coalesce(p_note, '')), 1000), ''), responded_at = now() WHERE id = d.id;
  SELECT name INTO v_sup FROM procurement.suppliers WHERE id = o.supplier_id;
  FOR u IN SELECT DISTINCT x FROM unnest(ARRAY[d.created_by, o.created_by]) x WHERE x IS NOT NULL LOOP
    PERFORM core.enqueue_email(o.organization_id, u, 'order_response',
      CASE WHEN v_same THEN 'Termín potvrdený: ' ELSE 'Dodávateľ navrhuje iný termín: ' END || o.number,
      v_sup || ' (' || left(btrim(p_name), 120) || '): dodanie ' || to_char(p_date, 'DD.MM.YYYY') || '.'
        || CASE WHEN NOT v_same AND o.delivery_date IS NOT NULL THEN ' V objednávke je ' || to_char(o.delivery_date, 'DD.MM.YYYY') || '.' ELSE '' END
        || coalesce(E'\nPoznámka: ' || nullif(left(btrim(coalesce(p_note, '')), 1000), ''), ''),
      '/orders/' || o.id, 'order_response:' || d.id || ':' || u);
  END LOOP;
  RETURN outbound.open_document(p_token);
END $$;

-- ---------------------------------------------------------------------
-- Odosielač: príloha a adresa na odpoveď
-- ---------------------------------------------------------------------
DROP FUNCTION core.claim_emails(integer);
CREATE FUNCTION core.claim_emails(p_limit integer DEFAULT 50)
RETURNS TABLE (id uuid, to_email text, to_name text, subject text, body text, link_path text, attempts integer, external boolean,
               reply_to text, sender_name text, document_id uuid)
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
       LEFT JOIN core.organizations g ON g.id = o.organization_id
  WHERE x.id = picked.id
  RETURNING x.id, coalesce(u.email::text, x.to_email), u.full_name, x.subject, x.body, x.link_path, x.attempts, x.to_email IS NOT NULL,
            x.reply_to, CASE WHEN x.kind LIKE 'outbound\_%' THEN g.name END, x.document_id;
END $$;

CREATE FUNCTION outbound.email_file(p_document uuid) RETURNS TABLE (file_name text, content bytea)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT d.file_name, d.content FROM outbound.documents d WHERE d.id = p_document AND d.content IS NOT NULL AND d.revoked_at IS NULL
$$;

-- Po odoslaní sa z fronty zmaže odkaz s tokenom (pozvánka, denník, dokument).
CREATE OR REPLACE FUNCTION core.finish_email(p_id uuid, p_ok boolean, p_error text DEFAULT NULL) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  UPDATE core.email_outbox SET
    status = CASE WHEN p_ok THEN 'sent' WHEN attempts >= 5 THEN 'failed' ELSE 'pending' END,
    sent_at = CASE WHEN p_ok THEN now() END,
    last_error = CASE WHEN p_ok THEN NULL ELSE left(p_error, 500) END,
    link_path = CASE WHEN p_ok AND kind LIKE 'outbound\_%' THEN NULL ELSE link_path END,
    next_attempt_at = now() + make_interval(mins => 5 * attempts * attempts)
  WHERE id = p_id AND status = 'sending';
END $$;

-- ---------------------------------------------------------------------
-- Nastavenia e-mailov a nové druhy upozornení
-- ---------------------------------------------------------------------
ALTER TABLE core.notification_prefs
  ADD COLUMN email_tasks boolean NOT NULL DEFAULT true,
  ADD COLUMN email_finance boolean NOT NULL DEFAULT true,
  ADD COLUMN email_sites boolean NOT NULL DEFAULT true;
GRANT UPDATE (email_tasks, email_finance, email_sites) ON core.notification_prefs TO authenticated;

CREATE OR REPLACE FUNCTION core.enqueue_email(p_org uuid, p_user uuid, p_kind text, p_subject text, p_body text,
                                              p_link text, p_dedup text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE pr core.notification_prefs; v_on boolean;
BEGIN
  IF p_user IS NULL OR NOT EXISTS (SELECT 1 FROM core.user_roles ur WHERE ur.organization_id = p_org AND ur.user_id = p_user
                                     AND ur.status = 'active' AND ur.record_status = 'active') THEN
    RETURN;
  END IF;
  PERFORM core.inbox_add(p_org, p_user, p_kind, p_subject, p_body, p_link, p_dedup);
  SELECT * INTO pr FROM core.notification_prefs WHERE organization_id = p_org AND user_id = p_user;
  v_on := CASE WHEN p_kind IN ('leave_request', 'leave_decision') THEN pr.email_leave
               WHEN p_kind = 'hr_expiry' THEN pr.email_hr_expiry
               WHEN p_kind IN ('quality_issue', 'safety_report') THEN pr.email_quality
               WHEN p_kind = 'chat_message' THEN pr.email_chat
               WHEN p_kind LIKE 'task\_%' THEN pr.email_tasks
               WHEN p_kind LIKE 'invoice\_%' THEN pr.email_finance
               WHEN p_kind LIKE 'diary\_%' OR p_kind LIKE 'hours\_%' THEN pr.email_sites
               ELSE pr.email_purchase END;
  IF pr.user_id IS NOT NULL AND NOT v_on THEN
    RETURN;
  END IF;
  INSERT INTO core.email_outbox (organization_id, user_id, kind, subject, body, link_path, dedup_key)
  VALUES (p_org, p_user, p_kind, left(p_subject, 200), p_body, p_link, p_dedup)
  ON CONFLICT (dedup_key) DO NOTHING;
END $$;

-- Pošle upozornenie každému členovi, ktorý má na stavbe (alebo vo firme, ak p_project je NULL) dané oprávnenie.
CREATE FUNCTION outbound._notify(p_org uuid, p_project uuid, p_permission text, p_except uuid, p_kind text, p_title text, p_body text,
                                 p_link text, p_dedup text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE u uuid; v_prev text; v_ok boolean;
BEGIN
  FOR u IN SELECT * FROM core._members(p_org, p_except) LOOP
    v_prev := core._act_as(u);
    v_ok := CASE WHEN p_project IS NULL THEN core.has_permission(p_org, p_permission) ELSE core.has_project_permission(p_project, p_permission) END;
    PERFORM core._act_restore(v_prev);
    IF v_ok THEN PERFORM core.enqueue_email(p_org, u, p_kind, p_title, p_body, p_link, p_dedup || ':' || u); END IF;
  END LOOP;
END $$;

CREATE FUNCTION outbound._money(p numeric, p_currency text) RETURNS text
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
  SELECT translate(to_char(p, 'FM999,999,999,990.00'), ',.', ' ,') || ' ' || p_currency
$$;

-- Úlohy: pridelenie a zmena riešiteľovi, dokončenie zadávateľovi.
CREATE FUNCTION tasks.notify_task() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_proj text; v_me uuid := auth.uid(); v_link text := '/projects/' || NEW.project_id || '/tasks'; v_due text;
BEGIN
  SELECT project_number || ' ' || name INTO v_proj FROM projects.projects WHERE id = NEW.project_id;
  v_due := coalesce('Termín: ' || to_char(NEW.due_date, 'DD.MM.YYYY') || '.', 'Bez termínu.');
  IF NEW.assignee_id IS NOT NULL AND NEW.assignee_id IS DISTINCT FROM v_me AND NEW.status IN ('open', 'in_progress') THEN
    IF TG_OP = 'INSERT' OR NEW.assignee_id IS DISTINCT FROM OLD.assignee_id THEN
      PERFORM core.enqueue_email(NEW.organization_id, NEW.assignee_id, 'task_assigned', 'Nová úloha: ' || NEW.title,
        'Stavba ' || v_proj || '. ' || v_due || coalesce(E'\n' || left(NEW.description, 1000), ''), v_link,
        'task_assigned:' || NEW.id || ':' || NEW.version);
    ELSIF (NEW.title, NEW.due_date, NEW.priority, NEW.description) IS DISTINCT FROM (OLD.title, OLD.due_date, OLD.priority, OLD.description) THEN
      PERFORM core.enqueue_email(NEW.organization_id, NEW.assignee_id, 'task_changed', 'Zmena úlohy: ' || NEW.title,
        'Stavba ' || v_proj || '. ' || v_due
          || CASE WHEN NEW.due_date IS DISTINCT FROM OLD.due_date AND OLD.due_date IS NOT NULL THEN ' Predtým ' || to_char(OLD.due_date, 'DD.MM.YYYY') || '.' ELSE '' END,
        v_link, 'task_changed:' || NEW.id || ':' || NEW.version);
    END IF;
  END IF;
  IF TG_OP = 'UPDATE' AND NEW.status = 'done' AND OLD.status <> 'done' AND NEW.created_by IS DISTINCT FROM v_me THEN
    PERFORM core.enqueue_email(NEW.organization_id, NEW.created_by, 'task_done', 'Hotovo: ' || NEW.title,
      'Stavba ' || v_proj || '. Úlohu dokončil(a) ' || coalesce((SELECT full_name FROM core.users WHERE id = v_me), 'kolega') || '.', v_link,
      'task_done:' || NEW.id || ':' || NEW.version);
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER notify_task AFTER INSERT OR UPDATE ON tasks.tasks FOR EACH ROW EXECUTE FUNCTION tasks.notify_task();

-- Prijatá faktúra dostala prvú sumu: treba ju skontrolovať a schváliť.
CREATE FUNCTION finance.notify_invoice() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  PERFORM outbound._notify(NEW.organization_id, NEW.project_id, 'invoice.approve', auth.uid(), 'invoice_approval',
    'Faktúra na schválenie: ' || NEW.partner_name,
    'Prijatá faktúra ' || coalesce(NEW.number, '') || ' čaká na kontrolu a schválenie. Splatnosť ' || to_char(NEW.due_date, 'DD.MM.YYYY') || '.',
    '/invoices/' || NEW.id, 'invoice_approval:' || NEW.id);
  RETURN NULL;
END $$;
CREATE TRIGGER notify_invoice AFTER UPDATE ON finance.invoices FOR EACH ROW
  WHEN (NEW.direction = 'received' AND NEW.status = 'draft' AND OLD.total_gross = 0 AND NEW.total_gross > 0)
  EXECUTE FUNCTION finance.notify_invoice();

-- Vrátené hodiny: dozvie sa to zamestnanec, ktorého sa týkajú.
CREATE FUNCTION workforce.notify_rejected_hours() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_user uuid;
BEGIN
  SELECT user_id INTO v_user FROM workforce.employees WHERE id = NEW.employee_id;
  IF v_user IS DISTINCT FROM auth.uid() THEN
    PERFORM core.enqueue_email(NEW.organization_id, v_user, 'hours_rejected', 'Vrátené hodiny ' || to_char(NEW.work_date, 'DD.MM.YYYY'),
      replace(trim_scale(NEW.hours)::text, '.', ',') || ' h treba opraviť. Dôvod: ' || coalesce(NEW.rejection_reason, ''), '/attendance',
      'hours_rejected:' || NEW.id || ':' || NEW.version);
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER notify_rejected_hours AFTER UPDATE OF status ON workforce.time_entries FOR EACH ROW
  WHEN (NEW.status = 'rejected' AND OLD.status IS DISTINCT FROM NEW.status) EXECUTE FUNCTION workforce.notify_rejected_hours();

-- Denná kontrola termínov. Každé pripomenutie má kľúč, preto opakované spustenie nič neposiela dvakrát.
CREATE FUNCTION outbound.run_daily(p_today date DEFAULT (now() AT TIME ZONE 'Europe/Bratislava')::date) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE r record; u uuid; v_prev text; v_n integer; v_h numeric; v_last date := (date_trunc('month', p_today) - interval '1 month')::date;
BEGIN
  -- Úlohy: zajtra termín, po termíne (iba posledných 14 dní, aby prvé spustenie nezaplavilo ľudí starými úlohami).
  FOR r IN SELECT t.*, p.project_number || ' ' || p.name AS proj FROM tasks.tasks t JOIN projects.projects p ON p.id = t.project_id
           WHERE t.status IN ('open', 'in_progress') AND p.record_status = 'active' AND t.due_date BETWEEN p_today - 14 AND p_today + 1 AND t.due_date <> p_today LOOP
    IF r.due_date > p_today THEN
      PERFORM core.enqueue_email(r.organization_id, r.assignee_id, 'task_due', 'Zajtra je termín: ' || r.title, 'Stavba ' || r.proj || '.',
        '/projects/' || r.project_id || '/tasks', 'task_due:' || r.id || ':' || r.due_date);
    ELSE
      FOR u IN SELECT DISTINCT x FROM unnest(ARRAY[r.assignee_id, r.created_by]) x WHERE x IS NOT NULL LOOP
        PERFORM core.enqueue_email(r.organization_id, u, 'task_overdue', 'Po termíne: ' || r.title,
          'Stavba ' || r.proj || '. Termín bol ' || to_char(r.due_date, 'DD.MM.YYYY') || '.', '/projects/' || r.project_id || '/tasks',
          'task_overdue:' || r.id || ':' || r.due_date || ':' || u);
      END LOOP;
    END IF;
  END LOOP;

  -- Prijaté faktúry: splatnosť do 3 dní. Vydané: po splatnosti, potom každých 14 dní znova (najviac 90 dní).
  FOR r IN SELECT i.*, i.total_gross - i.paid_amount AS rem FROM finance.invoices i
           WHERE i.status = 'approved' AND i.paid_amount < i.total_gross
             AND ((i.direction = 'received' AND i.due_date BETWEEN p_today - 14 AND p_today + 3)
               OR (i.direction = 'issued' AND i.due_date BETWEEN p_today - 90 AND p_today - 1)) LOOP
    IF r.direction = 'received' THEN
      PERFORM outbound._notify(r.organization_id, NULL, 'invoice.pay', NULL, 'invoice_due',
        'Na úhradu: ' || r.partner_name || ', ' || outbound._money(r.rem, r.currency),
        'Faktúra ' || r.number || ', splatnosť ' || to_char(r.due_date, 'DD.MM.YYYY') || '.', '/invoices/' || r.id, 'invoice_due:' || r.id || ':' || r.due_date);
    ELSE
      PERFORM outbound._notify(r.organization_id, r.project_id, 'invoice.approve', NULL, 'invoice_overdue',
        'Neuhradená faktúra ' || r.number || ': ' || outbound._money(r.rem, r.currency),
        r.partner_name || ' mal(a) zaplatiť do ' || to_char(r.due_date, 'DD.MM.YYYY') || ' (' || (p_today - r.due_date)
          || ' dní po splatnosti). Pripomienku pošlete z detailu faktúry.', '/invoices/' || r.id,
        'invoice_overdue:' || r.id || ':' || (p_today - r.due_date) / 14);
    END IF;
  END LOOP;

  -- Denník za včera: chýba (hoci sa robilo alebo sa denník bežne vedie), alebo nie je podpísaný.
  FOR r IN SELECT p.id, p.organization_id, p.project_number || ' ' || p.name AS proj, coalesce(p.site_manager_id, p.project_manager_id, p.foreman_id) AS usr, e.status::text AS state
           FROM projects.projects p LEFT JOIN diary.entries e ON e.project_id = p.id AND e.entry_date = p_today - 1
           WHERE p.record_status = 'active' AND p.status = 'in_progress' AND e.status IS DISTINCT FROM 'signed'
             AND (e.id IS NOT NULL
               OR EXISTS (SELECT 1 FROM workforce.time_entries t WHERE t.project_id = p.id AND t.work_date = p_today - 1)
               OR (extract(isodow FROM p_today - 1) < 6
                   AND NOT EXISTS (SELECT 1 FROM workforce.holidays h WHERE h.organization_id = p.organization_id AND h.day = p_today - 1)
                   AND EXISTS (SELECT 1 FROM diary.entries d WHERE d.project_id = p.id AND d.entry_date BETWEEN p_today - 8 AND p_today - 2))) LOOP
    PERFORM core.enqueue_email(r.organization_id, r.usr, 'diary_missing',
      CASE WHEN r.state IS NULL THEN 'Chýba denník za ' ELSE 'Nepodpísaný denník za ' END || to_char(p_today - 1, 'DD.MM.YYYY'),
      'Stavba ' || r.proj || '.', '/projects/' || r.id || '/diary', 'diary_missing:' || r.id || ':' || (p_today - 1));
  END LOOP;

  -- Hodiny na schválenie: raz za týždeň jeden súhrn. Uzávierka: začiatkom mesiaca, ak minulý mesiac nie je uzavretý.
  FOR r IN SELECT DISTINCT t.organization_id AS org FROM workforce.time_entries t
           WHERE (t.status = 'submitted' AND t.work_date < p_today - 1) OR (t.work_date >= v_last AND t.work_date < date_trunc('month', p_today)::date) LOOP
    FOR u IN SELECT * FROM core._members(r.org, NULL) LOOP
      v_prev := core._act_as(u);
      SELECT count(*), coalesce(sum(s.hours), 0) INTO v_n, v_h FROM (
        SELECT t.project_id, t.hours FROM workforce.time_entries t WHERE t.organization_id = r.org AND t.status = 'submitted' AND t.work_date < p_today - 1) s
        WHERE s.project_id IN (SELECT p.id FROM projects.projects p WHERE p.organization_id = r.org AND core.has_project_permission(p.id, 'attendance.approve'));
      PERFORM core._act_restore(v_prev);
      IF v_n > 0 THEN
        PERFORM core.enqueue_email(r.org, u, 'hours_pending', 'Hodiny na schválenie: ' || replace(trim_scale(v_h)::text, '.', ',') || ' h',
          'Na vaše schválenie čaká ' || v_n || ' zápisov.', '/attendance', 'hours_pending:' || r.org || ':' || u || ':' || to_char(p_today, 'IYYY-IW'));
      END IF;
    END LOOP;
    IF extract(day FROM p_today) BETWEEN 2 AND 10
       AND EXISTS (SELECT 1 FROM workforce.time_entries t WHERE t.organization_id = r.org AND t.work_date >= v_last AND t.work_date < date_trunc('month', p_today)::date)
       AND NOT EXISTS (SELECT 1 FROM workforce.closed_periods c WHERE c.organization_id = r.org AND c.month = v_last) THEN
      PERFORM outbound._notify(r.org, NULL, 'attendance.close', NULL, 'hours_close', 'Uzavrite dochádzku za ' || to_char(v_last, 'MM/YYYY'),
        'Po schválení hodín uzavrite mesiac a stiahnite balík pre účtovníčku.', '/attendance', 'hours_close:' || r.org || ':' || v_last);
    END IF;
  END LOOP;

  -- Obsah zdieľaných PDF po skončení platnosti a staré záznamy o odoslaní.
  UPDATE outbound.documents SET content = NULL WHERE content IS NOT NULL AND coalesce(revoked_at, expires_at) < now();
  DELETE FROM outbound.documents WHERE coalesce(revoked_at, expires_at) < now() - interval '24 months';
  DELETE FROM outbound.send_log WHERE created_at < now() - interval '24 months';
END $$;

-- ---------------------------------------------------------------------
-- Práva
-- ---------------------------------------------------------------------
GRANT USAGE ON SCHEMA outbound TO authenticated, anon, service_role;
GRANT SELECT, INSERT (id, organization_id, project_id, kind, name, company, email, phone, note),
  UPDATE (kind, name, company, email, phone, note), DELETE ON outbound.contacts TO authenticated;
GRANT SELECT ON outbound.send_log TO authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA outbound FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION tasks.notify_task(), finance.notify_invoice(), workforce.notify_rejected_hours(), core.claim_emails(integer) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION outbound.can_manage_contacts(uuid, uuid), outbound.can_see_contacts(uuid, uuid), outbound.can_see(text, uuid, uuid),
  outbound.log_export(uuid, text, jsonb), outbound.check_target(text, uuid), outbound.token_ok(text, uuid, text), outbound.create_document(text, uuid, text, text, bytea, integer),
  outbound.record_send(text, uuid, text, text, text, uuid, boolean, text, text, text), outbound.history(text, uuid) TO authenticated;
GRANT EXECUTE ON FUNCTION outbound.open_document(text), outbound.document_file(text), outbound.respond(text, date, text, text) TO anon;
GRANT EXECUTE ON FUNCTION outbound.run_daily(date), outbound.email_file(uuid), core.claim_emails(integer) TO service_role;

INSERT INTO core.schema_version (version) VALUES ('20261219004300') ON CONFLICT DO NOTHING;
