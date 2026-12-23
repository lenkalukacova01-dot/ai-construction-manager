-- Etapa 45: včasné upozornenia a ranný súhrn.
-- Meškajúce dodávky, nedostatky, nová verzia výkresu, meškajúci harmonogram, čerpanie rozpočtu 80/100 %,
-- schválenia čakajúce viac ako 2 dni. Denné pripomienky prídu e-mailom ako jeden súhrn.

ALTER TABLE core.notification_prefs ADD COLUMN daily_digest boolean NOT NULL DEFAULT true;
GRANT UPDATE (daily_digest) ON core.notification_prefs TO authenticated;

-- Súhrn je iba e-mail; jednotlivé upozornenia už v aplikácii sú.
CREATE OR REPLACE FUNCTION core.inbox_add(p_org uuid, p_user uuid, p_kind text, p_title text, p_body text, p_link text, p_dedup text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF p_user IS NULL OR p_kind IN ('chat_message', 'daily_digest') THEN
    RETURN;
  END IF;
  INSERT INTO core.inbox (organization_id, user_id, kind, title, body, link_path, dedup_key)
  VALUES (p_org, p_user, p_kind, left(coalesce(nullif(btrim(p_title), ''), 'Upozornenie'), 200),
          CASE WHEN length(p_body) > 600 THEN left(p_body, 597) || '…' ELSE p_body END, p_link, p_dedup)
  ON CONFLICT (dedup_key) DO NOTHING;
END $$;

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
               WHEN p_kind LIKE 'quality\_%' OR p_kind = 'safety_report' THEN pr.email_quality
               WHEN p_kind = 'chat_message' THEN pr.email_chat
               WHEN p_kind LIKE 'task\_%' THEN pr.email_tasks
               WHEN p_kind LIKE 'invoice\_%' OR p_kind = 'budget_alert' THEN pr.email_finance
               WHEN p_kind LIKE 'diary\_%' OR p_kind LIKE 'hours\_%' OR p_kind IN ('schedule_late', 'drawing_version') THEN pr.email_sites
               ELSE pr.email_purchase END;
  IF pr.user_id IS NOT NULL AND NOT v_on THEN
    RETURN;
  END IF;
  INSERT INTO core.email_outbox (organization_id, user_id, kind, subject, body, link_path, dedup_key)
  VALUES (p_org, p_user, p_kind, left(p_subject, 200), p_body, p_link, p_dedup)
  ON CONFLICT (dedup_key) DO NOTHING;
END $$;

-- Nedostatok označený ako odstránený: dozvedia sa to tí, ktorí ho smú overiť.
CREATE FUNCTION quality.notify_resolved() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  PERFORM outbound._notify(NEW.organization_id, NEW.project_id, 'quality.verify', auth.uid(), 'quality_resolved',
    'Na overenie: ' || NEW.title,
    'Stavba ' || (SELECT project_number || ' ' || name FROM projects.projects WHERE id = NEW.project_id) || '. Nedostatok je označený ako odstránený.'
      || coalesce(E'\n' || NEW.resolution_note, ''),
    '/quality/issues/' || NEW.id, 'quality_resolved:' || NEW.id || ':' || NEW.version);
  RETURN NULL;
END $$;
CREATE TRIGGER notify_resolved AFTER UPDATE OF status ON quality.issues FOR EACH ROW
  WHEN (NEW.status = 'resolved' AND OLD.status = 'open') EXECUTE FUNCTION quality.notify_resolved();

-- Nová verzia výkresu: každému, kto má na stavbe prístup k dokumentom, aby nestaval podľa starej.
CREATE FUNCTION documents.notify_drawing() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  PERFORM outbound._notify(NEW.organization_id, NEW.project_id, 'document.read', auth.uid(), 'drawing_version',
    'Nová verzia výkresu: ' || NEW.title,
    'Stavba ' || (SELECT project_number || ' ' || name FROM projects.projects WHERE id = NEW.project_id) || '. Platí verzia ' || NEW.current_version_no
      || ', verziu ' || OLD.current_version_no || ' už nepoužívajte.'
      || coalesce(E'\nZmena: ' || (SELECT v.change_note FROM documents.document_versions v WHERE v.document_id = NEW.id AND v.version_no = NEW.current_version_no), ''),
    '/projects/' || NEW.project_id || '/documents/' || NEW.id, 'drawing_version:' || NEW.id || ':' || NEW.current_version_no);
  RETURN NULL;
END $$;
CREATE TRIGGER notify_drawing AFTER UPDATE OF current_version_no ON documents.documents FOR EACH ROW
  WHEN (NEW.category = 'drawing' AND NEW.record_status = 'active' AND NEW.current_version_no > OLD.current_version_no)
  EXECUTE FUNCTION documents.notify_drawing();

-- Denná kontrola. Opakované spustenie v ten istý deň nič nepošle dvakrát (kľúče upozornení).
CREATE FUNCTION outbound.run_alerts(p_today date DEFAULT (now() AT TIME ZONE 'Europe/Bratislava')::date) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE r record; u uuid; v_prev text; v_n integer; v_text text; v_week text := to_char(p_today, 'IYYY-IW'); v_pct numeric;
BEGIN
  -- Dodávky po termíne: v prvý deň a potom raz za týždeň, najviac 30 dní.
  FOR r IN SELECT o.*, s.name AS supplier, p.project_number || ' ' || p.name AS proj
           FROM procurement.purchase_orders o JOIN procurement.suppliers s ON s.id = o.supplier_id JOIN projects.projects p ON p.id = o.project_id
           WHERE o.status IN ('approved', 'partially_received') AND p.record_status = 'active' AND o.delivery_date BETWEEN p_today - 30 AND p_today - 1 LOOP
    PERFORM outbound._notify(r.organization_id, r.project_id, 'purchase.write', NULL, 'order_late',
      CASE WHEN r.status = 'approved' THEN 'Mešká dodávka: ' ELSE 'Chýba časť dodávky: ' END || r.supplier || ', ' || r.number,
      'Stavba ' || r.proj || '. ' || r.title || ', termín dodania bol ' || to_char(r.delivery_date, 'DD.MM.YYYY') || '.',
      '/orders/' || r.id, 'order_late:' || r.id || ':' || r.delivery_date || ':' || (p_today - r.delivery_date - 1) / 7);
  END LOOP;

  -- Nedostatky po termíne: zodpovednému a tým, ktorí ich overujú.
  FOR r IN SELECT i.*, p.project_number || ' ' || p.name AS proj, s.name AS supplier
           FROM quality.issues i JOIN projects.projects p ON p.id = i.project_id LEFT JOIN procurement.suppliers s ON s.id = i.responsible_supplier_id
           WHERE i.status = 'open' AND p.record_status = 'active' AND i.due_date BETWEEN p_today - 30 AND p_today - 1 LOOP
    v_text := 'Stavba ' || r.proj || '. Termín odstránenia bol ' || to_char(r.due_date, 'DD.MM.YYYY') || '.' || coalesce(' Zodpovedá: ' || r.supplier || '.', '');
    PERFORM core.enqueue_email(r.organization_id, r.responsible_user_id, 'quality_overdue', 'Nedostatok po termíne: ' || r.title, v_text,
      '/quality/issues/' || r.id, 'quality_overdue:' || r.id || ':' || r.due_date || ':' || (p_today - r.due_date - 1) / 7 || ':' || r.responsible_user_id);
    PERFORM outbound._notify(r.organization_id, r.project_id, 'quality.verify', r.responsible_user_id, 'quality_overdue', 'Nedostatok po termíne: ' || r.title, v_text,
      '/quality/issues/' || r.id, 'quality_overdue:' || r.id || ':' || r.due_date || ':' || (p_today - r.due_date - 1) / 7);
  END LOOP;

  -- Harmonogram: raz za týždeň jeden prehľad za stavbu. Kto neplánuje, vidí iba svoje činnosti.
  FOR r IN SELECT p.id, p.organization_id, p.project_number || ' ' || p.name AS proj FROM projects.projects p
           WHERE p.record_status = 'active' AND p.status = 'in_progress'
             AND EXISTS (SELECT 1 FROM schedule.activities a WHERE a.project_id = p.id AND a.end_date < p_today AND a.status NOT IN ('done', 'approved')) LOOP
    FOR u IN SELECT * FROM core._members(r.organization_id, NULL) LOOP
      v_prev := core._act_as(u);
      SELECT count(*), string_agg(x.line, E'\n') FILTER (WHERE x.rn <= 5) INTO v_n, v_text FROM (
        SELECT a.name || ': mala skončiť ' || to_char(a.end_date, 'DD.MM.YYYY') || ', hotovo ' || round(a.progress_pct) || ' %' AS line,
               row_number() OVER (ORDER BY a.end_date, a.id) AS rn
        FROM schedule.activities a WHERE a.project_id = r.id AND a.end_date < p_today AND a.status NOT IN ('done', 'approved')
          AND (a.responsible_id = u OR core.has_project_permission(r.id, 'schedule.manage'))) x;
      PERFORM core._act_restore(v_prev);
      IF v_n > 0 THEN
        PERFORM core.enqueue_email(r.organization_id, u, 'schedule_late', 'Harmonogram mešká: ' || r.proj || ' (' || v_n || ')',
          'Nedokončené činnosti po termíne:' || E'\n' || v_text || CASE WHEN v_n > 5 THEN E'\n… a ďalšie: ' || (v_n - 5) ELSE '' END,
          '/projects/' || r.id || '/schedule', 'schedule_late:' || r.id || ':' || u || ':' || v_week);
      END IF;
    END LOOP;
  END LOOP;

  -- Rozpočet: skutočné náklady prekročili 80 % alebo 100 % plánovaných. Pre každú verziu rozpočtu a hranicu raz.
  FOR r IN SELECT b.id, b.organization_id, b.project_id, p.project_number || ' ' || p.name AS proj, p.currency,
                  (SELECT coalesce(sum(i.total_cost), 0) FROM budgets.budget_items i WHERE i.budget_id = b.id) AS planned,
                  (SELECT coalesce(sum(c.amount), 0) FROM controlling.cost_entries c WHERE c.project_id = b.project_id AND c.record_status = 'active') AS actual
           FROM budgets.budgets b JOIN projects.projects p ON p.id = b.project_id
           WHERE b.status = 'approved' AND p.record_status = 'active' AND p.status NOT IN ('completed', 'archived') LOOP
    CONTINUE WHEN r.planned <= 0 OR r.actual < 0.8 * r.planned;
    v_pct := floor(100 * r.actual / r.planned);
    PERFORM outbound._notify(r.organization_id, r.project_id, 'controlling.read', NULL, 'budget_alert',
      CASE WHEN r.actual >= r.planned THEN 'Rozpočet je vyčerpaný: ' ELSE 'Rozpočet sa míňa: ' END || r.proj || ' (' || v_pct || ' %)',
      'Skutočné náklady ' || outbound._money(r.actual, r.currency) || ' z plánovaných ' || outbound._money(r.planned, r.currency) || '.',
      '/projects/' || r.project_id || '/economics', 'budget_alert:' || r.id || ':' || CASE WHEN r.actual >= r.planned THEN 100 ELSE 80 END);
  END LOOP;

  -- Schválenia, ktoré čakajú viac ako 2 dni: jeden súhrn každému, kto ich smie schváliť, najviac raz za 3 dni.
  FOR r IN SELECT DISTINCT x.org FROM (
             SELECT organization_id AS org FROM procurement.purchase_orders WHERE status = 'submitted' AND submitted_at < p_today - 1
             UNION ALL SELECT organization_id FROM finance.invoices WHERE status = 'draft' AND direction = 'received' AND total_gross > 0 AND created_at < p_today - 1
             UNION ALL SELECT organization_id FROM changes.change_orders WHERE status = 'submitted'
             UNION ALL SELECT organization_id FROM workforce.leave_requests WHERE status = 'pending' AND created_at < p_today - 1) x LOOP
    FOR u IN SELECT * FROM core._members(r.org, NULL) LOOP
      v_prev := core._act_as(u);
      SELECT string_agg(y.label || ': ' || y.n, E'\n' ORDER BY y.ord), sum(y.n) INTO v_text, v_n FROM (
        SELECT 1 AS ord, 'Objednávky' AS label, count(*) AS n FROM procurement.purchase_orders o
          WHERE o.organization_id = r.org AND o.status = 'submitted' AND o.submitted_at < p_today - 1 AND procurement.can_approve(o.id)
        UNION ALL SELECT 2, 'Prijaté faktúry', count(*) FROM finance.invoices i
          WHERE i.organization_id = r.org AND i.status = 'draft' AND i.direction = 'received' AND i.total_gross > 0 AND i.created_at < p_today - 1
            AND core.has_project_permission(i.project_id, 'invoice.approve')
        UNION ALL SELECT 3, 'Zmenové listy', count(*) FROM workflow.my_pending(r.org) m WHERE m.submitted_at < p_today - 1
        UNION ALL SELECT 4, 'Neprítomnosti', count(*) FROM workforce.leave_requests l
          WHERE l.organization_id = r.org AND l.status = 'pending' AND l.created_at < p_today - 1 AND workforce.can_approve_leave(l.employee_id)) y
        WHERE y.n > 0;
      PERFORM core._act_restore(v_prev);
      IF v_n > 0 THEN
        PERFORM core.enqueue_email(r.org, u, 'approval_waiting', 'Viac ako 2 dni čaká na schválenie: ' || v_n, v_text, '/approvals',
          'approval_waiting:' || r.org || ':' || u || ':' || (p_today - DATE '2026-01-01') / 3);
      END IF;
    END LOOP;
  END LOOP;
END $$;

-- Ranný súhrn: e-maily, ktoré vznikli v tejto dennej úlohe, spojí do jedného pre každého človeka (od 2 správ).
-- Pôvodné riadky ostanú so stavom "skipped", aby sa ich kľúče nepoužili znova.
CREATE FUNCTION outbound.make_digest(p_today date DEFAULT (now() AT TIME ZONE 'Europe/Bratislava')::date) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE r record; v_made integer := 0;
BEGIN
  FOR r IN SELECT o.organization_id AS org, o.user_id AS usr, array_agg(o.id) AS ids, count(*) AS n,
                  string_agg('• ' || o.subject || CASE WHEN o.body <> '' THEN E'\n  ' || left(split_part(o.body, E'\n', 1), 200) ELSE '' END, E'\n'
                             ORDER BY o.kind, o.subject) AS txt
           FROM core.email_outbox o LEFT JOIN core.notification_prefs pr ON pr.organization_id = o.organization_id AND pr.user_id = o.user_id
           WHERE o.created_at = now() AND o.status = 'pending' AND o.user_id IS NOT NULL AND o.document_id IS NULL AND o.kind <> 'daily_digest'
             AND coalesce(pr.daily_digest, true)
           GROUP BY 1, 2 HAVING count(*) > 1 LOOP
    INSERT INTO core.email_outbox (organization_id, user_id, kind, subject, body, link_path, dedup_key)
    VALUES (r.org, r.usr, 'daily_digest', 'Ranný súhrn ' || to_char(p_today, 'DD.MM.YYYY') || ': ' || r.n || ' upozornení',
            left(r.txt, 15000) || CASE WHEN length(r.txt) > 15000 THEN E'\n…' ELSE '' END, '/notifications',
            'daily_digest:' || r.org || ':' || r.usr || ':' || extensions.gen_random_uuid());
    UPDATE core.email_outbox SET status = 'skipped' WHERE id = ANY (r.ids);
    v_made := v_made + 1;
  END LOOP;
  RETURN v_made;
END $$;

REVOKE ALL ON FUNCTION outbound.run_alerts(date), outbound.make_digest(date), quality.notify_resolved(), documents.notify_drawing()
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION outbound.run_alerts(date), outbound.make_digest(date) TO service_role;

INSERT INTO core.schema_version (version) VALUES ('20261219004400') ON CONFLICT DO NOTHING;
