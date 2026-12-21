-- =====================================================================
-- Skeny personálnych dokladov a e-mailové upozornenia
--  * súbory k dokladom (PDF/foto) v S3 cez podpísané URL, rovnaký prístup ako k dokladu
--  * fronta e-mailov (outbox) plnená triggrami v databáze; odosiela ju API úlohou (cron) cez SMTP
--  * príjemcovia sa určujú presne tými istými funkciami oprávnení ako v aplikácii
-- =====================================================================

-- ---------------------------------------------------------------------
-- Skeny dokladov
-- ---------------------------------------------------------------------
CREATE TABLE workforce.employee_document_files (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  document_id uuid NOT NULL REFERENCES workforce.employee_documents (id) ON DELETE RESTRICT,
  employee_id uuid NOT NULL,
  storage_key text NOT NULL UNIQUE CHECK (storage_key ~ '^org/[0-9a-f-]{36}/hr/[0-9a-f-]{36}/[0-9a-f-]{36}/[0-9a-f-]{36}$'),
  file_name text NOT NULL CHECK (length(file_name) BETWEEN 1 AND 255),
  mime_type text NOT NULL CHECK (mime_type IN ('application/pdf', 'image/jpeg', 'image/png', 'image/webp', 'image/heic')),
  size_bytes bigint NOT NULL CHECK (size_bytes > 0 AND size_bytes <= 26214400),
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'ready', 'failed')),
  record_status text NOT NULL DEFAULT 'active' CHECK (record_status IN ('active', 'archived')),
  uploaded_at timestamptz,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, employee_id) REFERENCES workforce.employees (organization_id, id) ON DELETE RESTRICT
);
CREATE INDEX employee_document_files_doc_idx ON workforce.employee_document_files (document_id);

CREATE TRIGGER stamp_creator BEFORE INSERT ON workforce.employee_document_files FOR EACH ROW EXECUTE FUNCTION core.stamp_creator();
CREATE TRIGGER touch_row BEFORE UPDATE ON workforce.employee_document_files FOR EACH ROW EXECUTE FUNCTION core.touch_row();
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON workforce.employee_document_files
  FOR EACH ROW EXECUTE FUNCTION core.audit_row();

-- Stav nahrávania mení iba dokončenie (finish_hr_upload); používateľ smie iba archivovať.
CREATE OR REPLACE FUNCTION workforce.guard_doc_file() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF coalesce(current_setting('app.hr_file_flow', true), '') <> 'on'
     AND (NEW.status, NEW.uploaded_at, NEW.storage_key, NEW.size_bytes, NEW.mime_type, NEW.document_id)
         IS DISTINCT FROM (OLD.status, OLD.uploaded_at, OLD.storage_key, OLD.size_bytes, OLD.mime_type, OLD.document_id) THEN
    RAISE EXCEPTION 'Súbor dokladu sa mení iba nahrávaním.' USING ERRCODE = 'P0403';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_doc_file BEFORE UPDATE ON workforce.employee_document_files FOR EACH ROW EXECUTE FUNCTION workforce.guard_doc_file();

