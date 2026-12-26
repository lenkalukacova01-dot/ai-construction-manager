-- =====================================================================
-- Logo firmy na dochádzkovom paneli. Iba pridáva jednu funkciu na čítanie: spárovaný tablet dostane logo vlastnej firmy.
-- Obrázok sa posiela iba vtedy, keď ho tablet ešte nemá (p_known = značka verzie, ktorú má uloženú).
-- =====================================================================
CREATE OR REPLACE FUNCTION attendance.panel_logo(p_token_hash text, p_known text DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE d attendance.devices := attendance._device(p_token_hash);
BEGIN
  RETURN coalesce((
    SELECT jsonb_build_object('version', o.logo_path, 'animation', l.animation,
             'image', CASE WHEN o.logo_path IS DISTINCT FROM p_known THEN replace(encode(l.image, 'base64'), E'\n', '') END)
    FROM core.organizations o JOIN core.organization_logos l ON l.organization_id = o.id
    WHERE o.id = d.organization_id AND o.logo_path IS NOT NULL), jsonb_build_object('version', NULL));
END $$;
REVOKE ALL ON FUNCTION attendance.panel_logo(text, text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION attendance.panel_logo(text, text) TO service_role;

INSERT INTO core.schema_version (version) VALUES ('20261219005000') ON CONFLICT DO NOTHING;
