-- =====================================================================
-- Etapa 32: nové hodnoty výčtov pre vozový park a rozšírený sklad.
-- Samostatná migrácia: novú hodnotu výčtu nemožno použiť v tej istej transakcii, v ktorej vznikla.
-- =====================================================================
ALTER TYPE controlling.cost_source ADD VALUE IF NOT EXISTS 'fleet';
ALTER TYPE stock.movement_kind ADD VALUE IF NOT EXISTS 'transfer';
ALTER TYPE stock.movement_kind ADD VALUE IF NOT EXISTS 'return';
ALTER TYPE stock.movement_kind ADD VALUE IF NOT EXISTS 'writeoff';
ALTER TYPE stock.movement_kind ADD VALUE IF NOT EXISTS 'complaint';
INSERT INTO core.schema_version (version) VALUES ('20261219003200') ON CONFLICT DO NOTHING;