CREATE OR REPLACE FUNCTION workforce.begin_hr_upload(p_document uuid, p_file_name text, p_mime text, p_size bigint)
RETURNS TABLE (file_id uuid, storage_key text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE d workforce.employee_documents; v_id uuid := extensions.gen_random_uuid(); v_key text;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  SELECT * INTO d FROM workforce.employee_documents WHERE id = p_document FOR UPDATE;
  IF d.id IS NULL OR NOT (core.has_permission(d.organization_id, 'hr.documents.read') OR workforce.is_own_employee(d.employee_id)) THEN
    RAISE EXCEPTION 'Doklad neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF NOT core.has_permission(d.organization_id, 'hr.documents.manage') THEN
    RAISE EXCEPTION 'Na nahrávanie skenov dokladov nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF d.record_status <> 'active' THEN
    RAISE EXCEPTION 'K archivovanému dokladu nemožno pridať sken.' USING ERRCODE = 'P0409';
  END IF;
  IF (SELECT count(*) FROM workforce.employee_document_files f WHERE f.document_id = d.id AND f.record_status = 'active') >= 20 THEN
    RAISE EXCEPTION 'Doklad môže mať najviac 20 súborov.' USING ERRCODE = 'P0422';
  END IF;
  v_key := format('org/%s/hr/%s/%s/%s', d.organization_id, d.employee_id, d.id, v_id);
  INSERT INTO workforce.employee_document_files (id, organization_id, document_id, employee_id, storage_key, file_name, mime_type, size_bytes)
  VALUES (v_id, d.organization_id, d.id, d.employee_id, v_key, btrim(p_file_name), lower(p_mime), p_size);
  RETURN QUERY SELECT v_id, v_key;
END $$;

CREATE OR REPLACE FUNCTION workforce.finish_hr_upload(p_file uuid, p_ok boolean) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE f workforce.employee_document_files;
BEGIN
  SELECT * INTO f FROM workforce.employee_document_files WHERE id = p_file FOR UPDATE;
  IF f.id IS NULL OR NOT core.has_permission(f.organization_id, 'hr.documents.manage') THEN
    RAISE EXCEPTION 'Súbor neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF f.created_by IS DISTINCT FROM auth.uid() THEN
    RAISE EXCEPTION 'Nahrávanie môže dokončiť iba ten, kto ho začal.' USING ERRCODE = 'P0403';
  END IF;
  IF f.status <> 'pending' THEN
    RAISE EXCEPTION 'Nahrávanie tohto súboru už bolo ukončené.' USING ERRCODE = 'P0409';
  END IF;
  PERFORM set_config('app.hr_file_flow', 'on', true);
  UPDATE workforce.employee_document_files
     SET status = CASE WHEN p_ok THEN 'ready' ELSE 'failed' END, uploaded_at = CASE WHEN p_ok THEN now() END
   WHERE id = f.id;
  PERFORM set_config('app.hr_file_flow', '', true);
END $$;

-- Každé zobrazenie skenu osobného dokladu sa zapíše do auditu (citlivé osobné údaje).
CREATE OR REPLACE FUNCTION workforce.log_hr_download(p_file uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE f workforce.employee_document_files;
BEGIN
  SELECT * INTO f FROM workforce.employee_document_files WHERE id = p_file;
  IF f.id IS NULL OR NOT (core.has_permission(f.organization_id, 'hr.documents.read') OR workforce.is_own_employee(f.employee_id)) THEN
    RAISE EXCEPTION 'Súbor neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  INSERT INTO core.audit_logs (organization_id, table_schema, table_name, record_id, action, new_values,
                               actor_user_id, request_id, client_ip, user_agent)
  VALUES (f.organization_id, 'workforce', 'employee_document_files', f.id::text, 'VIEW',
          jsonb_build_object('document_id', f.document_id, 'employee_id', f.employee_id, 'file_name', f.file_name),
          auth.uid(), nullif(current_setting('app.request_id', true), ''),
          nullif(current_setting('app.client_ip', true), ''), nullif(current_setting('app.user_agent', true), ''));
END $$;

ALTER TABLE workforce.employee_document_files ENABLE ROW LEVEL SECURITY;
CREATE POLICY doc_files_select ON workforce.employee_document_files FOR SELECT USING (
  core.has_permission(organization_id, 'hr.documents.read') OR workforce.is_own_employee(employee_id));
CREATE POLICY doc_files_update ON workforce.employee_document_files FOR UPDATE
  USING (core.has_permission(organization_id, 'hr.documents.manage'))
  WITH CHECK (core.has_permission(organization_id, 'hr.documents.manage'));
GRANT SELECT ON workforce.employee_document_files TO authenticated;
GRANT UPDATE (record_status) ON workforce.employee_document_files TO authenticated;
GRANT EXECUTE ON FUNCTION workforce.begin_hr_upload(uuid, text, text, bigint), workforce.finish_hr_upload(uuid, boolean),
  workforce.log_hr_download(uuid) TO authenticated;

-- ---------------------------------------------------------------------
-- Nastavenia upozornení (každý používateľ sám za seba)
-- ---------------------------------------------------------------------
CREATE TABLE core.notification_prefs (
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES core.users (id) ON DELETE CASCADE,
  email_leave boolean NOT NULL DEFAULT true,       -- žiadosti o neprítomnosť a rozhodnutia
  email_hr_expiry boolean NOT NULL DEFAULT true,   -- končiaca platnosť dokladov
  email_purchase boolean NOT NULL DEFAULT true,    -- objednávky na schválenie a rozhodnutia
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, user_id)
);
ALTER TABLE core.notification_prefs ENABLE ROW LEVEL SECURITY;
CREATE POLICY prefs_select ON core.notification_prefs FOR SELECT USING (user_id = auth.uid() AND core.is_member(organization_id));
CREATE POLICY prefs_insert ON core.notification_prefs FOR INSERT WITH CHECK (user_id = auth.uid() AND core.is_member(organization_id));
CREATE POLICY prefs_update ON core.notification_prefs FOR UPDATE
  USING (user_id = auth.uid()) WITH CHECK (user_id = auth.uid() AND core.is_member(organization_id));
