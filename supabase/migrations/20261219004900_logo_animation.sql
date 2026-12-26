-- =====================================================================
-- Animácia loga firmy pri načítaní (zoom-out, bounce, žiadna). Iba pridáva stĺpec.
-- Riadok smie podľa existujúcej RLS meniť iba oprávnenie org.settings.manage danej firmy.
-- =====================================================================
ALTER TABLE core.organization_logos
  ADD COLUMN animation text NOT NULL DEFAULT 'zoom-out'
  CHECK (animation IN ('zoom-out', 'bounce', 'none'));
GRANT UPDATE (animation) ON core.organization_logos TO authenticated;

INSERT INTO core.schema_version (version) VALUES ('20261219004900') ON CONFLICT DO NOTHING;
