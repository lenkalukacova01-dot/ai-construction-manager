-- =====================================================================
-- Etapa 31: push notifikácie (štandard Web Push, zadarmo – bez platenej služby tretej strany).
--  * každé upozornenie, ktoré vznikne v aplikácii (core.inbox), sa pošle aj ako push na zariadenia používateľa,
--    ktoré si push zapli – ak ho používateľ v danej firme nevypol,
--  * odber zariadenia patrí iba používateľovi (RLS); adresa odberu musí patriť známej push službe prehliadača
--    (Google, Mozilla, Apple, Microsoft), aby server nemohol byť zneužitý na volanie ľubovoľných adries (SSRF),
--  * obsah správy je šifrovaný pre zariadenie (RFC 8291); push služba prehliadača ho neprečíta,
--  * odoslané správy sa hneď mažú, neúspešné po 7 dňoch; neplatné odbery (404/410) sa odstránia.
-- =====================================================================

ALTER TABLE core.notification_prefs ADD COLUMN push_enabled boolean NOT NULL DEFAULT true;
GRANT INSERT (push_enabled), UPDATE (push_enabled) ON core.notification_prefs TO authenticated;

CREATE OR REPLACE FUNCTION core.push_endpoint_ok(p text) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
  SELECT length(p) <= 1000 AND p ~ ('^https://(fcm\.googleapis\.com|android\.googleapis\.com|updates\.push\.services\.mozilla\.com|'
    || '[a-z0-9.-]+\.push\.services\.mozilla\.com|web\.push\.apple\.com|[a-z0-9.-]+\.push\.apple\.com|'
    || '[a-z0-9.-]+\.notify\.windows\.com)/[A-Za-z0-9_:/.~%=+-]+$')
$$;

CREATE TABLE core.push_subscriptions (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  user_id uuid NOT NULL DEFAULT auth.uid() REFERENCES core.users (id) ON DELETE CASCADE,
  endpoint text NOT NULL UNIQUE CHECK (core.push_endpoint_ok(endpoint)),
  p256dh text NOT NULL CHECK (p256dh ~ '^[A-Za-z0-9_-]{80,100}$'),
  auth_secret text NOT NULL CHECK (auth_secret ~ '^[A-Za-z0-9_-]{16,32}$'),
  device_label text CHECK (device_label IS NULL OR length(device_label) <= 120),
  created_at timestamptz NOT NULL DEFAULT now(),
  last_success_at timestamptz,
  failures integer NOT NULL DEFAULT 0 CHECK (failures >= 0)
);
CREATE INDEX push_subscriptions_user_idx ON core.push_subscriptions (user_id);
ALTER TABLE core.push_subscriptions ENABLE ROW LEVEL SECURITY;
CREATE POLICY push_sub_select ON core.push_subscriptions FOR SELECT USING (user_id = auth.uid());
CREATE POLICY push_sub_insert ON core.push_subscriptions FOR INSERT WITH CHECK (user_id = auth.uid());
CREATE POLICY push_sub_delete ON core.push_subscriptions FOR DELETE USING (user_id = auth.uid());
GRANT SELECT (id, user_id, endpoint, device_label, created_at, last_success_at, failures),
  INSERT (endpoint, p256dh, auth_secret, device_label), DELETE ON core.push_subscriptions TO authenticated;

-- Rovnaké zariadenie môže prejsť k inému používateľovi (odhlásenie a prihlásenie inej osoby na tom istom počítači):
-- odber sa vtedy presunie na nového používateľa – starý ho stratí.
CREATE OR REPLACE FUNCTION core.save_push_subscription(p_endpoint text, p_p256dh text, p_auth text, p_label text)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_id uuid;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Prihláste sa, prosím.' USING ERRCODE = 'P0401';
  END IF;
  IF NOT core.push_endpoint_ok(p_endpoint) THEN
    RAISE EXCEPTION 'Adresa odberu nepatrí podporovanej push službe prehliadača.' USING ERRCODE = 'P0422';
  END IF;
  INSERT INTO core.push_subscriptions (user_id, endpoint, p256dh, auth_secret, device_label)
  VALUES (auth.uid(), p_endpoint, p_p256dh, p_auth, left(p_label, 120))
  ON CONFLICT (endpoint) DO UPDATE SET user_id = auth.uid(), p256dh = EXCLUDED.p256dh, auth_secret = EXCLUDED.auth_secret,
    device_label = EXCLUDED.device_label, failures = 0, created_at = now()
  RETURNING id INTO v_id;
  RETURN v_id;
END $$;
GRANT EXECUTE ON FUNCTION core.save_push_subscription(text, text, text, text) TO authenticated;

CREATE TABLE core.push_outbox (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES core.users (id) ON DELETE CASCADE,
  organization_id uuid REFERENCES core.organizations (id) ON DELETE CASCADE,   -- NULL = skúšobná notifikácia
  kind text NOT NULL,
  title text NOT NULL,
  body text,
  link_path text,
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'sending', 'failed')),
  attempts integer NOT NULL DEFAULT 0,
  next_attempt_at timestamptz NOT NULL DEFAULT now(),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX push_outbox_due_idx ON core.push_outbox (next_attempt_at) WHERE status IN ('pending', 'sending');
ALTER TABLE core.push_outbox ENABLE ROW LEVEL SECURITY;          -- bez politík: priamo ju nevidí nikto

