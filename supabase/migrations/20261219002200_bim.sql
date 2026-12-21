-- =====================================================================
-- Etapa 23: BIM / IFC model
--  * z nahratej verzie dokumentu (IFC) sa prečítajú prvky, podlažia, typy, materiály a množstvá uložené v modeli (Qto)
--  * prvky možno prepojiť s položkami rozpočtu (5D) a s činnosťami harmonogramu (4D)
--  * model aj prvky sú odvodené údaje, nemenia sa; rozpočet ani harmonogram sa prepojením nikdy nemenia
--  * množstvá sa nedopočítavajú – ak ich model nemá, výkaz to uvedie
-- =====================================================================
CREATE SCHEMA IF NOT EXISTS bim;
GRANT USAGE ON SCHEMA bim TO authenticated, service_role;

CREATE TABLE bim.models (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  document_id uuid NOT NULL,
  version_id uuid NOT NULL UNIQUE REFERENCES documents.document_versions (id) ON DELETE CASCADE,
  version_no integer NOT NULL CHECK (version_no > 0),
  ifc_schema text NOT NULL CHECK (ifc_schema ~ '^IFC[0-9A-Z_]{1,20}$'),
  ifc_project text CHECK (ifc_project IS NULL OR length(ifc_project) <= 200),
  storeys jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(storeys) = 'array' AND length(storeys::text) <= 100000),
  element_count integer NOT NULL CHECK (element_count BETWEEN 0 AND 50000),
  truncated boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id, document_id)
    REFERENCES documents.documents (organization_id, project_id, id) ON DELETE CASCADE,
  UNIQUE (project_id, id)
);
CREATE INDEX models_document_idx ON bim.models (document_id, version_no DESC);
CREATE TRIGGER audit_row AFTER INSERT OR DELETE ON bim.models FOR EACH ROW EXECUTE FUNCTION core.audit_row();

CREATE TABLE bim.elements (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  model_id uuid NOT NULL,
  global_id text NOT NULL CHECK (global_id ~ '^[0-9A-Za-z_$]{22}$'),
  ifc_class text NOT NULL CHECK (ifc_class ~ '^Ifc[A-Za-z0-9]{1,60}$'),
  name text CHECK (name IS NULL OR length(name) <= 200),
  type_name text CHECK (type_name IS NULL OR length(type_name) <= 200),
  storey text CHECK (storey IS NULL OR length(storey) <= 120),
  material text CHECK (material IS NULL OR length(material) <= 300),
  length_m numeric(18, 4) CHECK (length_m IS NULL OR length_m >= 0),
  area_m2 numeric(18, 4) CHECK (area_m2 IS NULL OR area_m2 >= 0),
  volume_m3 numeric(18, 4) CHECK (volume_m3 IS NULL OR volume_m3 >= 0),
  quantities jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(quantities) = 'object' AND length(quantities::text) <= 4000),
  FOREIGN KEY (project_id, model_id) REFERENCES bim.models (project_id, id) ON DELETE CASCADE,
  UNIQUE (model_id, global_id),
  UNIQUE (project_id, model_id, id)
);
CREATE INDEX elements_filter_idx ON bim.elements (model_id, storey, ifc_class);

CREATE TABLE bim.element_links (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  model_id uuid NOT NULL,
  element_id uuid NOT NULL,
  budget_item_id uuid REFERENCES budgets.budget_items (id) ON DELETE CASCADE,
  activity_id uuid REFERENCES schedule.activities (id) ON DELETE CASCADE,
  basis text CHECK (basis IS NULL OR basis IN ('length', 'area', 'volume', 'count')),
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL REFERENCES core.users (id),
  FOREIGN KEY (project_id, model_id, element_id) REFERENCES bim.elements (project_id, model_id, id) ON DELETE CASCADE,
  CHECK ((budget_item_id IS NULL) <> (activity_id IS NULL)),
  CHECK ((budget_item_id IS NULL) = (basis IS NULL))
);
CREATE UNIQUE INDEX element_links_budget_uq ON bim.element_links (element_id, budget_item_id) WHERE budget_item_id IS NOT NULL;
CREATE UNIQUE INDEX element_links_activity_uq ON bim.element_links (element_id, activity_id) WHERE activity_id IS NOT NULL;
CREATE INDEX element_links_model_idx ON bim.element_links (model_id);
CREATE TRIGGER audit_row AFTER INSERT OR DELETE ON bim.element_links FOR EACH ROW EXECUTE FUNCTION core.audit_row();

