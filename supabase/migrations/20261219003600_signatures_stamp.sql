-- =====================================================================
-- Etapa 34: vlastnoručný (nakreslený) podpis denníka, pečiatka firmy a podpis na vydaných faktúrach.
--
--  * podpis denného záznamu sa ukladá spolu s uzamknutím záznamu a je nemenný,
--  * pečiatku firmy nahráva správca firmy; vidí ju iba správca a ten, kto smie vystavovať faktúry,
--  * pečiatka sa pri použití skopíruje na faktúru (neskoršia zmena pečiatky staré faktúry nezmení),
--  * pečiatka a podpis patria iba na vystavenú vydanú faktúru; dajú sa odstrániť a pridať znova,
--  * obrázky sa neukladajú do auditu, audit zachytí iba kto, kedy a čo pridal alebo odstránil.
-- Nakreslený podpis nie je kvalifikovaný elektronický podpis podľa nariadenia eIDAS.
-- =====================================================================

-- Audit tabuliek s obrázkami: rovnaký ako core.audit_row, ale bez obsahu obrázkov.
CREATE OR REPLACE FUNCTION core.audit_image_row() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  v_old jsonb := CASE WHEN TG_OP IN ('UPDATE', 'DELETE') THEN to_jsonb(OLD) END;
  v_new jsonb := CASE WHEN TG_OP IN ('INSERT', 'UPDATE') THEN to_jsonb(NEW) END;
  v_rec jsonb := coalesce(v_new, v_old);
  k text;
BEGIN
  FOREACH k IN ARRAY ARRAY['image', 'signature', 'stamp'] LOOP
    IF v_rec ? k THEN
      v_old := CASE WHEN v_old IS NOT NULL THEN (v_old - k) || jsonb_build_object('has_' || k, v_old ->> k IS NOT NULL) END;
      v_new := CASE WHEN v_new IS NOT NULL THEN (v_new - k) || jsonb_build_object('has_' || k, v_new ->> k IS NOT NULL) END;
    END IF;
  END LOOP;
  INSERT INTO core.audit_logs (organization_id, table_schema, table_name, record_id, action,
                               old_values, new_values, actor_user_id, request_id, client_ip, user_agent)
  VALUES ((v_rec ->> 'organization_id')::uuid, TG_TABLE_SCHEMA, TG_TABLE_NAME,
          coalesce(v_rec ->> 'entry_id', v_rec ->> 'invoice_id', v_rec ->> 'organization_id'), TG_OP, v_old, v_new, auth.uid(),
          nullif(current_setting('app.request_id', true), ''),
          nullif(current_setting('app.client_ip', true), ''),
          nullif(current_setting('app.user_agent', true), ''));
  RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION core.audit_image_row() FROM PUBLIC, anon, authenticated;

-- ---------------------------------------------------------------------
-- Podpis denného záznamu
-- ---------------------------------------------------------------------
CREATE TABLE diary.signatures (
  entry_id uuid PRIMARY KEY REFERENCES diary.entries (id) ON DELETE RESTRICT,
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  image bytea NOT NULL CHECK (octet_length(image) BETWEEN 8 AND 200000 AND substring(image FROM 1 FOR 8) = '\x89504e470d0a1a0a'::bytea),
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE RESTRICT
);
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON diary.signatures FOR EACH ROW EXECUTE FUNCTION core.audit_image_row();

CREATE OR REPLACE FUNCTION diary.guard_signature() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  RAISE EXCEPTION 'Podpis denného záznamu je nemenný.' USING ERRCODE = 'P0409';
END $$;
CREATE TRIGGER guard_signature BEFORE UPDATE OR DELETE ON diary.signatures
  FOR EACH ROW EXECUTE FUNCTION diary.guard_signature();

