-- =====================================================================
-- Etapa 30: verzia schémy databázy – pri presune na iný server (Supabase vo vlastnej réžii, Oracle Cloud …)
-- kontrola nasadenia (/api/health/ready) overí, že sú použité všetky migrácie, ktoré aplikácia očakáva.
-- Každá ďalšia migrácia na konci pridá riadok so svojou verziou.
-- =====================================================================
CREATE TABLE IF NOT EXISTS core.schema_version (
  version text PRIMARY KEY CHECK (version ~ '^[0-9]{14}$'),
  applied_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE core.schema_version ENABLE ROW LEVEL SECURITY;
GRANT SELECT ON core.schema_version TO service_role;
INSERT INTO core.schema_version (version) VALUES ('20261219002900') ON CONFLICT DO NOTHING;