-- Integrita: model patrí k nahratej verzii dokumentu tej istej stavby.
CREATE OR REPLACE FUNCTION bim.guard_model() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v record;
BEGIN
  SELECT * INTO v FROM documents.document_versions dv WHERE dv.id = NEW.version_id;
  IF v IS NULL OR v.project_id <> NEW.project_id OR v.organization_id <> NEW.organization_id OR v.document_id <> NEW.document_id THEN
    RAISE EXCEPTION 'Verzia dokumentu nepatrí k tejto stavbe.' USING ERRCODE = 'P0422';
  END IF;
  IF v.status <> 'ready' THEN
    RAISE EXCEPTION 'Verzia dokumentu ešte nie je nahratá.' USING ERRCODE = 'P0409';
  END IF;
  NEW.version_no := v.version_no;
  NEW.created_by := auth.uid();
  NEW.created_at := now();
  RETURN NEW;
END $$;
CREATE TRIGGER guard BEFORE INSERT ON bim.models FOR EACH ROW EXECUTE FUNCTION bim.guard_model();

-- Prepojenie: položka rozpočtu / činnosť musí byť z tej istej stavby a používateľ ju musí smieť vidieť
-- (kontrola cudzieho kľúča obchádza RLS, preto sa oprávnenie overuje tu).
CREATE OR REPLACE FUNCTION bim.guard_link() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NEW.budget_item_id IS NOT NULL THEN
    IF NOT EXISTS (SELECT 1 FROM budgets.budget_items b WHERE b.id = NEW.budget_item_id AND b.project_id = NEW.project_id)
       OR NOT core.has_project_permission(NEW.project_id, 'budget.read') THEN
      RAISE EXCEPTION 'Položka rozpočtu neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404';
    END IF;
  END IF;
  IF NEW.activity_id IS NOT NULL THEN
    IF NOT EXISTS (SELECT 1 FROM schedule.activities a WHERE a.id = NEW.activity_id AND a.project_id = NEW.project_id)
       OR NOT core.has_project_permission(NEW.project_id, 'schedule.read') THEN
      RAISE EXCEPTION 'Činnosť harmonogramu neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404';
    END IF;
  END IF;
  NEW.created_by := auth.uid();
  NEW.created_at := now();
  RETURN NEW;
END $$;
CREATE TRIGGER guard BEFORE INSERT ON bim.element_links FOR EACH ROW EXECUTE FUNCTION bim.guard_link();

ALTER TABLE bim.models ENABLE ROW LEVEL SECURITY;
ALTER TABLE bim.elements ENABLE ROW LEVEL SECURITY;
ALTER TABLE bim.element_links ENABLE ROW LEVEL SECURITY;
-- Vidí, kto vidí dokumenty stavby; spracovať model a prepájať smie, kto smie dokumenty zapisovať.
CREATE POLICY models_select ON bim.models FOR SELECT USING (core.has_project_permission(project_id, 'document.read'));
CREATE POLICY models_insert ON bim.models FOR INSERT WITH CHECK (core.has_project_permission(project_id, 'document.write'));
CREATE POLICY models_delete ON bim.models FOR DELETE USING (core.has_project_permission(project_id, 'document.write'));
CREATE POLICY elements_select ON bim.elements FOR SELECT USING (core.has_project_permission(project_id, 'document.read'));
-- Prvky vkladá iba ten, kto model práve spracoval (najviac 10 minút po vytvorení modelu).
CREATE POLICY elements_insert ON bim.elements FOR INSERT WITH CHECK (
  EXISTS (SELECT 1 FROM bim.models m WHERE m.id = model_id AND m.project_id = elements.project_id
            AND m.organization_id = elements.organization_id AND m.created_by = auth.uid()
            AND m.created_at > now() - interval '10 minutes'));
CREATE POLICY links_select ON bim.element_links FOR SELECT USING (core.has_project_permission(project_id, 'document.read'));
CREATE POLICY links_insert ON bim.element_links FOR INSERT WITH CHECK (core.has_project_permission(project_id, 'document.write'));
CREATE POLICY links_delete ON bim.element_links FOR DELETE USING (core.has_project_permission(project_id, 'document.write'));
GRANT SELECT, INSERT, DELETE ON bim.models TO authenticated;
GRANT SELECT, INSERT ON bim.elements TO authenticated;
GRANT SELECT, INSERT, DELETE ON bim.element_links TO authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA bim FROM PUBLIC, anon;
