-- =====================================================================
-- Etapa 40: vlastník firmy si môže zobraziť PIN pracovníka.
--
--  * PIN sa popri odtlačku ukladá aj zašifrovaný. Prečítať ho vie iba funkcia attendance.reveal_pin,
--  * tá pustí iba vlastníka firmy (rolu, nie oprávnenie, aby sa právo nedalo prideliť nikomu inému),
--  * každé zobrazenie sa zapíše do auditu (bez samotného PIN kódu),
--  * PIN vydaný pred touto zmenou je iba odtlačok a zobraziť sa nedá, treba vydať nový.
-- =====================================================================
ALTER TABLE attendance.pins ADD COLUMN pin_enc bytea;

-- Šifrovací kľúč firmy. K tabuľke nemá prístup žiadna rola aplikácie.
CREATE TABLE attendance.pin_keys (
  organization_id uuid PRIMARY KEY REFERENCES core.organizations (id) ON DELETE CASCADE,
  key text NOT NULL DEFAULT encode(extensions.gen_random_bytes(32), 'hex')
);
ALTER TABLE attendance.pin_keys ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON attendance.pin_keys FROM PUBLIC, anon, authenticated, service_role;

CREATE OR REPLACE FUNCTION attendance.is_owner(p_org uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT core.is_member(p_org) AND EXISTS (
    SELECT 1 FROM core.user_roles ur JOIN core.roles r ON r.id = ur.role_id
    WHERE ur.organization_id = p_org AND ur.user_id = auth.uid() AND ur.status = 'active' AND ur.record_status = 'active'
      AND r.code = 'owner' AND r.organization_id IS NULL)
$$;

CREATE OR REPLACE FUNCTION attendance._store_pin(p_employee uuid, p_pin text, p_by uuid, p_by_employee boolean) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_org uuid := (SELECT organization_id FROM workforce.employees WHERE id = p_employee); v_enc bytea;
BEGIN
  INSERT INTO attendance.pin_keys (organization_id) VALUES (v_org) ON CONFLICT DO NOTHING;
  v_enc := extensions.pgp_sym_encrypt(p_pin, (SELECT key FROM attendance.pin_keys WHERE organization_id = v_org));
  INSERT INTO attendance.pins (employee_id, pin_hash, pin_enc, set_by, changed_by_employee)
  VALUES (p_employee, extensions.crypt(p_pin, extensions.gen_salt('bf', 8)), v_enc, p_by, p_by_employee)
  ON CONFLICT (employee_id) DO UPDATE SET pin_hash = excluded.pin_hash, pin_enc = excluded.pin_enc, set_by = excluded.set_by, set_at = now(),
    failed_count = 0, locked_until = NULL, changed_by_employee = excluded.changed_by_employee;
END $$;

CREATE OR REPLACE FUNCTION attendance.set_pin(p_employee uuid, p_pin text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NOT attendance.can_manage_employee(p_employee) THEN
    RAISE EXCEPTION 'Na vydanie PIN kódu tomuto pracovníkovi nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  PERFORM attendance._store_pin(p_employee, p_pin, auth.uid(), false);
END $$;

CREATE OR REPLACE FUNCTION attendance.reveal_pin(p_employee uuid) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_org uuid := (SELECT organization_id FROM workforce.employees WHERE id = p_employee); x attendance.pins;
BEGIN
  IF v_org IS NULL OR NOT attendance.is_owner(v_org) THEN
    RAISE EXCEPTION 'PIN kód si môže zobraziť iba vlastník firmy.' USING ERRCODE = 'P0403';
  END IF;
  SELECT * INTO x FROM attendance.pins WHERE employee_id = p_employee;
  IF NOT FOUND THEN RAISE EXCEPTION 'Pracovník ešte nemá PIN kód.' USING ERRCODE = 'P0404'; END IF;
  IF x.pin_enc IS NULL THEN
    RAISE EXCEPTION 'Tento PIN bol vydaný ešte predtým, ako sa dal zobraziť. Vydajte nový.' USING ERRCODE = 'P0409';
  END IF;
  INSERT INTO core.audit_logs (organization_id, table_schema, table_name, record_id, action, new_values, actor_user_id, request_id, client_ip, user_agent)
  VALUES (v_org, 'attendance', 'pins', p_employee::text, 'VIEW', jsonb_build_object('employee', attendance.employee_name(p_employee)), auth.uid(),
    nullif(current_setting('app.request_id', true), ''), nullif(current_setting('app.client_ip', true), ''), nullif(current_setting('app.user_agent', true), ''));
  RETURN extensions.pgp_sym_decrypt(x.pin_enc, (SELECT key FROM attendance.pin_keys WHERE organization_id = v_org));
END $$;

-- Zmena PIN kódu na tablete uloží aj zašifrovanú podobu; ostatné vetvy sú bez zmeny.
CREATE OR REPLACE FUNCTION attendance.panel_action(p_token_hash text, p_employee uuid, p_pin text, p jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  d attendance.devices := attendance._device(p_token_hash); v_auth jsonb := attendance._auth(d, p_employee, p_pin); a text := p ->> 'action';
  v_id uuid := (p ->> 'id')::uuid; r workforce.leave_requests; v_new text := p ->> 'new_pin'; v_from uuid; v_to uuid; v_name text;
  v_today date := (now() AT TIME ZONE attendance._tz(d.organization_id))::date;
BEGIN
  IF v_auth ->> 'status' <> 'ok' THEN RETURN v_auth; END IF;
  SELECT first_name || ' ' || last_name INTO v_name FROM workforce.employees WHERE id = p_employee;
  IF a = 'leave' THEN
    -- Opakované odoslanie tej istej žiadosti nič nezdvojí.
    IF EXISTS (SELECT 1 FROM workforce.leave_requests WHERE id = v_id AND employee_id = p_employee) THEN RETURN v_auth; END IF;
    INSERT INTO workforce.leave_requests (id, organization_id, employee_id, leave_type, date_from, date_to, half_day, note)
    VALUES (v_id, d.organization_id, p_employee, (p ->> 'leave_type')::workforce.leave_type, (p ->> 'date_from')::date, (p ->> 'date_to')::date,
            coalesce((p ->> 'half_day')::boolean, false), nullif(btrim(coalesce(p ->> 'note', '')), ''));
  ELSIF a IN ('leave_cancel', 'leave_answer') THEN
    SELECT * INTO r FROM workforce.leave_requests WHERE id = v_id AND employee_id = p_employee FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Žiadosť sa nenašla.' USING ERRCODE = 'P0404'; END IF;
    IF r.status <> 'pending' THEN RAISE EXCEPTION 'O žiadosti už bolo rozhodnuté.' USING ERRCODE = 'P0409'; END IF;
    IF a = 'leave_cancel' THEN
      PERFORM set_config('app.leave_flow', 'on', true);
      UPDATE workforce.leave_requests SET status = 'cancelled' WHERE id = v_id;
      PERFORM set_config('app.leave_flow', 'off', true);
    ELSE
      PERFORM workforce._answer_leave(v_id, p ->> 'answer');
    END IF;
  ELSIF a = 'transfer' THEN
    v_to := (p ->> 'to_project_id')::uuid;
    IF NOT EXISTS (SELECT 1 FROM projects.projects WHERE id = v_to AND organization_id = d.organization_id AND status NOT IN ('archived', 'completed')) THEN
      RAISE EXCEPTION 'Vybraná stavba nie je dostupná.' USING ERRCODE = 'P0422';
    END IF;
    IF (p ->> 'starts_on')::date < v_today THEN RAISE EXCEPTION 'Preloženie môže začať najskôr dnes.' USING ERRCODE = 'P0422'; END IF;
    IF EXISTS (SELECT 1 FROM attendance.transfer_requests WHERE id = v_id AND employee_id = p_employee) THEN RETURN v_auth; END IF;
    SELECT x.project_id INTO v_from FROM attendance.assignments x WHERE x.employee_id = p_employee AND x.valid_from <= v_today AND (x.valid_to IS NULL OR x.valid_to >= v_today)
      ORDER BY x.valid_from DESC LIMIT 1;
    v_from := coalesce(v_from, d.project_id);
    IF v_from = v_to THEN RAISE EXCEPTION 'Na túto stavbu ste už pridelený.' USING ERRCODE = 'P0422'; END IF;
    INSERT INTO attendance.transfer_requests (id, organization_id, employee_id, from_project_id, to_project_id, starts_on, ends_on, reason)
    VALUES (v_id, d.organization_id, p_employee, v_from, v_to, (p ->> 'starts_on')::date, (p ->> 'ends_on')::date, nullif(btrim(coalesce(p ->> 'reason', '')), ''));
    PERFORM attendance._notify(d.organization_id, v_to, 'attendance.approve', (SELECT user_id FROM workforce.employees WHERE id = p_employee), 'attendance_transfer',
      'Žiadosť o preloženie: ' || v_name, v_name || ' žiada o preloženie na stavbu ' || (SELECT name FROM projects.projects WHERE id = v_to) || ' od '
      || to_char((p ->> 'starts_on')::date, 'DD.MM.YYYY') || '.', '/attendance/transfers', 'attendance_transfer:' || v_id);
  ELSIF a = 'transfer_cancel' THEN
    UPDATE attendance.transfer_requests SET status = 'cancelled' WHERE id = v_id AND employee_id = p_employee AND status = 'pending';
    IF NOT FOUND THEN RAISE EXCEPTION 'O žiadosti už bolo rozhodnuté.' USING ERRCODE = 'P0409'; END IF;
  ELSIF a = 'pin' THEN
    IF v_new !~ '^[0-9]{4,6}$' OR v_new ~ '^(.)\1*$' OR position(v_new IN '01234567890') > 0 OR position(v_new IN '09876543210') > 0 THEN
      RAISE EXCEPTION 'Nový PIN musí mať 4 až 6 číslic a nesmie byť jednoduchý (1234, 0000…).' USING ERRCODE = 'P0422';
    END IF;
    PERFORM attendance._store_pin(p_employee, v_new, NULL, true);
  ELSE
    RAISE EXCEPTION 'Neznáma akcia.' USING ERRCODE = 'P0422';
  END IF;
  RETURN v_auth;
END $$;

REVOKE EXECUTE ON FUNCTION attendance.is_owner(uuid), attendance._store_pin(uuid, text, uuid, boolean), attendance.reveal_pin(uuid) FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION attendance.is_owner(uuid), attendance.reveal_pin(uuid) TO authenticated;

INSERT INTO core.schema_version (version) VALUES ('20261219004000') ON CONFLICT DO NOTHING;
