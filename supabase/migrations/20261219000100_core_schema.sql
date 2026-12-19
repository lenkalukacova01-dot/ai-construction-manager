-- =====================================================================
-- AI Construction Manager – jadro: organizácie, používatelia, roly,
-- oprávnenia, priradenia k projektom, pozvánky, audit a bezpečnostné udalosti.
-- Cieľová platforma: Supabase (PostgreSQL 15+). Schéma auth je Supabase.
-- =====================================================================

CREATE SCHEMA IF NOT EXISTS extensions;
CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA extensions;
CREATE EXTENSION IF NOT EXISTS citext WITH SCHEMA extensions;

CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS projects;

-- ---------------------------------------------------------------------
-- Typy
-- ---------------------------------------------------------------------
CREATE TYPE core.record_status AS ENUM ('active', 'archived', 'deleted');
CREATE TYPE core.membership_status AS ENUM ('active', 'suspended', 'removed');
CREATE TYPE core.invitation_status AS ENUM ('pending', 'accepted', 'revoked', 'expired');
CREATE TYPE core.override_effect AS ENUM ('grant', 'deny');
CREATE TYPE projects.project_status AS ENUM (
  'preparation',      -- Príprava
  'offer',            -- Ponuka
  'approved',         -- Schválený
  'contracted',       -- Zmluvne potvrdený
  'ready',            -- Pripravený na realizáciu
  'in_progress',      -- Realizácia
  'suspended',        -- Pozastavený
  'handover',         -- Odovzdávanie
  'completed',        -- Dokončený
  'warranty_claim',   -- Reklamácia
  'archived'          -- Archivovaný
);

-- ---------------------------------------------------------------------
-- Spoločné triggery
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION core.touch_row() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  NEW.updated_at := now();
  NEW.updated_by := auth.uid();
  NEW.version := OLD.version + 1;
  -- Tieto stĺpce sa nesmú meniť po vytvorení.
  NEW.id := OLD.id;
  NEW.created_at := OLD.created_at;
  NEW.created_by := OLD.created_by;
  IF to_jsonb(OLD) ? 'organization_id' THEN
    IF (to_jsonb(NEW) ->> 'organization_id') IS DISTINCT FROM (to_jsonb(OLD) ->> 'organization_id') THEN
      RAISE EXCEPTION 'Záznam nemožno presunúť do inej organizácie.' USING ERRCODE = 'P0403';
    END IF;
  END IF;
  RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION core.stamp_creator() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  NEW.created_by := coalesce(auth.uid(), NEW.created_by);
  NEW.updated_by := NEW.created_by;
  NEW.created_at := now();
  NEW.updated_at := now();
  NEW.version := 1;
  RETURN NEW;
END $$;