GRANT SELECT, INSERT, UPDATE (email_leave, email_hr_expiry, email_purchase, updated_at) ON core.notification_prefs TO authenticated;

-- ---------------------------------------------------------------------
-- Fronta e-mailov (bežný používateľ k nej nemá prístup)
-- ---------------------------------------------------------------------
CREATE TABLE core.email_outbox (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES core.users (id) ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('leave_request', 'leave_decision', 'hr_expiry', 'purchase_request', 'purchase_decision')),
  subject text NOT NULL CHECK (length(subject) <= 200),
  body text NOT NULL CHECK (length(body) <= 20000),
  link_path text CHECK (link_path IS NULL OR link_path ~ '^/[A-Za-z0-9/_?=&.-]*$'),
  dedup_key text NOT NULL UNIQUE,
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'sending', 'sent', 'failed', 'skipped')),
  attempts integer NOT NULL DEFAULT 0,
  next_attempt_at timestamptz NOT NULL DEFAULT now(),
  last_error text,
  created_at timestamptz NOT NULL DEFAULT now(),
  sent_at timestamptz
);
CREATE INDEX email_outbox_pending_idx ON core.email_outbox (next_attempt_at) WHERE status IN ('pending', 'sending');
ALTER TABLE core.email_outbox ENABLE ROW LEVEL SECURITY;   -- žiadna politika = žiadny prístup pre authenticated/anon
REVOKE ALL ON core.email_outbox FROM anon, authenticated;

-- Vyhodnotenie oprávnení v mene iného používateľa (na určenie príjemcov).
-- Dočasne prepne nároky JWT v rámci transakcie a vráti pôvodné; volajú ho iba interné funkcie.
CREATE OR REPLACE FUNCTION core._act_as(p_user uuid) RETURNS text
LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE v_prev text := coalesce(current_setting('request.jwt.claims', true), '');
BEGIN
  PERFORM set_config('request.jwt.claims', jsonb_build_object('sub', p_user, 'role', 'authenticated')::text, true);
  PERFORM set_config('request.jwt.claim.sub', p_user::text, true);
  RETURN v_prev;
END $$;

CREATE OR REPLACE FUNCTION core._act_restore(p_prev text) RETURNS void
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  PERFORM set_config('request.jwt.claims', p_prev, true);
  PERFORM set_config('request.jwt.claim.sub', coalesce(nullif(p_prev, '')::jsonb ->> 'sub', ''), true);
END $$;

-- Zaradí e-mail, ak je príjemca aktívny člen firmy a upozornenie si nevypol. Opakovaný kľúč sa ignoruje.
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
               WHEN p_kind = 'hr_expiry' THEN pr.email_hr_expiry ELSE pr.email_purchase END;
  IF pr.user_id IS NOT NULL AND NOT v_on THEN
    RETURN;
  END IF;
  INSERT INTO core.email_outbox (organization_id, user_id, kind, subject, body, link_path, dedup_key)
  VALUES (p_org, p_user, p_kind, left(p_subject, 200), p_body, p_link, p_dedup)
  ON CONFLICT (dedup_key) DO NOTHING;
END $$;

