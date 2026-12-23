-- =====================================================================
-- Etapa 50: portál subdodávateľa – jeden odkaz pre firmu na jednej stavbe, bez prihlásenia.
--
--  * vidí nedostatky, za ktoré zodpovedá, vybrané činnosti a výkresy a (ak to odkaz dovolí) svoje objednávky,
--  * nikdy nevidí iných dodávateľov, rozpočet, faktúry, mená pracovníkov ani údaje pre investora,
--  * na rozdiel od portálu investora je pri dokumente vždy platná verzia, aby sa nestavalo podľa starej,
--  * odpovede sa iba zaznamenajú a firma dostane upozornenie; stav nedostatku ani termín objednávky nemenia.
-- =====================================================================
ALTER TABLE portal.links
  ADD COLUMN supplier_id uuid REFERENCES procurement.suppliers (id) ON DELETE CASCADE,
  ADD COLUMN show_orders boolean NOT NULL DEFAULT false,
  ADD CONSTRAINT links_audience CHECK (CASE WHEN supplier_id IS NULL THEN NOT show_orders ELSE NOT can_sign END);
GRANT SELECT (supplier_id, show_orders) ON portal.links TO authenticated;

CREATE TABLE portal.supplier_items (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  supplier_id uuid NOT NULL REFERENCES procurement.suppliers (id) ON DELETE CASCADE,
  document_id uuid REFERENCES documents.documents (id) ON DELETE CASCADE,
  activity_id uuid REFERENCES schedule.activities (id) ON DELETE CASCADE,
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL DEFAULT auth.uid() REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE CASCADE,
  CHECK (num_nonnulls(document_id, activity_id) = 1),
  UNIQUE (project_id, supplier_id, document_id),
  UNIQUE (project_id, supplier_id, activity_id)
);

