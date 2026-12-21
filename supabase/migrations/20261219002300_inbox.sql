-- =====================================================================
-- Etapa 24: centrum upozornení v aplikácii (zvonček)
--  * každé upozornenie pre člena firmy (dovolenky, nákup, kvalita, BOZP, expirácie HR, zdieľaný výkres) sa zobrazí aj v aplikácii,
--    aj keď má používateľ e-mailové upozornenia vypnuté
--  * chatové správy sem nejdú – chat má vlastné neprečítané
--  * používateľ vidí iba svoje upozornenia a smie meniť iba „prečítané“; vkladá iba databáza
--  * staré upozornenia (prečítané po 90 dňoch, všetky po 180 dňoch) sa mažú
-- =====================================================================
CREATE TABLE core.inbox (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES core.users (id) ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind ~ '^[a-z_]{2,40}$'),
  title text NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
  body text CHECK (body IS NULL OR length(body) <= 600),
  link_path text CHECK (link_path IS NULL OR link_path ~ '^/[A-Za-z0-9/_?=&.-]*$'),
  dedup_key text NOT NULL UNIQUE,
  read_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX inbox_user_idx ON core.inbox (user_id, organization_id, created_at DESC);
CREATE INDEX inbox_unread_idx ON core.inbox (user_id, organization_id) WHERE read_at IS NULL;

ALTER TABLE core.inbox ENABLE ROW LEVEL SECURITY;
CREATE POLICY inbox_select ON core.inbox FOR SELECT USING (user_id = auth.uid());
CREATE POLICY inbox_update ON core.inbox FOR UPDATE USING (user_id = auth.uid()) WITH CHECK (user_id = auth.uid());
CREATE POLICY inbox_delete ON core.inbox FOR DELETE USING (user_id = auth.uid());
GRANT SELECT, DELETE ON core.inbox TO authenticated;
GRANT UPDATE (read_at) ON core.inbox TO authenticated;

CREATE OR REPLACE FUNCTION core.inbox_add(p_org uuid, p_user uuid, p_kind text, p_title text, p_body text, p_link text, p_dedup text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF p_user IS NULL OR p_kind = 'chat_message' THEN
    RETURN;
  END IF;
  INSERT INTO core.inbox (organization_id, user_id, kind, title, body, link_path, dedup_key)
  VALUES (p_org, p_user, p_kind, left(coalesce(nullif(btrim(p_title), ''), 'Upozornenie'), 200),
          CASE WHEN length(p_body) > 600 THEN left(p_body, 597) || '…' ELSE p_body END, p_link, p_dedup)
  ON CONFLICT (dedup_key) DO NOTHING;
END $$;
REVOKE ALL ON FUNCTION core.inbox_add(uuid, uuid, text, text, text, text, text) FROM PUBLIC, anon, authenticated;

-- Upozornenie v aplikácii vznikne vždy (aj pri vypnutom e-maile); e-mail podľa nastavení ako doteraz.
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
               ELSE pr.email_purchase END;
  IF pr.user_id IS NOT NULL AND NOT v_on THEN
    RETURN;
  END IF;
  INSERT INTO core.email_outbox (organization_id, user_id, kind, subject, body, link_path, dedup_key)
  VALUES (p_org, p_user, p_kind, left(p_subject, 200), p_body, p_link, p_dedup)
  ON CONFLICT (dedup_key) DO NOTHING;
END $$;
REVOKE ALL ON FUNCTION core.enqueue_email(uuid, uuid, text, text, text, text, text) FROM PUBLIC, anon, authenticated;

-- E-maily vkladané priamo (napr. výkres zdieľaný kolegovi) sa tiež objavia v aplikácii.
CREATE OR REPLACE FUNCTION core.outbox_to_inbox() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  PERFORM core.inbox_add(NEW.organization_id, NEW.user_id, NEW.kind, NEW.subject, NEW.body, NEW.link_path, NEW.dedup_key);
  RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION core.outbox_to_inbox() FROM PUBLIC, anon, authenticated;
CREATE TRIGGER to_inbox AFTER INSERT ON core.email_outbox FOR EACH ROW WHEN (NEW.user_id IS NOT NULL)
  EXECUTE FUNCTION core.outbox_to_inbox();

-- Údržba (spúšťa sa s rozosielaním e-mailov): staré upozornenia sa mažú.
CREATE OR REPLACE FUNCTION core.purge_inbox() RETURNS integer
LANGUAGE sql SECURITY DEFINER SET search_path = '' AS $$
  WITH d AS (DELETE FROM core.inbox WHERE (read_at IS NOT NULL AND read_at < now() - interval '90 days')
                                       OR created_at < now() - interval '180 days' RETURNING 1)
  SELECT count(*)::int FROM d;
$$;
REVOKE ALL ON FUNCTION core.purge_inbox() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION core.purge_inbox() TO service_role;