-- Aktívni členovia firmy okrem p_except.
CREATE OR REPLACE FUNCTION core._members(p_org uuid, p_except uuid) RETURNS SETOF uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT DISTINCT ur.user_id FROM core.user_roles ur
  WHERE ur.organization_id = p_org AND ur.status = 'active' AND ur.record_status = 'active'
    AND ur.user_id IS DISTINCT FROM p_except
$$;

CREATE OR REPLACE FUNCTION workforce.leave_label(p workforce.leave_type) RETURNS text
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
  SELECT CASE p WHEN 'vacation' THEN 'Dovolenka' WHEN 'doctor' THEN 'Lekárske vyšetrenie' WHEN 'unpaid' THEN 'Neplatené voľno'
    WHEN 'paid_leave' THEN 'Platené voľno' WHEN 'sick' THEN 'PN' WHEN 'obstacle' THEN 'Prekážka v práci' ELSE 'Neprítomnosť' END
$$;

-- Žiadosť o neprítomnosť: schvaľovateľom nová žiadosť, žiadateľovi rozhodnutie. Dôvod (môže byť zdravotný) sa neposiela.
CREATE OR REPLACE FUNCTION workforce.notify_leave() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  e workforce.employees; v_prev text; v_user uuid; v_ok boolean; v_name text;
  v_when text := to_char(NEW.date_from, 'DD.MM.YYYY') || CASE WHEN NEW.date_to <> NEW.date_from THEN ' – ' || to_char(NEW.date_to, 'DD.MM.YYYY') ELSE '' END;
BEGIN
  SELECT * INTO e FROM workforce.employees WHERE id = NEW.employee_id;
  v_name := e.first_name || ' ' || e.last_name;
  IF TG_OP = 'INSERT' AND NEW.status = 'pending' THEN
    FOR v_user IN SELECT * FROM core._members(NEW.organization_id, e.user_id) LOOP
      v_prev := core._act_as(v_user);
      v_ok := workforce.can_approve_leave(NEW.employee_id);
      PERFORM core._act_restore(v_prev);
      IF v_ok THEN
        PERFORM core.enqueue_email(NEW.organization_id, v_user, 'leave_request',
          'Žiadosť na schválenie: ' || workforce.leave_label(NEW.leave_type) || ' – ' || v_name,
          v_name || ' žiada: ' || workforce.leave_label(NEW.leave_type) || ', ' || v_when || ' (' || replace(trim_scale(NEW.days)::text, '.', ',') || ' prac. dní).'
            || E'\nŽiadosť schválite alebo zamietnete v aplikácii.',
          '/leave', 'leave_request:' || NEW.id || ':' || v_user);
      END IF;
    END LOOP;
  ELSIF TG_OP = 'UPDATE' AND NEW.status IN ('approved', 'rejected') AND OLD.status = 'pending' THEN
    PERFORM core.enqueue_email(NEW.organization_id, e.user_id, 'leave_decision',
      CASE WHEN NEW.status = 'approved' THEN 'Schválené: ' ELSE 'Zamietnuté: ' END || workforce.leave_label(NEW.leave_type) || ' ' || v_when,
      'Vaša žiadosť (' || workforce.leave_label(NEW.leave_type) || ', ' || v_when || ') bola '
        || CASE WHEN NEW.status = 'approved' THEN 'schválená.' ELSE 'zamietnutá. Dôvod: ' || coalesce(NEW.rejection_reason, '') END,
      '/leave', 'leave_decision:' || NEW.id || ':' || NEW.status);
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER notify_leave AFTER INSERT OR UPDATE OF status ON workforce.leave_requests
  FOR EACH ROW EXECUTE FUNCTION workforce.notify_leave();