CREATE TABLE portal.supplier_answers (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  supplier_id uuid NOT NULL REFERENCES procurement.suppliers (id) ON DELETE CASCADE,
  link_id uuid NOT NULL REFERENCES portal.links (id) ON DELETE CASCADE,
  subject_type text NOT NULL CHECK (subject_type IN ('purchase_order', 'quality_issue')),
  subject_id uuid NOT NULL,
  response text NOT NULL CHECK (response IN ('confirmed', 'other_date', 'done')),
  response_date date,
  name text NOT NULL CHECK (length(name) BETWEEN 2 AND 120),
  note text CHECK (note IS NULL OR length(note) <= 1000),
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX supplier_answers_subject_idx ON portal.supplier_answers (subject_type, subject_id, created_at DESC);
CREATE INDEX supplier_answers_link_idx ON portal.supplier_answers (link_id, created_at);
CREATE TRIGGER audit_row AFTER INSERT OR DELETE ON portal.supplier_items FOR EACH ROW EXECUTE FUNCTION core.audit_row();

-- ---------------------------------------------------------------------
-- Správa v aplikácii
-- ---------------------------------------------------------------------
CREATE FUNCTION portal._supplier(p_org uuid, p_supplier uuid) RETURNS void
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NOT core.has_permission(p_org, 'supplier.read')
     OR NOT EXISTS (SELECT 1 FROM procurement.suppliers s WHERE s.id = p_supplier AND s.organization_id = p_org) THEN
    RAISE EXCEPTION 'Dodávateľ neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
END $$;

CREATE FUNCTION portal.add_supplier_item(p_project uuid, p_supplier uuid, p_document uuid, p_activity uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_org uuid := portal._manage(p_project); v_category text;
BEGIN
  PERFORM portal._supplier(v_org, p_supplier);
  IF num_nonnulls(p_document, p_activity) <> 1 THEN RAISE EXCEPTION 'Vyberte dokument alebo činnosť.' USING ERRCODE = 'P0422'; END IF;
  IF p_document IS NOT NULL THEN
    SELECT d.category::text INTO v_category FROM documents.documents d
     WHERE d.id = p_document AND d.project_id = p_project AND d.record_status = 'active' AND d.current_version_no IS NOT NULL;
    IF v_category IS NULL OR NOT core.has_project_permission(p_project, 'document.read') THEN
      RAISE EXCEPTION 'Dokument neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
    END IF;
    IF v_category IN ('invoice', 'correspondence', 'contract') THEN
      RAISE EXCEPTION 'Faktúry, zmluvy a korešpondencia sa subdodávateľovi nezobrazujú.' USING ERRCODE = 'P0422';
    END IF;
  ELSIF NOT core.has_project_permission(p_project, 'schedule.read')
     OR NOT EXISTS (SELECT 1 FROM schedule.activities a WHERE a.id = p_activity AND a.project_id = p_project) THEN
    RAISE EXCEPTION 'Činnosť neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  INSERT INTO portal.supplier_items (organization_id, project_id, supplier_id, document_id, activity_id)
  VALUES (v_org, p_project, p_supplier, p_document, p_activity) ON CONFLICT DO NOTHING;
END $$;

CREATE FUNCTION portal.remove_supplier_item(p_id uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_project uuid;
BEGIN
  SELECT project_id INTO v_project FROM portal.supplier_items WHERE id = p_id;
  IF v_project IS NULL THEN RAISE EXCEPTION 'Položka v portáli už nie je.' USING ERRCODE = 'P0404'; END IF;
  PERFORM portal._manage(v_project);
  DELETE FROM portal.supplier_items WHERE id = p_id;
END $$;

CREATE FUNCTION portal.create_supplier_link(p_project uuid, p_supplier uuid, p_label text, p_orders boolean, p_days integer)
RETURNS TABLE (link_id uuid, token text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_org uuid := portal._manage(p_project); v_id uuid := extensions.gen_random_uuid(); v_token text := encode(extensions.gen_random_bytes(32), 'hex');
BEGIN
  PERFORM portal._supplier(v_org, p_supplier);
  IF p_days IS NULL OR p_days NOT BETWEEN 1 AND 730 THEN RAISE EXCEPTION 'Platnosť odkazu môže byť najviac 2 roky.' USING ERRCODE = 'P0422'; END IF;
  -- Odkaz neukáže viac, než smie vidieť ten, kto ho vytvoril.
  IF NOT core.has_project_permission(p_project, 'quality.read') OR (p_orders AND NOT core.has_project_permission(p_project, 'purchase.read')) THEN
    RAISE EXCEPTION 'Na tento obsah portálu nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  INSERT INTO portal.links (id, organization_id, project_id, supplier_id, label, show_orders, token_hash, expires_at)
  VALUES (v_id, v_org, p_project, p_supplier, btrim(p_label), p_orders, extensions.digest(v_token, 'sha256'), now() + make_interval(days => p_days));
  RETURN QUERY SELECT v_id, v_token;
END $$;

-- ---------------------------------------------------------------------
-- Verejný pohľad. Odkaz subdodávateľa neotvorí portál investora a naopak.
-- ---------------------------------------------------------------------
CREATE FUNCTION portal._any_by_token(p_token text, p_supplier boolean) RETURNS portal.links
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE l portal.links;
BEGIN
  IF p_token ~ '^[0-9a-f]{64}$' THEN
    SELECT x.* INTO l FROM portal.links x JOIN projects.projects p ON p.id = x.project_id AND p.record_status = 'active'
     WHERE x.token_hash = extensions.digest(p_token, 'sha256') AND x.revoked_at IS NULL AND x.expires_at > now()
       AND (x.supplier_id IS NOT NULL) = p_supplier;
  END IF;
  IF l.id IS NULL THEN RAISE EXCEPTION 'Odkaz je neplatný alebo jeho platnosť skončila.' USING ERRCODE = 'P0410'; END IF;
  RETURN l;
END $$;

CREATE OR REPLACE FUNCTION portal._by_token(p_token text) RETURNS portal.links
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$ SELECT portal._any_by_token(p_token, false) $$;

CREATE FUNCTION portal._last_answer(p_type text, p_id uuid, p_supplier uuid) RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT jsonb_build_object('response', a.response, 'response_date', a.response_date, 'name', a.name, 'note', a.note, 'created_at', a.created_at)
  FROM portal.supplier_answers a WHERE a.subject_type = p_type AND a.subject_id = p_id AND a.supplier_id = p_supplier ORDER BY a.created_at DESC LIMIT 1
$$;

CREATE FUNCTION portal.supplier_view(p_token text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE l portal.links := portal._any_by_token(p_token, true);
BEGIN
  UPDATE portal.links SET access_count = access_count + 1, last_accessed_at = now() WHERE id = l.id;
  RETURN (SELECT jsonb_build_object('organization', o.name, 'name', p.name, 'address', p.site_address, 'supplier', s.name, 'contact_name', c.contact_name,
      'contact_phone', c.contact_phone, 'contact_email', c.contact_email, 'show_orders', l.show_orders, 'expires_at', l.expires_at)
    FROM projects.projects p JOIN core.organizations o ON o.id = p.organization_id JOIN procurement.suppliers s ON s.id = l.supplier_id
    LEFT JOIN portal.settings c ON c.project_id = p.id WHERE p.id = l.project_id)
  || jsonb_build_object(
    'issues', coalesce((SELECT jsonb_agg(jsonb_build_object('id', i.id, 'title', i.title, 'description', i.description, 'location', i.location,
          'severity', i.severity, 'corrective_action', i.corrective_action, 'due_date', i.due_date, 'status', i.status, 'reopen_reason', i.reopen_reason,
          'answer', portal._last_answer('quality_issue', i.id, l.supplier_id),
          'photos', coalesce((SELECT jsonb_agg(a.id ORDER BY a.created_at) FROM quality.attachments a WHERE a.issue_id = i.id AND a.status = 'ready'
                                AND a.mime_type IN ('image/jpeg', 'image/png', 'image/webp')), '[]'::jsonb))
          ORDER BY i.status, i.due_date NULLS LAST, i.created_at)
        FROM quality.issues i WHERE i.project_id = l.project_id AND i.responsible_supplier_id = l.supplier_id AND i.status IN ('open', 'resolved')), '[]'::jsonb),
    'activities', coalesce((SELECT jsonb_agg(jsonb_build_object('id', a.id, 'name', a.name, 'start_date', a.start_date, 'end_date', a.end_date,
          'progress_pct', round(a.progress_pct), 'is_milestone', a.is_milestone, 'done', a.status IN ('done', 'approved')) ORDER BY a.start_date, a.end_date, a.name)
        FROM portal.supplier_items x JOIN schedule.activities a ON a.id = x.activity_id
        WHERE x.project_id = l.project_id AND x.supplier_id = l.supplier_id), '[]'::jsonb),
    'documents', coalesce((SELECT jsonb_agg(jsonb_build_object('id', x.id, 'title', d.title, 'category', d.category, 'version_no', v.version_no,
          'uploaded_at', v.uploaded_at, 'size_bytes', v.size_bytes) ORDER BY d.category, d.title)
        FROM portal.supplier_items x JOIN documents.documents d ON d.id = x.document_id AND d.record_status = 'active'
        JOIN documents.document_versions v ON v.document_id = d.id AND v.version_no = d.current_version_no AND v.status = 'ready'
        WHERE x.project_id = l.project_id AND x.supplier_id = l.supplier_id AND d.category NOT IN ('invoice', 'correspondence', 'contract')), '[]'::jsonb),
    'orders', CASE WHEN l.show_orders THEN coalesce((SELECT jsonb_agg(jsonb_build_object('id', o.id, 'number', o.number, 'title', o.title, 'status', o.status,
          'delivery_date', o.delivery_date, 'delivery_address', o.delivery_address, 'total_net', o.total_net::text, 'currency', o.currency,
          'can_respond', o.status IN ('approved', 'partially_received'), 'answer', portal._last_answer('purchase_order', o.id, l.supplier_id),
          'lines', (SELECT coalesce(jsonb_agg(jsonb_build_object('description', n.description, 'unit', n.unit, 'quantity', n.quantity::text,
              'net_amount', n.net_amount::text) ORDER BY n.position, n.created_at), '[]'::jsonb) FROM procurement.purchase_order_lines n WHERE n.order_id = o.id))
          ORDER BY o.status, o.delivery_date NULLS LAST, o.number)
        FROM procurement.purchase_orders o WHERE o.project_id = l.project_id AND o.supplier_id = l.supplier_id
          AND o.status IN ('approved', 'partially_received', 'received')), '[]'::jsonb) ELSE '[]'::jsonb END);
END $$;

-- Dokument (platná verzia) alebo fotka nedostatku.
CREATE FUNCTION portal.supplier_file(p_token text, p_item uuid) RETURNS TABLE (kind text, storage_key text, mime_type text, file_name text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE l portal.links := portal._any_by_token(p_token, true);
BEGIN
  RETURN QUERY SELECT 'document', v.storage_key, v.mime_type, v.file_name
    FROM portal.supplier_items x JOIN documents.documents d ON d.id = x.document_id AND d.record_status = 'active'
    JOIN documents.document_versions v ON v.document_id = d.id AND v.version_no = d.current_version_no AND v.status = 'ready'
    WHERE x.id = p_item AND x.project_id = l.project_id AND x.supplier_id = l.supplier_id AND d.category NOT IN ('invoice', 'correspondence', 'contract')
  UNION ALL SELECT 'photo', a.storage_key, a.mime_type, a.file_name
    FROM quality.attachments a JOIN quality.issues i ON i.id = a.issue_id
    WHERE a.id = p_item AND a.status = 'ready' AND a.mime_type IN ('image/jpeg', 'image/png', 'image/webp')
      AND i.project_id = l.project_id AND i.responsible_supplier_id = l.supplier_id AND i.status IN ('open', 'resolved');
END $$;

CREATE FUNCTION portal.supplier_answer(p_token text, p_type text, p_id uuid, p_response text, p_date date, p_name text, p_note text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE l portal.links := portal._any_by_token(p_token, true); v_name text := left(btrim(coalesce(p_name, '')), 120);
  v_note text := nullif(left(btrim(coalesce(p_note, '')), 1000), ''); o procurement.purchase_orders; q quality.issues; v_sup text; v_id uuid;
  v_response text := p_response; v_title text; v_body text; v_link text; v_people uuid[]; u uuid;
BEGIN
  -- Zámok odkazu: denný limit platí aj pri súbežných požiadavkách.
  PERFORM 1 FROM portal.links x WHERE x.id = l.id FOR UPDATE;
  IF (SELECT count(*) FROM portal.supplier_answers a WHERE a.link_id = l.id AND a.created_at > now() - interval '1 day') >= 30 THEN
    RAISE EXCEPTION 'Dnes ste už odoslali veľa odpovedí. Ozvite sa stavebnej firme priamo.' USING ERRCODE = 'P0429';
  END IF;
  IF length(v_name) < 2 THEN RAISE EXCEPTION 'Napíšte svoje meno.' USING ERRCODE = 'P0422'; END IF;
  IF p_response IS DISTINCT FROM 'done' AND (p_date IS NULL OR p_date < current_date OR p_date > current_date + 730) THEN
    RAISE EXCEPTION 'Zadajte termín, ktorý je dnes alebo neskôr.' USING ERRCODE = 'P0422';
  END IF;
  SELECT name INTO v_sup FROM procurement.suppliers WHERE id = l.supplier_id;
  IF p_type = 'purchase_order' AND l.show_orders THEN
    SELECT * INTO o FROM procurement.purchase_orders x WHERE x.id = p_id AND x.project_id = l.project_id AND x.supplier_id = l.supplier_id;
    IF o.id IS NULL OR o.status IN ('draft', 'submitted') THEN RAISE EXCEPTION 'Objednávka v portáli nie je.' USING ERRCODE = 'P0404'; END IF;
    IF o.status NOT IN ('approved', 'partially_received') THEN RAISE EXCEPTION 'Na túto objednávku sa už nedá odpovedať.' USING ERRCODE = 'P0409'; END IF;
    IF p_response IS DISTINCT FROM 'other_date' THEN RAISE EXCEPTION 'Zadajte termín dodania.' USING ERRCODE = 'P0422'; END IF;
    IF p_date IS NOT DISTINCT FROM o.delivery_date THEN v_response := 'confirmed'; END IF;
    v_title := CASE v_response WHEN 'confirmed' THEN 'Termín potvrdený: ' ELSE 'Dodávateľ navrhuje iný termín: ' END || o.number;
    v_body := v_sup || ' (' || v_name || '): dodanie ' || to_char(p_date, 'DD.MM.YYYY') || '.'
      || CASE WHEN v_response = 'other_date' AND o.delivery_date IS NOT NULL THEN ' V objednávke je ' || to_char(o.delivery_date, 'DD.MM.YYYY') || '.' ELSE '' END;
    v_link := '/orders/' || o.id; v_people := ARRAY[o.created_by, l.created_by];
  ELSIF p_type = 'quality_issue' THEN
    SELECT * INTO q FROM quality.issues x WHERE x.id = p_id AND x.project_id = l.project_id AND x.responsible_supplier_id = l.supplier_id;
    IF q.id IS NULL THEN RAISE EXCEPTION 'Nedostatok v portáli nie je.' USING ERRCODE = 'P0404'; END IF;
    IF q.status <> 'open' THEN RAISE EXCEPTION 'Na tento nedostatok sa už nedá odpovedať.' USING ERRCODE = 'P0409'; END IF;
    IF p_response IS NULL OR p_response NOT IN ('done', 'other_date') THEN RAISE EXCEPTION 'Vyberte, či je nedostatok odstránený.' USING ERRCODE = 'P0422'; END IF;
    v_title := CASE p_response WHEN 'done' THEN 'Subdodávateľ hlási odstránenie: ' ELSE 'Subdodávateľ navrhol termín: ' END || q.title;
    v_body := v_sup || ' (' || v_name || ')' || CASE p_response WHEN 'done' THEN ': nedostatok je odstránený, treba ho skontrolovať.'
      ELSE ': odstráni sa do ' || to_char(p_date, 'DD.MM.YYYY') || '.' END;
    v_link := '/quality/issues/' || q.id; v_people := ARRAY[q.created_by, q.responsible_user_id, l.created_by];
  ELSE
    RAISE EXCEPTION 'Položka v portáli nie je.' USING ERRCODE = 'P0404';
  END IF;
  INSERT INTO portal.supplier_answers (organization_id, project_id, supplier_id, link_id, subject_type, subject_id, response, response_date, name, note)
  VALUES (l.organization_id, l.project_id, l.supplier_id, l.id, p_type, p_id, v_response, CASE WHEN v_response <> 'done' THEN p_date END, v_name, v_note)
  RETURNING id INTO v_id;
  FOR u IN SELECT DISTINCT x FROM unnest(v_people) x WHERE x IS NOT NULL LOOP
    PERFORM core.enqueue_email(l.organization_id, u, CASE p_type WHEN 'purchase_order' THEN 'order_response' ELSE 'quality_response' END,
      v_title, v_body || coalesce(E'\nPoznámka: ' || v_note, ''), v_link, 'supplier_answer:' || v_id || ':' || u);
  END LOOP;
END $$;

-- Odpovede z portálu patria do tej istej histórie ako odpovede cez jednotlivé odkazy.
CREATE OR REPLACE FUNCTION outbound.history(p_type text, p_id uuid)
RETURNS TABLE (id uuid, channel text, recipient text, recipient_name text, sent_by text, created_at timestamptz, email_status text,
               opened integer, response text, response_date date, response_name text, response_note text, responded_at timestamptz, signed boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT * FROM (
    SELECT l.id, l.channel, l.recipient, l.recipient_name, core.colleague_name(l.organization_id, l.created_by), l.created_at, m.status,
           coalesce(d.access_count, 0), d.response, d.response_date, d.response_name, d.response_note, d.responded_at, d.response_signature IS NOT NULL
    FROM outbound.send_log l LEFT JOIN core.email_outbox m ON m.id = l.email_id LEFT JOIN outbound.documents d ON d.id = l.document_id
    WHERE l.subject_type = p_type AND l.subject_id = p_id AND outbound.can_see(l.subject_type, l.organization_id, l.project_id)
    UNION ALL
    SELECT a.id, 'portal', NULL, s.name, NULL, a.created_at, NULL, 0, a.response, a.response_date, a.name, a.note, a.created_at, false
    FROM portal.supplier_answers a JOIN procurement.suppliers s ON s.id = a.supplier_id
    WHERE a.subject_type = p_type AND a.subject_id = p_id AND outbound.can_see(a.subject_type, a.organization_id, a.project_id)) x
  ORDER BY 6 DESC LIMIT 50
$$;

-- ---------------------------------------------------------------------
-- RLS a práva
-- ---------------------------------------------------------------------
ALTER TABLE portal.supplier_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE portal.supplier_answers ENABLE ROW LEVEL SECURITY;
CREATE POLICY supplier_items_select ON portal.supplier_items FOR SELECT USING (core.has_project_permission(project_id, 'diary.share'));
CREATE POLICY supplier_answers_select ON portal.supplier_answers FOR SELECT
  USING (core.has_project_permission(project_id, CASE subject_type WHEN 'purchase_order' THEN 'purchase.read' ELSE 'quality.read' END));
REVOKE ALL ON portal.supplier_items, portal.supplier_answers FROM PUBLIC, anon, authenticated;
GRANT SELECT ON portal.supplier_items, portal.supplier_answers TO authenticated;

REVOKE ALL ON FUNCTION portal._supplier(uuid, uuid), portal.add_supplier_item(uuid, uuid, uuid, uuid), portal.remove_supplier_item(uuid),
  portal.create_supplier_link(uuid, uuid, text, boolean, integer), portal._any_by_token(text, boolean), portal._by_token(text), portal._last_answer(text, uuid, uuid),
  portal.supplier_view(text), portal.supplier_file(text, uuid), portal.supplier_answer(text, text, uuid, text, date, text, text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION portal.add_supplier_item(uuid, uuid, uuid, uuid), portal.remove_supplier_item(uuid),
  portal.create_supplier_link(uuid, uuid, text, boolean, integer) TO authenticated;
GRANT EXECUTE ON FUNCTION portal.supplier_view(text), portal.supplier_file(text, uuid), portal.supplier_answer(text, text, uuid, text, date, text, text) TO anon;

INSERT INTO core.schema_version (version) VALUES ('20261219004800') ON CONFLICT DO NOTHING;