ALTER TABLE diary.signatures ENABLE ROW LEVEL SECURITY;
CREATE POLICY signatures_select ON diary.signatures FOR SELECT USING (core.has_project_permission(project_id, 'diary.read'));
REVOKE ALL ON diary.signatures FROM anon, authenticated;
GRANT SELECT ON diary.signatures TO authenticated;

-- Podpis s obrázkom. Oprávnenie, verziu a uzamknutie rieši pôvodná funkcia; všetko prebehne v jednej transakcii.
-- Pôvodná funkcia bez obrázka zostáva, kým beží staršia verzia aplikácie; nové API ju priamo nevolá.
CREATE OR REPLACE FUNCTION diary.sign_entry(p_id uuid, p_expected_version integer, p_image bytea) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF p_image IS NULL THEN
    RAISE EXCEPTION 'Podpíšte sa do vyznačeného poľa.' USING ERRCODE = 'P0422';
  END IF;
  PERFORM diary.sign_entry(p_id, p_expected_version);
  INSERT INTO diary.signatures (entry_id, organization_id, project_id, image, created_by)
  SELECT e.id, e.organization_id, e.project_id, p_image, auth.uid() FROM diary.entries e WHERE e.id = p_id;
END $$;
REVOKE ALL ON FUNCTION diary.sign_entry(uuid, integer, bytea), diary.guard_signature() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION diary.sign_entry(uuid, integer, bytea) TO authenticated;

-- Podklady PDF denníka obsahujú aj podpis (base64), aj pre verejný zdieľací odkaz.
CREATE OR REPLACE FUNCTION diary._export_json(p_project uuid, p_from date, p_to date, p_signed_only boolean, p_photos boolean)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT jsonb_build_object(
    'project', (SELECT jsonb_build_object('project_number', p.project_number, 'name', p.name, 'site_address', p.site_address,
                                          'client_name', p.client_name, 'organization_name', o.name, 'organization_ico', o.ico,
                                          'logo', (SELECT encode(l.image, 'base64') FROM core.organization_logos l WHERE l.organization_id = o.id))
                FROM projects.projects p JOIN core.organizations o ON o.id = p.organization_id WHERE p.id = p_project),
    'date_from', p_from, 'date_to', p_to, 'signed_only', p_signed_only,
    'entries', coalesce((
      SELECT jsonb_agg(jsonb_build_object(
        'id', e.id, 'entry_date', e.entry_date, 'weather', e.weather, 'temperature_min', e.temperature_min::text,
        'temperature_max', e.temperature_max::text, 'workers_count', e.workers_count, 'work_description', e.work_description,
        'materials', e.materials, 'machinery', e.machinery, 'inspections', e.inspections, 'events', e.events,
        'status', e.status, 'signed_at', e.signed_at,
        'signed_by_name', (SELECT coalesce(nullif(btrim(u.full_name), ''), 'Používateľ') FROM core.users u WHERE u.id = e.signed_by),
        'author_name', (SELECT coalesce(nullif(btrim(u.full_name), ''), 'Používateľ') FROM core.users u WHERE u.id = e.created_by),
        'signature', (SELECT encode(s.image, 'base64') FROM diary.signatures s WHERE s.entry_id = e.id),
        'addenda', coalesce((SELECT jsonb_agg(jsonb_build_object('text', a.text, 'created_at', a.created_at,
                                   'author_name', (SELECT coalesce(nullif(btrim(u.full_name), ''), 'Používateľ') FROM core.users u WHERE u.id = a.created_by))
                                   ORDER BY a.created_at) FROM diary.addenda a WHERE a.entry_id = e.id), '[]'::jsonb),
        'photos', CASE WHEN p_photos THEN coalesce((SELECT jsonb_agg(jsonb_build_object('storage_key', ph.storage_key,
                                   'mime_type', ph.mime_type, 'caption', ph.caption,
                                   'after_signing', e.signed_at IS NOT NULL AND ph.created_at > e.signed_at)
                                   ORDER BY ph.created_at)
                                 FROM diary.photos ph WHERE ph.entry_id = e.id AND ph.status = 'ready'), '[]'::jsonb)
                       ELSE '[]'::jsonb END)
        ORDER BY e.entry_date)
      FROM diary.entries e
      WHERE e.project_id = p_project AND (p_from IS NULL OR e.entry_date >= p_from) AND (p_to IS NULL OR e.entry_date <= p_to)
        AND (NOT p_signed_only OR e.status = 'signed')), '[]'::jsonb))