-- ---------------------------------------------------------------------
-- Používatelia (globálna identita, 1:1 s auth.users)
-- ---------------------------------------------------------------------
CREATE TABLE core.users (
  id uuid PRIMARY KEY REFERENCES auth.users (id) ON DELETE CASCADE,
  email extensions.citext NOT NULL UNIQUE,
  full_name text NOT NULL DEFAULT '' CHECK (length(full_name) <= 200),
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE core.user_profiles (
  user_id uuid PRIMARY KEY REFERENCES core.users (id) ON DELETE CASCADE,
  phone text CHECK (phone IS NULL OR phone ~ '^\+?[0-9 ]{6,20}$'),
  avatar_path text,
  locale text NOT NULL DEFAULT 'sk' CHECK (locale IN ('sk', 'cs', 'pl', 'de', 'en')),
  timezone text NOT NULL DEFAULT 'Europe/Bratislava',
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- Nový účet v Supabase Auth automaticky vytvorí core.users a profil.
CREATE OR REPLACE FUNCTION core.handle_new_auth_user() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  INSERT INTO core.users (id, email, full_name)
  VALUES (NEW.id, NEW.email, coalesce(NEW.raw_user_meta_data ->> 'full_name', NEW.raw_user_meta_data ->> 'name', ''))
  ON CONFLICT (id) DO NOTHING;
  INSERT INTO core.user_profiles (user_id) VALUES (NEW.id) ON CONFLICT (user_id) DO NOTHING;
  RETURN NEW;
END $$;

CREATE TRIGGER on_auth_user_created
  AFTER INSERT ON auth.users
  FOR EACH ROW EXECUTE FUNCTION core.handle_new_auth_user();

-- ---------------------------------------------------------------------
-- Organizácie
-- ---------------------------------------------------------------------
CREATE TABLE core.organizations (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 200),
  ico text NOT NULL CHECK (ico ~ '^[0-9]{8}$'),
  dic text CHECK (dic IS NULL OR dic ~ '^[0-9]{10}$'),
  ic_dph text CHECK (ic_dph IS NULL OR ic_dph ~ '^[A-Z]{2}[0-9A-Z]{2,12}$'),
  street text,
  city text,
  postal_code text CHECK (postal_code IS NULL OR postal_code ~ '^[0-9]{3} ?[0-9]{2}$'),
  country char(2) NOT NULL DEFAULT 'SK' CHECK (country ~ '^[A-Z]{2}$'),
  contact_person text,
  email extensions.citext CHECK (email IS NULL OR email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
  phone text CHECK (phone IS NULL OR phone ~ '^\+?[0-9 ]{6,20}$'),
  logo_path text,
  bank_iban text CHECK (bank_iban IS NULL OR bank_iban ~ '^[A-Z]{2}[0-9]{2}[A-Z0-9]{10,30}$'),
  bank_swift text CHECK (bank_swift IS NULL OR bank_swift ~ '^[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?$'),
  billing_details jsonb NOT NULL DEFAULT '{}'::jsonb,
  responsible_persons jsonb NOT NULL DEFAULT '[]'::jsonb,
  record_status core.record_status NOT NULL DEFAULT 'active',
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id)
);
-- Jedno IČO = jedna aktívna organizácia v systéme.
CREATE UNIQUE INDEX organizations_ico_active_uq ON core.organizations (ico) WHERE record_status <> 'deleted';

CREATE TABLE core.organization_settings (
  organization_id uuid PRIMARY KEY REFERENCES core.organizations (id) ON DELETE CASCADE,
  default_currency char(3) NOT NULL DEFAULT 'EUR' CHECK (default_currency ~ '^[A-Z]{3}$'),
  default_locale text NOT NULL DEFAULT 'sk' CHECK (default_locale IN ('sk', 'cs', 'pl', 'de', 'en')),
  timezone text NOT NULL DEFAULT 'Europe/Bratislava',
  mfa_required_for_all boolean NOT NULL DEFAULT false,
  audit_document_views boolean NOT NULL DEFAULT false,
  settings jsonb NOT NULL DEFAULT '{}'::jsonb,
  updated_at timestamptz NOT NULL DEFAULT now(),
  updated_by uuid REFERENCES core.users (id)
);

-- ---------------------------------------------------------------------
-- Roly a oprávnenia
-- ---------------------------------------------------------------------
CREATE TABLE core.permissions (
  code text PRIMARY KEY CHECK (code ~ '^[a-z_]+(\.[a-z_]+){1,3}$'),
  module text NOT NULL,
  description text NOT NULL,
  is_sensitive boolean NOT NULL DEFAULT false
);

CREATE TABLE core.roles (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid REFERENCES core.organizations (id) ON DELETE CASCADE, -- NULL = systémová rola
  code text NOT NULL CHECK (code ~ '^[a-z_]{2,50}$'),
  name text NOT NULL,
  description text NOT NULL DEFAULT '',
  is_system boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK ((is_system AND organization_id IS NULL) OR (NOT is_system AND organization_id IS NOT NULL))
);
CREATE UNIQUE INDEX roles_system_code_uq ON core.roles (code) WHERE organization_id IS NULL;
CREATE UNIQUE INDEX roles_org_code_uq ON core.roles (organization_id, code) WHERE organization_id IS NOT NULL;

CREATE TABLE core.role_permissions (
  role_id uuid NOT NULL REFERENCES core.roles (id) ON DELETE CASCADE,
  permission_code text NOT NULL REFERENCES core.permissions (code) ON DELETE RESTRICT,
  PRIMARY KEY (role_id, permission_code)
);

CREATE TABLE core.user_roles (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES core.users (id) ON DELETE RESTRICT,
  role_id uuid NOT NULL REFERENCES core.roles (id) ON DELETE RESTRICT,
  status core.membership_status NOT NULL DEFAULT 'active',
  status_reason text,
  record_status core.record_status NOT NULL DEFAULT 'active',
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  UNIQUE (organization_id, user_id, role_id)
);
CREATE INDEX user_roles_user_idx ON core.user_roles (user_id) WHERE status = 'active';

CREATE TABLE core.user_permission_overrides (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES core.users (id) ON DELETE RESTRICT,
  permission_code text NOT NULL REFERENCES core.permissions (code) ON DELETE RESTRICT,
  project_id uuid,  -- NULL = celá organizácia
  effect core.override_effect NOT NULL,
  valid_until timestamptz,
  reason text NOT NULL CHECK (length(btrim(reason)) >= 3),
  record_status core.record_status NOT NULL DEFAULT 'active',
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id)
);
CREATE INDEX upo_lookup_idx ON core.user_permission_overrides (organization_id, user_id, permission_code);