-- Nové upozornenie v aplikácii → push, ak má používateľ aspoň jedno zariadenie a push v tejto firme nevypol.
CREATE OR REPLACE FUNCTION core.queue_push_from_inbox() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM core.push_subscriptions s WHERE s.user_id = NEW.user_id)
     AND coalesce((SELECT p.push_enabled FROM core.notification_prefs p
                   WHERE p.organization_id = NEW.organization_id AND p.user_id = NEW.user_id), true) THEN
    INSERT INTO core.push_outbox (user_id, organization_id, kind, title, body, link_path)
    VALUES (NEW.user_id, NEW.organization_id, NEW.kind, NEW.title, left(NEW.body, 180), NEW.link_path);
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER queue_push AFTER INSERT ON core.inbox FOR EACH ROW EXECUTE FUNCTION core.queue_push_from_inbox();

-- Odosielač (service_role): vyberie správy na odoslanie spolu so zariadeniami používateľa.
CREATE OR REPLACE FUNCTION core.claim_push(p_limit integer DEFAULT 50)
RETURNS TABLE (id uuid, title text, body text, link_path text, kind text, subscriptions jsonb)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  DELETE FROM core.push_outbox x WHERE x.status = 'failed' AND x.created_at < now() - interval '7 days';
  DELETE FROM core.push_outbox x WHERE x.created_at < now() - interval '2 days';      -- staré upozornenie už nie je aktuálne
  RETURN QUERY
  WITH picked AS (
    SELECT x.id FROM core.push_outbox x
    WHERE x.status IN ('pending', 'sending') AND x.next_attempt_at <= now()
    ORDER BY x.next_attempt_at LIMIT least(greatest(p_limit, 1), 200)
    FOR UPDATE SKIP LOCKED)
  UPDATE core.push_outbox x SET status = 'sending', attempts = x.attempts + 1, next_attempt_at = now() + interval '10 minutes'
  FROM picked WHERE x.id = picked.id
  RETURNING x.id, x.title, x.body, x.link_path, x.kind,
    coalesce((SELECT jsonb_agg(jsonb_build_object('id', s.id, 'endpoint', s.endpoint, 'p256dh', s.p256dh, 'auth', s.auth_secret))
              FROM core.push_subscriptions s WHERE s.user_id = x.user_id), '[]'::jsonb);
END $$;

-- Výsledok: odoslané sa zmaže, neplatné odbery (gone) sa odstránia, inak ďalší pokus (najviac 3).
CREATE OR REPLACE FUNCTION core.finish_push(p_id uuid, p_ok_subs uuid[], p_gone_subs uuid[], p_failed boolean) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  DELETE FROM core.push_subscriptions WHERE id = ANY (coalesce(p_gone_subs, '{}'));
  UPDATE core.push_subscriptions SET last_success_at = now(), failures = 0 WHERE id = ANY (coalesce(p_ok_subs, '{}'));
  IF p_failed THEN
    UPDATE core.push_outbox SET status = CASE WHEN attempts >= 3 THEN 'failed' ELSE 'pending' END,
      next_attempt_at = now() + make_interval(mins => 2 * attempts * attempts)
    WHERE id = p_id AND status = 'sending';
  ELSE
    DELETE FROM core.push_outbox WHERE id = p_id;
  END IF;
END $$;

-- Skúšobná notifikácia na vlastné zariadenia (najviac raz za 30 sekúnd). Vráti počet zariadení.
CREATE TABLE core.push_test_requests (
  user_id uuid PRIMARY KEY REFERENCES core.users (id) ON DELETE CASCADE,
  requested_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE core.push_test_requests ENABLE ROW LEVEL SECURITY;   -- bez politík: používa ju iba funkcia nižšie

CREATE OR REPLACE FUNCTION core.queue_test_push() RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_n integer; v_ok boolean;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Prihláste sa, prosím.' USING ERRCODE = 'P0401';
  END IF;
  SELECT count(*) INTO v_n FROM core.push_subscriptions WHERE user_id = auth.uid();
  IF v_n = 0 THEN
    RAISE EXCEPTION 'Na žiadnom zariadení nemáte zapnuté push notifikácie.' USING ERRCODE = 'P0409';
  END IF;
  INSERT INTO core.push_test_requests (user_id) VALUES (auth.uid())
  ON CONFLICT (user_id) DO UPDATE SET requested_at = now()
    WHERE core.push_test_requests.requested_at < now() - interval '30 seconds'
  RETURNING true INTO v_ok;
  IF v_ok IS NULL THEN
    RAISE EXCEPTION 'Skúšobnú notifikáciu môžete poslať znova o chvíľu.' USING ERRCODE = 'P0429';
  END IF;
  INSERT INTO core.push_outbox (user_id, kind, title, body, link_path)
  VALUES (auth.uid(), 'test', 'Skúšobná notifikácia', 'Push notifikácie fungujú.', '/settings/notifications');
  RETURN v_n;
END $$;
GRANT EXECUTE ON FUNCTION core.queue_test_push() TO authenticated;

REVOKE ALL ON FUNCTION core.claim_push(integer), core.finish_push(uuid, uuid[], uuid[], boolean) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION core.claim_push(integer), core.finish_push(uuid, uuid[], uuid[], boolean) TO service_role;

INSERT INTO core.schema_version (version) VALUES ('20261219003000') ON CONFLICT DO NOTHING;