-- Objednávky: schvaľovateľom odoslaná objednávka, autorovi rozhodnutie.
CREATE OR REPLACE FUNCTION procurement.notify_order() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_prev text; v_user uuid; v_ok boolean; v_sup text; v_proj text;
BEGIN
  IF NEW.status IS NOT DISTINCT FROM OLD.status THEN
    RETURN NULL;
  END IF;
  SELECT name INTO v_sup FROM procurement.suppliers WHERE id = NEW.supplier_id;
  SELECT project_number INTO v_proj FROM projects.projects WHERE id = NEW.project_id;
  IF NEW.status = 'submitted' THEN
    FOR v_user IN SELECT * FROM core._members(NEW.organization_id, NEW.submitted_by) LOOP
      v_prev := core._act_as(v_user);
      v_ok := procurement.can_approve(NEW.id);
      PERFORM core._act_restore(v_prev);
      IF v_ok THEN
        PERFORM core.enqueue_email(NEW.organization_id, v_user, 'purchase_request',
          'Objednávka na schválenie: ' || NEW.title || ' (' || v_proj || ')',
          'Objednávka „' || NEW.title || '“ u dodávateľa ' || v_sup || ' na stavbu ' || v_proj || ' za '
            || translate(to_char(NEW.total_net, 'FM999,999,999,990.00'), ',.', ' ,') || ' ' || (SELECT currency FROM projects.projects WHERE id = NEW.project_id)
            || ' bez DPH čaká na vaše schválenie.',
          '/orders/' || NEW.id, 'purchase_request:' || NEW.id || ':' || NEW.version || ':' || v_user);
      END IF;
    END LOOP;
  ELSIF OLD.status = 'submitted' AND NEW.status IN ('approved', 'draft') THEN
    PERFORM core.enqueue_email(NEW.organization_id, OLD.submitted_by, 'purchase_decision',
      CASE WHEN NEW.status = 'approved' THEN 'Objednávka schválená: ' || NEW.number ELSE 'Objednávka vrátená: ' || NEW.title END,
      CASE WHEN NEW.status = 'approved'
        THEN 'Objednávka „' || NEW.title || '“ (' || v_sup || ') bola schválená pod číslom ' || NEW.number || '.'
        ELSE 'Objednávka „' || NEW.title || '“ (' || v_sup || ') bola vrátená na prepracovanie. Dôvod: ' || coalesce(NEW.rejection_reason, '') END,
      '/orders/' || NEW.id, 'purchase_decision:' || NEW.id || ':' || NEW.version);
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER notify_order AFTER UPDATE OF status ON procurement.purchase_orders
  FOR EACH ROW EXECUTE FUNCTION procurement.notify_order();

