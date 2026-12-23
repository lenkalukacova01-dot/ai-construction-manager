-- =====================================================================
-- Etapa 42: zoznam PIN kódov pre vlastníka, export a poslanie pracovníkovi.
--
--  * hromadné zobrazenie, export aj príprava správy sú iba pre vlastníka firmy (rolu) a každé čítanie PIN kódu je v audite,
--  * správu posiela vlastník zo svojho telefónu alebo pošty, aplikácia ju iba predvyplní; preto sa eviduje „pripravené“, nie „doručené“,
--  * nový PIN značku o poslaní zruší, lebo pracovník má v správe už neplatný kód.
-- =====================================================================
ALTER TABLE attendance.pins ADD COLUMN shared_at timestamptz, ADD COLUMN shared_via text CHECK (shared_via IN ('sms', 'email'));

-- Jediné miesto, kde sa PIN číta späť. Volajú ho iba funkcie nižšie.
CREATE OR REPLACE FUNCTION attendance._read_pin(p_employee uuid, p_action text, p_extra jsonb) RETURNS text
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
  VALUES (v_org, 'attendance', 'pins', p_employee::text, p_action, jsonb_build_object('employee', attendance.employee_name(p_employee)) || p_extra, auth.uid(),
    nullif(current_setting('app.request_id', true), ''), nullif(current_setting('app.client_ip', true), ''), nullif(current_setting('app.user_agent', true), ''));
  RETURN extensions.pgp_sym_decrypt(x.pin_enc, (SELECT key FROM attendance.pin_keys WHERE organization_id = v_org));
END $$;

CREATE OR REPLACE FUNCTION attendance.reveal_pin(p_employee uuid) RETURNS text
LANGUAGE sql SECURITY DEFINER SET search_path = '' AS $$ SELECT attendance._read_pin(p_employee, 'VIEW', '{}') $$;

-- Všetky PIN kódy aktívnych pracovníkov; ktorý sa zobraziť nedá alebo chýba, je prázdny.
CREATE OR REPLACE FUNCTION attendance.reveal_pins(p_org uuid, p_export boolean) RETURNS TABLE (employee_id uuid, employee_name text, "position" text, pin text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NOT attendance.is_owner(p_org) THEN RAISE EXCEPTION 'PIN kódy si môže zobraziť iba vlastník firmy.' USING ERRCODE = 'P0403'; END IF;
  RETURN QUERY SELECT e.id, e.last_name || ' ' || e.first_name, e.position,
      CASE WHEN x.pin_enc IS NOT NULL THEN attendance._read_pin(e.id, CASE WHEN p_export THEN 'EXPORT' ELSE 'VIEW' END, '{}') END
    FROM workforce.employees e LEFT JOIN attendance.pins x ON x.employee_id = e.id
    WHERE e.organization_id = p_org AND e.is_active ORDER BY e.last_name, e.first_name;
END $$;

-- Kontakt zadaný pri posielaní sa uloží do karty zamestnanca, aby sa nabudúce nemusel písať znova.
CREATE OR REPLACE FUNCTION attendance.share_pin(p_employee uuid, p_via text, p_to text, p_save boolean) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_pin text := attendance._read_pin(p_employee, 'VIEW', jsonb_build_object('shared_via', p_via));
BEGIN
  UPDATE attendance.pins SET shared_at = now(), shared_via = p_via WHERE employee_id = p_employee;
  IF p_save THEN
    INSERT INTO workforce.employee_cards (organization_id, employee_id) SELECT e.organization_id, e.id FROM workforce.employees e WHERE e.id = p_employee
      ON CONFLICT (employee_id) DO NOTHING;
    IF p_via = 'sms' THEN UPDATE workforce.employee_cards SET phone = p_to WHERE employee_id = p_employee AND phone IS DISTINCT FROM p_to;
    ELSE UPDATE workforce.employee_cards SET email = p_to WHERE employee_id = p_employee AND email IS DISTINCT FROM p_to; END IF;
  END IF;
  RETURN v_pin;
END $$;

CREATE OR REPLACE FUNCTION attendance._store_pin(p_employee uuid, p_pin text, p_by uuid, p_by_employee boolean) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_org uuid := (SELECT organization_id FROM workforce.employees WHERE id = p_employee); v_enc bytea;
BEGIN
  INSERT INTO attendance.pin_keys (organization_id) VALUES (v_org) ON CONFLICT DO NOTHING;
  v_enc := extensions.pgp_sym_encrypt(p_pin, (SELECT key FROM attendance.pin_keys WHERE organization_id = v_org));
  INSERT INTO attendance.pins (employee_id, pin_hash, pin_enc, set_by, changed_by_employee)
  VALUES (p_employee, extensions.crypt(p_pin, extensions.gen_salt('bf', 8)), v_enc, p_by, p_by_employee)
  ON CONFLICT (employee_id) DO UPDATE SET pin_hash = excluded.pin_hash, pin_enc = excluded.pin_enc, set_by = excluded.set_by, set_at = now(),
    failed_count = 0, locked_until = NULL, changed_by_employee = excluded.changed_by_employee, shared_at = NULL, shared_via = NULL;
END $$;

DROP FUNCTION attendance.pin_status(uuid);
CREATE FUNCTION attendance.pin_status(p_org uuid) RETURNS TABLE (employee_id uuid, set_at timestamptz, locked_until timestamptz, changed_by_employee boolean,
                                                                 shared_at timestamptz, shared_via text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT x.employee_id, x.set_at, CASE WHEN x.locked_until > now() THEN x.locked_until END, x.changed_by_employee, x.shared_at, x.shared_via
  FROM attendance.pins x JOIN workforce.employees e ON e.id = x.employee_id WHERE e.organization_id = p_org AND attendance.can_manage_employee(e.id)
$$;

REVOKE ALL ON FUNCTION attendance._read_pin(uuid, text, jsonb), attendance.reveal_pins(uuid, boolean), attendance.share_pin(uuid, text, text, boolean),
  attendance.pin_status(uuid) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION attendance.reveal_pins(uuid, boolean), attendance.share_pin(uuid, text, text, boolean), attendance.pin_status(uuid) TO authenticated;

INSERT INTO core.schema_version (version) VALUES ('20261219004200') ON CONFLICT DO NOTHING;
