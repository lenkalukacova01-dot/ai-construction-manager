-- Etapa 46: posielanie ďalších dokladov von.
-- Zmenový list (objednávateľ ho cez odkaz schváli podpisom), nedostatok subdodávateľovi (nahlási odstránenie alebo termín),
-- report stavby, mesačný výkaz hodín a oznámenie o preložení.

ALTER TABLE outbound.documents DROP CONSTRAINT documents_subject_type_check, DROP CONSTRAINT documents_response_check,
  ADD CONSTRAINT documents_subject_type_check CHECK (subject_type IN ('invoice', 'purchase_order', 'change_order', 'quality_issue', 'project_report', 'timesheet')),
  ADD CONSTRAINT documents_response_check CHECK (response IN ('confirmed', 'other_date', 'approved', 'rejected', 'done')),
  ADD COLUMN response_signature bytea CHECK (response_signature IS NULL OR octet_length(response_signature) <= 200000),
  ADD CONSTRAINT documents_change_signed CHECK (subject_type <> 'change_order' OR response IS DISTINCT FROM 'approved' OR response_signature IS NOT NULL);
ALTER TABLE outbound.send_log DROP CONSTRAINT send_log_subject_type_check,
  ADD CONSTRAINT send_log_subject_type_check CHECK (subject_type IN ('invoice', 'purchase_order', 'invitation', 'diary_share', 'change_order',
    'quality_issue', 'project_report', 'timesheet', 'transfer'));