-- Ktoré pripomenutie (doklad × používateľ × hranica) už bolo zaradené.
CREATE TABLE workforce.expiry_notices (
  document_id uuid NOT NULL REFERENCES workforce.employee_documents (id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES core.users (id) ON DELETE CASCADE,
  threshold integer NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (document_id, user_id, threshold)
);
ALTER TABLE workforce.expiry_notices ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON workforce.expiry_notices FROM anon, authenticated;

-- Končiace doklady: jeden súhrnný e-mail na používateľa a beh. Každý doklad sa pripomenie pri prekročení
-- hranice (nastavená lehota, 7 dní, deň skončenia) iba raz. Dostanú ho správcovia dokladov a samotný zamestnanec.
CREATE OR REPLACE FUNCTION workforce.queue_expiry_emails(p_today date DEFAULT current_date) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  o record; v_user uuid; v_prev text; v_manage boolean; v_lines text; v_keys text[]; v_count integer := 0; d record;
BEGIN
  FOR o IN SELECT DISTINCT ed.organization_id AS id, coalesce(s.expiry_warning_days, 30) AS warn
           FROM workforce.employee_documents ed
           LEFT JOIN workforce.hr_settings s ON s.organization_id = ed.organization_id
           WHERE ed.record_status = 'active' AND ed.valid_until IS NOT NULL
             AND ed.valid_until <= p_today + coalesce(s.expiry_warning_days, 30) LOOP
    FOR v_user IN SELECT * FROM core._members(o.id, NULL) LOOP
      v_prev := core._act_as(v_user);
      v_manage := core.has_permission(o.id, 'hr.documents.manage');
      PERFORM core._act_restore(v_prev);
      v_lines := ''; v_keys := '{}';
      FOR d IN
        SELECT ed.id, ed.title, ed.valid_until, e.first_name || ' ' || e.last_name AS name, ed.valid_until - p_today AS left_days,
               CASE WHEN ed.valid_until <= p_today THEN 0 WHEN ed.valid_until <= p_today + 7 THEN 7 ELSE o.warn END AS threshold
        FROM workforce.employee_documents ed JOIN workforce.employees e ON e.id = ed.employee_id
        WHERE ed.organization_id = o.id AND ed.record_status = 'active' AND ed.valid_until IS NOT NULL
          AND ed.valid_until <= p_today + o.warn AND ed.valid_until >= p_today - 30
          AND (v_manage OR e.user_id = v_user)
        ORDER BY ed.valid_until
      LOOP
        INSERT INTO workforce.expiry_notices (document_id, user_id, threshold) VALUES (d.id, v_user, d.threshold)
        ON CONFLICT DO NOTHING;
        IF FOUND THEN
          v_lines := v_lines || '• ' || d.name || ' – ' || d.title || ': '
            || CASE WHEN d.left_days < 0 THEN 'neplatný od ' || to_char(d.valid_until + 1, 'DD.MM.YYYY')
                    WHEN d.left_days = 0 THEN 'platnosť končí dnes'
                    ELSE 'platí do ' || to_char(d.valid_until, 'DD.MM.YYYY') || ' (o ' || d.left_days || ' dní)' END || E'\n';
          v_keys := v_keys || d.id::text;
        END IF;
      END LOOP;
      IF v_lines <> '' THEN
        PERFORM core.enqueue_email(o.id, v_user, 'hr_expiry',
          'Končiaca platnosť dokladov (' || cardinality(v_keys) || ')',
          'Týmto dokladom končí alebo skončila platnosť:' || E'\n\n' || v_lines || E'\nZoznam nájdete v časti Zamestnanci.',
          '/employees', 'hr_expiry:' || v_user || ':' || o.id || ':' || p_today);
        v_count := v_count + 1;
      END IF;
    END LOOP;
  END LOOP;
  RETURN v_count;
END $$;

-- Odosielač si vyberie dávku (zamkne ju) a potom nahlási výsledok.
CREATE OR REPLACE FUNCTION core.claim_emails(p_limit integer DEFAULT 50)
RETURNS TABLE (id uuid, to_email text, to_name text, subject text, body text, link_path text, attempts integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  RETURN QUERY
  WITH picked AS (
    SELECT x.id FROM core.email_outbox x
    -- 'sending' po uplynutí lehoty = odosielač spadol uprostred dávky; e-mail sa skúsi znova.
    WHERE x.status IN ('pending', 'sending') AND x.next_attempt_at <= now()
    ORDER BY x.next_attempt_at LIMIT least(greatest(p_limit, 1), 200)
    FOR UPDATE SKIP LOCKED)
  UPDATE core.email_outbox x SET status = 'sending', attempts = x.attempts + 1, next_attempt_at = now() + interval '15 minutes'
  FROM picked, core.users u
  WHERE x.id = picked.id AND u.id = x.user_id
  RETURNING x.id, u.email::text, u.full_name, x.subject, x.body, x.link_path, x.attempts;
END $$;

CREATE OR REPLACE FUNCTION core.finish_email(p_id uuid, p_ok boolean, p_error text DEFAULT NULL) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  UPDATE core.email_outbox SET
    status = CASE WHEN p_ok THEN 'sent' WHEN attempts >= 5 THEN 'failed' ELSE 'pending' END,
    sent_at = CASE WHEN p_ok THEN now() END,
    last_error = CASE WHEN p_ok THEN NULL ELSE left(p_error, 500) END,
    next_attempt_at = now() + make_interval(mins => 5 * attempts * attempts)
  WHERE id = p_id AND status = 'sending';
END $$;

REVOKE ALL ON FUNCTION core._act_as(uuid), core._act_restore(text), core.enqueue_email(uuid, uuid, text, text, text, text, text),
  core._members(uuid, uuid), workforce.queue_expiry_emails(date), core.claim_emails(integer), core.finish_email(uuid, boolean, text)
  FROM PUBLIC, anon, authenticated;
GRANT USAGE ON SCHEMA core, workforce TO service_role;
GRANT EXECUTE ON FUNCTION workforce.queue_expiry_emails(date), core.claim_emails(integer), core.finish_email(uuid, boolean, text)
  TO service_role;