$$;

-- ---------------------------------------------------------------------
-- Pečiatka firmy
-- ---------------------------------------------------------------------
CREATE TABLE core.organization_stamps (
  organization_id uuid PRIMARY KEY REFERENCES core.organizations (id) ON DELETE CASCADE,
  image bytea NOT NULL CHECK (octet_length(image) BETWEEN 8 AND 400000 AND substring(image FROM 1 FOR 8) = '\x89504e470d0a1a0a'::bytea),
  updated_at timestamptz NOT NULL DEFAULT now(),
  updated_by uuid DEFAULT auth.uid() REFERENCES core.users (id) ON DELETE SET NULL
);
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON core.organization_stamps FOR EACH ROW EXECUTE FUNCTION core.audit_image_row();
ALTER TABLE core.organization_stamps ENABLE ROW LEVEL SECURITY;
CREATE POLICY org_stamp_select ON core.organization_stamps FOR SELECT USING (
  core.has_permission(organization_id, 'org.settings.manage')
  OR core.has_permission(organization_id, 'invoice.approve.all')
  OR core.has_permission(organization_id, 'invoice.approve.assigned'));
CREATE POLICY org_stamp_insert ON core.organization_stamps FOR INSERT
  WITH CHECK (core.has_permission(organization_id, 'org.settings.manage'));
CREATE POLICY org_stamp_update ON core.organization_stamps FOR UPDATE
  USING (core.has_permission(organization_id, 'org.settings.manage'))
  WITH CHECK (core.has_permission(organization_id, 'org.settings.manage'));
CREATE POLICY org_stamp_delete ON core.organization_stamps FOR DELETE
  USING (core.has_permission(organization_id, 'org.settings.manage'));
REVOKE ALL ON core.organization_stamps FROM anon, authenticated;
GRANT SELECT, DELETE, INSERT (organization_id, image), UPDATE (image, updated_at, updated_by) ON core.organization_stamps TO authenticated;

-- ---------------------------------------------------------------------
-- Pečiatka a podpis na vydanej faktúre
-- ---------------------------------------------------------------------
-- Adresa odberateľa patrí medzi povinné údaje faktúry v PDF.
ALTER TABLE finance.invoices ADD COLUMN partner_address text
  CHECK (partner_address IS NULL OR length(btrim(partner_address)) BETWEEN 3 AND 300);
GRANT INSERT (partner_address), UPDATE (partner_address) ON finance.invoices TO authenticated;

CREATE TABLE finance.invoice_marks (
  invoice_id uuid PRIMARY KEY,
  organization_id uuid NOT NULL,
  signature bytea CHECK (octet_length(signature) BETWEEN 8 AND 200000 AND substring(signature FROM 1 FOR 8) = '\x89504e470d0a1a0a'::bytea),
  stamp bytea,
  supplier jsonb NOT NULL,   -- údaje firmy v čase podpisu, aby sa podpísaná faktúra neskôr nezmenila
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL REFERENCES core.users (id),
  FOREIGN KEY (organization_id, invoice_id) REFERENCES finance.invoices (organization_id, id) ON DELETE RESTRICT,
  CHECK (signature IS NOT NULL OR stamp IS NOT NULL)
);
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON finance.invoice_marks FOR EACH ROW EXECUTE FUNCTION core.audit_image_row();
ALTER TABLE finance.invoice_marks ENABLE ROW LEVEL SECURITY;
CREATE POLICY marks_select ON finance.invoice_marks FOR SELECT USING (
  EXISTS (SELECT 1 FROM finance.invoices i WHERE i.id = invoice_id AND core.has_project_permission(i.project_id, 'invoice.read')));