-- ---------------------------------------------------------------------
-- Projekty (základ potrebný pre priradenia a RLS; detail v module projects)
-- ---------------------------------------------------------------------
CREATE TABLE projects.projects (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE RESTRICT,
  project_number text NOT NULL CHECK (length(btrim(project_number)) BETWEEN 1 AND 50),
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 300),
  client_name text,
  investor_name text,
  site_address text,
  gps_lat numeric(9,6) CHECK (gps_lat IS NULL OR gps_lat BETWEEN -90 AND 90),
  gps_lng numeric(9,6) CHECK (gps_lng IS NULL OR gps_lng BETWEEN -180 AND 180),
  building_type text,
  contract_value numeric(18,2) CHECK (contract_value IS NULL OR contract_value >= 0),
  currency char(3) NOT NULL DEFAULT 'EUR' CHECK (currency ~ '^[A-Z]{3}$'),
  start_date date,
  end_date date,
  project_manager_id uuid REFERENCES core.users (id),
  site_manager_id uuid REFERENCES core.users (id),
  foreman_id uuid REFERENCES core.users (id),
  status projects.project_status NOT NULL DEFAULT 'preparation',
  description text,
  record_status core.record_status NOT NULL DEFAULT 'active',
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  UNIQUE (organization_id, project_number),
  UNIQUE (organization_id, id),
  CHECK (end_date IS NULL OR start_date IS NULL OR end_date >= start_date)
);
CREATE INDEX projects_org_status_idx ON projects.projects (organization_id, status);

CREATE TABLE projects.project_status_history (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  old_status projects.project_status,
  new_status projects.project_status NOT NULL,
  changed_by uuid REFERENCES core.users (id),
  changed_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE CASCADE
);

ALTER TABLE core.user_permission_overrides
  ADD CONSTRAINT upo_project_fk FOREIGN KEY (organization_id, project_id)
  REFERENCES projects.projects (organization_id, id) ON DELETE CASCADE;

CREATE TABLE core.user_project_assignments (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  user_id uuid NOT NULL REFERENCES core.users (id) ON DELETE RESTRICT,
  project_id uuid NOT NULL,
  project_role text NOT NULL DEFAULT 'member' CHECK (project_role ~ '^[a-z_]{2,50}$'),
  valid_from date,
  valid_until date,
  record_status core.record_status NOT NULL DEFAULT 'active',
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE CASCADE,
  UNIQUE (project_id, user_id, project_role),
  CHECK (valid_until IS NULL OR valid_from IS NULL OR valid_until >= valid_from)
);
CREATE INDEX upa_user_idx ON core.user_project_assignments (user_id, project_id) WHERE record_status = 'active';

-- ---------------------------------------------------------------------
-- Pozvánky
-- ---------------------------------------------------------------------
CREATE TABLE core.invitations (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  email extensions.citext NOT NULL CHECK (email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
  role_id uuid NOT NULL REFERENCES core.roles (id) ON DELETE RESTRICT,
  project_ids uuid[] NOT NULL DEFAULT '{}',
  token_hash text NOT NULL UNIQUE,
  status core.invitation_status NOT NULL DEFAULT 'pending',
  expires_at timestamptz NOT NULL DEFAULT now() + interval '7 days',
  accepted_at timestamptz,
  accepted_by uuid REFERENCES core.users (id),
  record_status core.record_status NOT NULL DEFAULT 'active',
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id)
);
CREATE UNIQUE INDEX invitations_pending_uq ON core.invitations (organization_id, email) WHERE status = 'pending';

-- ---------------------------------------------------------------------
-- Audit a bezpečnostné udalosti (append-only)
-- ---------------------------------------------------------------------
CREATE TABLE core.audit_logs (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  organization_id uuid,
  table_schema text NOT NULL,
  table_name text NOT NULL,
  record_id text,
  action text NOT NULL CHECK (action IN ('INSERT', 'UPDATE', 'DELETE', 'APPROVE', 'EXPORT', 'VIEW', 'PERMISSION')),
  old_values jsonb,
  new_values jsonb,
  actor_user_id uuid,
  request_id text,
  client_ip text,
  user_agent text,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_logs_org_time_idx ON core.audit_logs (organization_id, created_at DESC);
CREATE INDEX audit_logs_record_idx ON core.audit_logs (table_name, record_id);

CREATE TABLE core.security_events (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  organization_id uuid,
  user_id uuid,
  event_type text NOT NULL CHECK (event_type ~ '^[a-z_]{3,50}$'),
  details jsonb NOT NULL DEFAULT '{}'::jsonb,
  client_ip text,
  user_agent text,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX security_events_user_idx ON core.security_events (user_id, created_at DESC);

-- ---------------------------------------------------------------------
-- Triggery pre časové pečiatky
-- ---------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['core.organizations', 'core.user_roles', 'core.user_permission_overrides',
                           'core.user_project_assignments', 'core.invitations', 'projects.projects'] LOOP
    EXECUTE format('CREATE TRIGGER stamp_creator BEFORE INSERT ON %s FOR EACH ROW EXECUTE FUNCTION core.stamp_creator()', t);
    EXECUTE format('CREATE TRIGGER touch_row BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
  END LOOP;
END $$;

CREATE OR REPLACE FUNCTION core.touch_simple() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN NEW.updated_at := now(); RETURN NEW; END $$;
CREATE TRIGGER touch_simple BEFORE UPDATE ON core.users FOR EACH ROW EXECUTE FUNCTION core.touch_simple();
CREATE TRIGGER touch_simple BEFORE UPDATE ON core.user_profiles FOR EACH ROW EXECUTE FUNCTION core.touch_simple();
CREATE TRIGGER touch_simple BEFORE UPDATE ON core.organization_settings FOR EACH ROW EXECUTE FUNCTION core.touch_simple();