CREATE OR REPLACE FUNCTION outbound.can_see(p_type text, p_org uuid, p_project uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT CASE p_type WHEN 'invoice' THEN core.has_project_permission(p_project, 'invoice.read')
                     WHEN 'purchase_order' THEN core.has_project_permission(p_project, 'purchase.read')
                     WHEN 'diary_share' THEN core.has_project_permission(p_project, 'diary.share')
                     WHEN 'change_order' THEN core.has_project_permission(p_project, 'change.read')
                     WHEN 'quality_issue' THEN core.has_project_permission(p_project, 'quality.read')
                     WHEN 'project_report' THEN core.has_project_permission(p_project, 'diary.share')
                     WHEN 'transfer' THEN core.has_project_permission(p_project, 'attendance.approve')
                     WHEN 'timesheet' THEN core.has_permission(p_org, 'attendance.read.all')
                     WHEN 'invitation' THEN core.has_permission(p_org, 'users.invite') ELSE false END
$$;

CREATE OR REPLACE FUNCTION outbound._target(p_type text, p_id uuid, OUT org uuid, OUT project uuid)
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
  ELSIF p_type = 'change_order' THEN
    SELECT c.organization_id, c.project_id, c.status::text INTO org, project, v_state FROM changes.change_orders c WHERE c.id = p_id;
    IF org IS NOT NULL AND core.has_project_permission(project, 'change.read') THEN
      -- Schválený list je uzamknutý, preto podpis objednávateľa vždy patrí presne k tomu, čo videl.
      IF v_state <> 'approved' THEN
        RAISE EXCEPTION 'Objednávateľovi možno poslať iba zmenový list, ktorý je schválený vo firme.' USING ERRCODE = 'P0409';
      END IF;
      v_ok := core.has_project_permission(project, 'change.write') OR core.has_project_permission(project, 'change.approve');
    ELSE org := NULL; END IF;
  ELSIF p_type = 'quality_issue' THEN
    SELECT q.organization_id, q.project_id, q.status::text INTO org, project, v_state FROM quality.issues q WHERE q.id = p_id;
    IF org IS NOT NULL AND core.has_project_permission(project, 'quality.read') THEN
      IF v_state <> 'open' THEN RAISE EXCEPTION 'Poslať možno iba otvorený nedostatok.' USING ERRCODE = 'P0409'; END IF;
      v_ok := core.has_project_permission(project, 'quality.write') OR core.has_project_permission(project, 'quality.verify');
    ELSE org := NULL; END IF;
  ELSIF p_type = 'project_report' THEN
    SELECT p.organization_id, p.id INTO org, project FROM projects.projects p WHERE p.id = p_id AND p.record_status = 'active';
    IF org IS NOT NULL AND core.has_project_permission(project, 'project.read') THEN
      v_ok := core.has_project_permission(project, 'diary.share');
    ELSE org := NULL; END IF;
  ELSIF p_type = 'timesheet' THEN
    SELECT e.organization_id INTO org FROM workforce.employees e WHERE e.id = p_id;
    v_ok := org IS NOT NULL AND core.has_permission(org, 'attendance.read.all');
    IF NOT v_ok THEN org := NULL; END IF;
  ELSIF p_type = 'transfer' THEN
    SELECT t.organization_id, t.to_project_id, t.status INTO org, project, v_state FROM attendance.transfer_requests t WHERE t.id = p_id;
    IF org IS NOT NULL AND core.has_project_permission(project, 'attendance.approve') THEN
      IF v_state <> 'approved' THEN RAISE EXCEPTION 'Oznámiť možno iba schválené preloženie.' USING ERRCODE = 'P0409'; END IF;
      v_ok := true;
    ELSE org := NULL; END IF;
  END IF;
  IF org IS NULL THEN RAISE EXCEPTION 'Záznam neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404'; END IF;
  IF NOT v_ok THEN RAISE EXCEPTION 'Tento záznam nemáte oprávnenie posielať.' USING ERRCODE = 'P0403'; END IF;
END $$;

CREATE OR REPLACE FUNCTION outbound.open_document(p_token text) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE d outbound.documents := outbound._by_token(p_token); v_state text; v_date date;
BEGIN
  IF d.subject_type = 'invoice' THEN
    SELECT i.status::text INTO v_state FROM finance.invoices i WHERE i.id = d.subject_id;
  ELSIF d.subject_type = 'change_order' THEN
    SELECT c.status::text INTO v_state FROM changes.change_orders c WHERE c.id = d.subject_id;
  ELSIF d.subject_type = 'quality_issue' THEN
    SELECT q.status::text, q.due_date INTO v_state, v_date FROM quality.issues q WHERE q.id = d.subject_id;
  ELSIF d.subject_type = 'purchase_order' THEN
    SELECT o.status::text, o.delivery_date INTO v_state, v_date FROM procurement.purchase_orders o WHERE o.id = d.subject_id;
  END IF;
  RETURN jsonb_build_object('type', d.subject_type, 'title', d.title, 'file_name', d.file_name, 'expires_at', d.expires_at,
    'organization', (SELECT o.name FROM core.organizations o WHERE o.id = d.organization_id), 'cancelled', coalesce(v_state = 'cancelled', false),
    'delivery_date', v_date, 'can_respond', d.responded_at IS NULL AND CASE d.subject_type
      WHEN 'purchase_order' THEN v_state IN ('approved', 'partially_received') WHEN 'change_order' THEN v_state = 'approved'
      WHEN 'quality_issue' THEN v_state = 'open' ELSE false END,
    'response', d.response, 'response_date', d.response_date, 'responded_at', d.responded_at, 'response_name', d.response_name);
END $$;

DROP FUNCTION outbound.history(text, uuid);
CREATE FUNCTION outbound.history(p_type text, p_id uuid)
RETURNS TABLE (id uuid, channel text, recipient text, recipient_name text, sent_by text, created_at timestamptz, email_status text,
               opened integer, response text, response_date date, response_name text, response_note text, responded_at timestamptz, signed boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT l.id, l.channel, l.recipient, l.recipient_name, core.colleague_name(l.organization_id, l.created_by), l.created_at, m.status,
         coalesce(d.access_count, 0), d.response, d.response_date, d.response_name, d.response_note, d.responded_at, d.response_signature IS NOT NULL
  FROM outbound.send_log l LEFT JOIN core.email_outbox m ON m.id = l.email_id LEFT JOIN outbound.documents d ON d.id = l.document_id
  WHERE l.subject_type = p_type AND l.subject_id = p_id AND outbound.can_see(l.subject_type, l.organization_id, l.project_id)
  ORDER BY l.created_at DESC LIMIT 50
$$;

-- Odpoveď na zmenový list (schválenie s podpisom alebo zamietnutie) a na nedostatok (odstránený alebo termín odstránenia).
-- Odpovedať sa dá raz. Stav záznamu v aplikácii mení iba firma.
CREATE FUNCTION outbound.answer(p_token text, p_response text, p_date date, p_name text, p_note text, p_signature bytea) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE d outbound.documents := outbound._by_token(p_token); u uuid; v_note text := nullif(left(btrim(coalesce(p_note, '')), 1000), '');
  v_name text := left(btrim(coalesce(p_name, '')), 120); v_title text; v_body text; v_link text; v_author uuid; v_ok boolean;
BEGIN
  PERFORM 1 FROM outbound.documents x WHERE x.id = d.id FOR UPDATE;
  IF EXISTS (SELECT 1 FROM outbound.documents x WHERE x.id = d.id AND x.responded_at IS NOT NULL) THEN
    RAISE EXCEPTION 'Na tento dokument ste už odpovedali. Zmenu dohodnite s odosielateľom.' USING ERRCODE = 'P0409';
  END IF;
  IF length(v_name) < 2 THEN RAISE EXCEPTION 'Napíšte svoje meno.' USING ERRCODE = 'P0422'; END IF;
  IF d.subject_type = 'change_order' THEN
    SELECT c.status = 'approved', 'ZL-' || lpad(c.number::text, 2, '0') || ' ' || c.title, '/projects/' || c.project_id || '/changes/' || c.id, c.created_by
      INTO v_ok, v_title, v_link, v_author FROM changes.change_orders c WHERE c.id = d.subject_id;
    IF p_response IS NULL OR p_response NOT IN ('approved', 'rejected') THEN RAISE EXCEPTION 'Vyberte, či zmenu schvaľujete.' USING ERRCODE = 'P0422'; END IF;
    IF p_response = 'approved' AND p_signature IS NULL THEN RAISE EXCEPTION 'Schválenie potvrďte podpisom.' USING ERRCODE = 'P0422'; END IF;
    IF p_response = 'rejected' AND v_note IS NULL THEN RAISE EXCEPTION 'Napíšte dôvod zamietnutia.' USING ERRCODE = 'P0422'; END IF;
    v_title := CASE p_response WHEN 'approved' THEN 'Objednávateľ schválil: ' ELSE 'Objednávateľ zamietol: ' END || v_title;
    v_body := v_name || CASE p_response WHEN 'approved' THEN ' zmenový list schválil(a) podpisom.' ELSE ' zmenový list zamietol(la).' END;
  ELSIF d.subject_type = 'quality_issue' THEN
    SELECT q.status = 'open', q.title, '/quality/issues/' || q.id, q.created_by INTO v_ok, v_title, v_link, v_author FROM quality.issues q WHERE q.id = d.subject_id;
    IF p_response IS NULL OR p_response NOT IN ('done', 'other_date') THEN RAISE EXCEPTION 'Vyberte, či je nedostatok odstránený.' USING ERRCODE = 'P0422'; END IF;
    IF p_response = 'other_date' AND (p_date IS NULL OR p_date < current_date OR p_date > current_date + 730) THEN
      RAISE EXCEPTION 'Zadajte termín odstránenia, ktorý je dnes alebo neskôr.' USING ERRCODE = 'P0422';
    END IF;
    v_title := CASE p_response WHEN 'done' THEN 'Subdodávateľ hlási odstránenie: ' ELSE 'Subdodávateľ navrhol termín: ' END || v_title;
    v_body := v_name || CASE p_response WHEN 'done' THEN ': nedostatok je odstránený, treba ho skontrolovať.' ELSE ': odstráni sa do ' || to_char(p_date, 'DD.MM.YYYY') || '.' END;
  END IF;
  IF NOT coalesce(v_ok, false) THEN RAISE EXCEPTION 'Na tento dokument sa už nedá odpovedať.' USING ERRCODE = 'P0409'; END IF;
  UPDATE outbound.documents SET response = p_response, response_date = CASE WHEN p_response = 'other_date' THEN p_date END, response_name = v_name,
    response_note = v_note, response_signature = CASE WHEN p_response = 'approved' THEN p_signature END, responded_at = now() WHERE id = d.id;
  FOR u IN SELECT DISTINCT x FROM unnest(ARRAY[d.created_by, v_author]) x WHERE x IS NOT NULL LOOP
    PERFORM core.enqueue_email(d.organization_id, u, CASE d.subject_type WHEN 'change_order' THEN 'change_response' ELSE 'quality_response' END,
      v_title, v_body || coalesce(E'\nPoznámka: ' || v_note, ''), v_link, 'answer:' || d.id || ':' || u);
  END LOOP;
  RETURN outbound.open_document(p_token);
END $$;

-- Podpísaný súhlas objednávateľa pre PDF zmenového listu.
CREATE FUNCTION outbound.change_consent(p_id uuid) RETURNS TABLE (response_name text, responded_at timestamptz, response_note text, signature bytea)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT d.response_name, d.responded_at, d.response_note, d.response_signature FROM outbound.documents d
  WHERE d.subject_type = 'change_order' AND d.subject_id = p_id AND d.response = 'approved' AND core.has_project_permission(d.project_id, 'change.read')
  ORDER BY d.responded_at DESC LIMIT 1
$$;

-- Kontakt pracovníka pre výkaz a preloženie. Telefón a e-mail z karty vidí iba ten, kto smie vidieť personálne karty.
CREATE FUNCTION outbound.employee_contact(p_type text, p_id uuid) RETURNS TABLE (employee_id uuid, name text, email text, phone text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE t record; v_emp uuid := p_id;
BEGIN
  IF p_type NOT IN ('timesheet', 'transfer') THEN RAISE EXCEPTION 'Neplatný druh záznamu.' USING ERRCODE = 'P0422'; END IF;
  SELECT * INTO t FROM outbound._target(p_type, p_id);
  IF p_type = 'transfer' THEN SELECT r.employee_id INTO v_emp FROM attendance.transfer_requests r WHERE r.id = p_id; END IF;
  RETURN QUERY SELECT e.id, e.first_name || ' ' || e.last_name, CASE WHEN h.ok THEN c.email::text END, CASE WHEN h.ok THEN c.phone::text END
    FROM workforce.employees e LEFT JOIN workforce.employee_cards c ON c.employee_id = e.id, (SELECT core.has_permission(t.org, 'hr.cards.read') AS ok) h WHERE e.id = v_emp;
END $$;

-- Podpísaný súhlas je doklad: po skončení odkazu sa zmaže iba obsah PDF, odpoveď s podpisom ostáva.
CREATE FUNCTION outbound.keep_signed() RETURNS trigger LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF OLD.response_signature IS NOT NULL AND EXISTS (SELECT 1 FROM core.organizations o WHERE o.id = OLD.organization_id) THEN RETURN NULL; END IF;
  RETURN OLD;
END $$;
CREATE TRIGGER keep_signed BEFORE DELETE ON outbound.documents FOR EACH ROW EXECUTE FUNCTION outbound.keep_signed();

REVOKE ALL ON FUNCTION outbound.history(text, uuid), outbound.answer(text, text, date, text, text, bytea), outbound.change_consent(uuid),
  outbound.employee_contact(text, uuid), outbound.keep_signed() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION outbound.history(text, uuid), outbound.change_consent(uuid), outbound.employee_contact(text, uuid) TO authenticated;
GRANT EXECUTE ON FUNCTION outbound.answer(text, text, date, text, text, bytea) TO anon;

INSERT INTO core.schema_version (version) VALUES ('20261219004500') ON CONFLICT DO NOTHING;