REVOKE ALL ON finance.invoice_marks FROM anon, authenticated;
GRANT SELECT ON finance.invoice_marks TO authenticated;

-- Faktúra, ktorú smie volajúci opečiatkovať a podpísať (zamkne riadok faktúry).
CREATE OR REPLACE FUNCTION finance._markable(p_id uuid) RETURNS finance.invoices
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE inv finance.invoices;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  SELECT * INTO inv FROM finance.invoices WHERE id = p_id FOR UPDATE;
  IF inv.id IS NULL OR NOT core.has_project_permission(inv.project_id, 'invoice.read') THEN
    RAISE EXCEPTION 'Faktúra neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  IF NOT core.has_project_permission(inv.project_id, 'invoice.approve') THEN
    RAISE EXCEPTION 'Na podpis a pečiatku faktúr tejto stavby nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
  IF inv.direction <> 'issued' OR inv.status <> 'approved' THEN
    RAISE EXCEPTION 'Pečiatku a podpis je možné meniť iba na vystavenej vydanej faktúre.' USING ERRCODE = 'P0409';
  END IF;
  RETURN inv;
END $$;

CREATE OR REPLACE FUNCTION finance.mark_invoice(p_id uuid, p_signature bytea, p_use_stamp boolean) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE inv finance.invoices := finance._markable(p_id); v_stamp bytea;
BEGIN
  IF EXISTS (SELECT 1 FROM finance.invoice_marks WHERE invoice_id = p_id) THEN
    RAISE EXCEPTION 'Faktúra už má pečiatku alebo podpis. Najprv ich odstráňte.' USING ERRCODE = 'P0409';
  END IF;
  IF p_use_stamp THEN
    SELECT image INTO v_stamp FROM core.organization_stamps WHERE organization_id = inv.organization_id;
    IF v_stamp IS NULL THEN
      RAISE EXCEPTION 'Firma nemá nahratú pečiatku. Nahrá ju správca v Nastaveniach firmy.' USING ERRCODE = 'P0422';
    END IF;
  END IF;
  IF p_signature IS NULL AND v_stamp IS NULL THEN
    RAISE EXCEPTION 'Podpíšte sa alebo vyberte pečiatku.' USING ERRCODE = 'P0422';
  END IF;
  INSERT INTO finance.invoice_marks (invoice_id, organization_id, signature, stamp, supplier, created_by)
  SELECT inv.id, inv.organization_id, p_signature, v_stamp,
         jsonb_build_object('name', o.name, 'ico', o.ico, 'dic', o.dic, 'ic_dph', o.ic_dph, 'street', o.street, 'city', o.city,
                            'postal_code', o.postal_code, 'email', o.email::text, 'phone', o.phone,
                            'bank_iban', o.bank_iban, 'bank_swift', o.bank_swift),
         auth.uid()
  FROM core.organizations o WHERE o.id = inv.organization_id;
END $$;

CREATE OR REPLACE FUNCTION finance.unmark_invoice(p_id uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  PERFORM finance._markable(p_id);
  DELETE FROM finance.invoice_marks WHERE invoice_id = p_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Faktúra nemá pečiatku ani podpis.' USING ERRCODE = 'P0404';
  END IF;
END $$;
REVOKE ALL ON FUNCTION finance._markable(uuid), finance.mark_invoice(uuid, bytea, boolean), finance.unmark_invoice(uuid)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION finance.mark_invoice(uuid, bytea, boolean), finance.unmark_invoice(uuid) TO authenticated;

INSERT INTO core.schema_version (version) VALUES ('20261219003600') ON CONFLICT DO NOTHING;
