-- =====================================================================
-- Etapa 32: vozový park a mechanizácia – vozidlá, GPS zariadenia, jazdy, palivo, servis, náklady.
--
--  * vozidlo aj stroj je jeden záznam (fleet.vehicles); vodič a zodpovedná osoba sú existujúci zamestnanci,
--    projekt je existujúca stavba – žiadne duplicitné evidencie,
--  * GPS údaje prijíma iba fleet.ingest() po overení tokenu zariadenia/brány; tabuľka polôh nie je priamo čitateľná,
--    každé zobrazenie polohy ide cez funkciu, ktorá ho zapíše do auditu,
--  * sledovanie je vypnuté, kým firma nepotvrdí účel a informovanie pracovníkov; mimo prevádzkového času sa poloha neukladá,
--  * náklad vozidla (fleet.costs) sa rozdeľuje na stavby (fleet.cost_allocations) a tie vytvárajú náklad stavby (zdroj 'fleet'),
--  * upozornenia opisujú vozidlo a údaj, nikdy neoznačujú konkrétneho pracovníka.
-- =====================================================================
CREATE SCHEMA fleet;

-- ---------------------------------------------------------------------
-- Oprávnenia a rola správcu vozového parku
-- ---------------------------------------------------------------------
INSERT INTO core.permissions (code, module, description, is_sensitive) VALUES
  ('fleet.read.all',               'fleet', 'Vidieť všetky vozidlá a stroje', false),
  ('fleet.read.assigned',          'fleet', 'Vidieť vozidlá a stroje na pridelených stavbách', false),
  ('fleet.own',                    'fleet', 'Vlastné pridelené vozidlo: jazdy, tankovanie, hlásenie poruchy', false),
  ('fleet.manage',                 'fleet', 'Spravovať vozidlá, servis, palivo a GPS zariadenia', false),
  ('fleet.location.read.all',      'fleet', 'Vidieť polohu a jazdy všetkých vozidiel', true),
  ('fleet.location.read.assigned', 'fleet', 'Vidieť polohu a jazdy vozidiel na pridelených stavbách', true),
  ('fleet.costs.read.all',         'fleet', 'Vidieť náklady celého vozového parku', true),
  ('fleet.costs.read.assigned',    'fleet', 'Vidieť náklady vozidiel na pridelených stavbách', true),
  ('fleet.settings.manage',        'fleet', 'Meniť pravidlá GPS sledovania a uchovávania (GDPR)', true);

INSERT INTO core.roles (code, name, description, is_system)
VALUES ('fleet_manager', 'Správca vozového parku', 'Vozidlá, mechanizácia, servis, palivo a GPS zariadenia', true);

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, p.code FROM core.roles r CROSS JOIN core.permissions p
WHERE r.code = 'owner' AND r.organization_id IS NULL ON CONFLICT DO NOTHING;

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, x.code FROM core.roles r JOIN (VALUES
  ('fleet_manager', 'fleet.read.all'), ('fleet_manager', 'fleet.manage'), ('fleet_manager', 'fleet.location.read.all'),
  ('fleet_manager', 'fleet.costs.read.all'), ('fleet_manager', 'fleet.own'), ('fleet_manager', 'project.read.all'),
  ('fleet_manager', 'employees.read'), ('fleet_manager', 'attendance.read.own'), ('fleet_manager', 'attendance.write.own'),
  ('project_manager', 'fleet.read.assigned'), ('project_manager', 'fleet.location.read.assigned'),
  ('project_manager', 'fleet.costs.read.assigned'), ('project_manager', 'fleet.own'),
  ('site_manager', 'fleet.read.assigned'), ('site_manager', 'fleet.location.read.assigned'),
  ('site_manager', 'fleet.costs.read.assigned'), ('site_manager', 'fleet.own'),
  ('foreman', 'fleet.read.assigned'), ('foreman', 'fleet.own'),
  ('warehouse', 'fleet.own'), ('employee', 'fleet.own'),
  ('accountant', 'fleet.read.all'), ('accountant', 'fleet.costs.read.all')
) AS x (role_code, code) ON x.role_code = r.code AND r.organization_id IS NULL ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- Tabuľky
-- ---------------------------------------------------------------------
CREATE TABLE fleet.settings (
  id uuid NOT NULL UNIQUE DEFAULT extensions.gen_random_uuid(),
  organization_id uuid PRIMARY KEY REFERENCES core.organizations (id) ON DELETE CASCADE,
  tracking_enabled boolean NOT NULL DEFAULT false,
  purpose text CHECK (purpose IS NULL OR length(purpose) <= 2000),
  legal_basis text CHECK (legal_basis IS NULL OR length(legal_basis) <= 1000),
  workers_informed_on date,
  notice_version integer NOT NULL DEFAULT 1,
  timezone text NOT NULL DEFAULT 'Europe/Bratislava' CHECK (timezone ~ '^[A-Za-z_]+(/[A-Za-z_]+)?$'),
  work_days smallint[] NOT NULL DEFAULT '{1,2,3,4,5}' CHECK (work_days <@ '{1,2,3,4,5,6,7}'::smallint[] AND cardinality(work_days) > 0),
  work_from time NOT NULL DEFAULT '05:00',
  work_to time NOT NULL DEFAULT '20:00',
  retention_days integer NOT NULL DEFAULT 90 CHECK (retention_days BETWEEN 1 AND 365),
  trip_location_days integer NOT NULL DEFAULT 365 CHECK (trip_location_days BETWEEN 1 AND 1095),
  offline_minutes integer NOT NULL DEFAULT 30 CHECK (offline_minutes BETWEEN 2 AND 1440),
  trip_gap_minutes integer NOT NULL DEFAULT 5 CHECK (trip_gap_minutes BETWEEN 1 AND 120),
  min_trip_km numeric(6,2) NOT NULL DEFAULT 0.30 CHECK (min_trip_km BETWEEN 0 AND 50),
  km_tolerance_pct numeric(5,2) NOT NULL DEFAULT 10 CHECK (km_tolerance_pct BETWEEN 1 AND 100),
  consumption_tolerance_pct numeric(5,2) NOT NULL DEFAULT 20 CHECK (consumption_tolerance_pct BETWEEN 1 AND 200),
  fuel_drop_liters numeric(7,2) NOT NULL DEFAULT 10 CHECK (fuel_drop_liters BETWEEN 1 AND 1000),
  warn_days integer NOT NULL DEFAULT 30 CHECK (warn_days BETWEEN 1 AND 180),
  warn_km integer NOT NULL DEFAULT 1000 CHECK (warn_km BETWEEN 1 AND 20000),
  warn_hours integer NOT NULL DEFAULT 25 CHECK (warn_hours BETWEEN 1 AND 1000),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  CHECK (work_to > work_from),
  -- Sledovanie sa nedá zapnúť bez účelu, právneho základu a dátumu informovania pracovníkov.
  CHECK (NOT tracking_enabled OR (length(btrim(purpose)) >= 10 AND length(btrim(legal_basis)) >= 5 AND workers_informed_on IS NOT NULL))
);

CREATE TABLE fleet.vehicles (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE RESTRICT,
  code text NOT NULL CHECK (code ~ '^[A-Za-z0-9][A-Za-z0-9._/-]{0,29}$'),
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 200),
  category text NOT NULL CHECK (category IN ('car', 'van', 'truck', 'machine', 'forklift', 'excavator', 'trailer', 'rented')),
  manufacturer text CHECK (length(manufacturer) <= 100),
  model text CHECK (length(model) <= 100),
  year integer CHECK (year BETWEEN 1950 AND 2100),
  plate text CHECK (plate ~ '^[A-Z0-9 -]{2,15}$'),
  serial_number text CHECK (length(serial_number) <= 100),
  vin text CHECK (vin ~ '^[A-HJ-NPR-Z0-9]{5,17}$'),
  fuel_type text NOT NULL DEFAULT 'diesel' CHECK (fuel_type IN ('diesel', 'petrol', 'lpg', 'cng', 'electric', 'hybrid', 'none')),
  tank_liters numeric(7,2) CHECK (tank_liters > 0),
  avg_consumption_km numeric(6,2) CHECK (avg_consumption_km > 0),
  avg_consumption_hour numeric(6,2) CHECK (avg_consumption_hour > 0),
  odometer_km numeric(12,1) NOT NULL DEFAULT 0 CHECK (odometer_km >= 0),
  engine_hours numeric(12,1) NOT NULL DEFAULT 0 CHECK (engine_hours >= 0),
  ownership text NOT NULL DEFAULT 'own' CHECK (ownership IN ('own', 'leasing', 'rental')),
  responsible_employee_id uuid,
  driver_employee_id uuid,
  project_id uuid,
  location_text text CHECK (length(location_text) <= 300),
  tech_state text NOT NULL DEFAULT 'ok' CHECK (tech_state IN ('ok', 'needs_service', 'broken', 'out_of_service')),
  purchase_price numeric(14,2) CHECK (purchase_price >= 0),
  purchase_date date,
  currency char(3) NOT NULL DEFAULT 'EUR' CHECK (currency ~ '^[A-Z]{3}$'),
  note text CHECK (length(note) <= 2000),
  tracking_enabled boolean NOT NULL DEFAULT true,
  -- Iba pre stroje bez súkromného používania (ochrana majetku): poloha sa ukladá aj mimo prevádzkového času.
  track_outside_hours boolean NOT NULL DEFAULT false,
  is_active boolean NOT NULL DEFAULT true,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  UNIQUE (organization_id, id),
  CHECK (NOT track_outside_hours OR category IN ('machine', 'forklift', 'excavator', 'trailer', 'rented')),
  FOREIGN KEY (organization_id, responsible_employee_id) REFERENCES workforce.employees (organization_id, id),
  FOREIGN KEY (organization_id, driver_employee_id) REFERENCES workforce.employees (organization_id, id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id)
);
CREATE UNIQUE INDEX vehicles_code_uq ON fleet.vehicles (organization_id, lower(code));
CREATE UNIQUE INDEX vehicles_plate_uq ON fleet.vehicles (organization_id, replace(replace(plate, ' ', ''), '-', '')) WHERE plate IS NOT NULL AND is_active;
CREATE UNIQUE INDEX vehicles_vin_uq ON fleet.vehicles (organization_id, vin) WHERE vin IS NOT NULL;
CREATE INDEX vehicles_project_idx ON fleet.vehicles (project_id) WHERE project_id IS NOT NULL;
CREATE INDEX vehicles_driver_idx ON fleet.vehicles (driver_employee_id) WHERE driver_employee_id IS NOT NULL;

-- História pridelení (stavba + vodič v čase); jazdy a náklady sa priraďujú podľa nej.
CREATE TABLE fleet.assignments (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  vehicle_id uuid NOT NULL,
  project_id uuid,
  driver_employee_id uuid,
  valid_from timestamptz NOT NULL,
  valid_to timestamptz CHECK (valid_to IS NULL OR valid_to >= valid_from),
  note text CHECK (length(note) <= 500),
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, vehicle_id) REFERENCES fleet.vehicles (organization_id, id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id),
  FOREIGN KEY (organization_id, driver_employee_id) REFERENCES workforce.employees (organization_id, id)
);
CREATE UNIQUE INDEX assignments_open_uq ON fleet.assignments (vehicle_id) WHERE valid_to IS NULL;
CREATE INDEX assignments_vehicle_idx ON fleet.assignments (vehicle_id, valid_from DESC);

-- Brána = jedno prepojenie pre viac zariadení (telematický portál, Traccar, MQTT/TCP most).
CREATE TABLE fleet.gateways (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 100),
  kind text NOT NULL DEFAULT 'webhook' CHECK (kind IN ('webhook', 'api', 'traccar', 'mqtt', 'tcp')),
  token_hash text NOT NULL UNIQUE,
  token_hint text NOT NULL,
  is_active boolean NOT NULL DEFAULT true,
  last_seen_at timestamptz,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id)
);

CREATE TABLE fleet.devices (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE RESTRICT,
  external_id text NOT NULL CHECK (external_id ~ '^[A-Za-z0-9._:-]{3,64}$'),
  name text CHECK (length(name) <= 100),
  vehicle_id uuid,
  fuel_source text NOT NULL DEFAULT 'gps' CHECK (fuel_source IN ('gps', 'can', 'obd', 'external', 'api')),
  token_hash text UNIQUE,
  token_hint text,
  is_active boolean NOT NULL DEFAULT true,
  last_seen_at timestamptz,
  last_recorded_at timestamptz,
  accepted_count bigint NOT NULL DEFAULT 0,
  duplicate_count bigint NOT NULL DEFAULT 0,
  rejected_count bigint NOT NULL DEFAULT 0,
  suppressed_count bigint NOT NULL DEFAULT 0,
  offline_alerted_at timestamptz,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, vehicle_id) REFERENCES fleet.vehicles (organization_id, id)
);
CREATE UNIQUE INDEX devices_external_uq ON fleet.devices (organization_id, lower(external_id));
CREATE UNIQUE INDEX devices_vehicle_uq ON fleet.devices (organization_id, vehicle_id) WHERE vehicle_id IS NOT NULL AND is_active;

CREATE TABLE fleet.gps_positions (
  id bigserial PRIMARY KEY,
  organization_id uuid NOT NULL,
  vehicle_id uuid NOT NULL REFERENCES fleet.vehicles (id) ON DELETE CASCADE,
  device_id uuid NOT NULL REFERENCES fleet.devices (id) ON DELETE CASCADE,
  recorded_at timestamptz NOT NULL,
  received_at timestamptz NOT NULL DEFAULT now(),
  lat double precision NOT NULL CHECK (lat BETWEEN -90 AND 90),
  lng double precision NOT NULL CHECK (lng BETWEEN -180 AND 180),
  speed_kmh real NOT NULL DEFAULT 0 CHECK (speed_kmh BETWEEN 0 AND 300),
  heading real CHECK (heading BETWEEN 0 AND 360),
  ignition boolean,
  moving boolean,
  odometer_km numeric(12,3),
  engine_hours numeric(12,2),
  fuel_liters numeric(7,2),
  UNIQUE (device_id, recorded_at)
);
CREATE INDEX gps_positions_vehicle_idx ON fleet.gps_positions (vehicle_id, recorded_at);
CREATE INDEX gps_positions_retention_idx ON fleet.gps_positions (organization_id, recorded_at);

-- Odmietnuté správy bez polohy (iba dôvod), aby správca videl chybné zariadenie.
CREATE TABLE fleet.gps_rejections (
  id bigserial PRIMARY KEY,
  organization_id uuid NOT NULL,
  device_id uuid REFERENCES fleet.devices (id) ON DELETE CASCADE,
  external_id text,
  reason text NOT NULL,
  recorded_at timestamptz,
  received_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX gps_rejections_idx ON fleet.gps_rejections (organization_id, received_at DESC);

-- Posledný známy stav vozidla (jeden riadok na vozidlo).
CREATE TABLE fleet.vehicle_status (
  vehicle_id uuid PRIMARY KEY REFERENCES fleet.vehicles (id) ON DELETE CASCADE,
  organization_id uuid NOT NULL,
  recorded_at timestamptz,
  lat double precision, lng double precision, speed_kmh real, heading real, ignition boolean, moving boolean,
  fuel_liters numeric(7,2), fuel_at timestamptz,
  suppressed_at timestamptz
);

CREATE TABLE fleet.fuel_readings (
  id bigserial PRIMARY KEY,
  organization_id uuid NOT NULL,
  vehicle_id uuid NOT NULL REFERENCES fleet.vehicles (id) ON DELETE CASCADE,
  recorded_at timestamptz NOT NULL,
  liters numeric(7,2) NOT NULL CHECK (liters >= 0),
  source text NOT NULL,
  odometer_km numeric(12,3),
  UNIQUE (vehicle_id, recorded_at)
);

CREATE TABLE fleet.trips (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  vehicle_id uuid NOT NULL,
  source text NOT NULL DEFAULT 'gps' CHECK (source IN ('gps', 'manual')),
  status text NOT NULL DEFAULT 'closed' CHECK (status IN ('open', 'closed', 'cancelled')),
  started_at timestamptz NOT NULL,
  ended_at timestamptz NOT NULL,
  start_lat double precision, start_lng double precision, end_lat double precision, end_lng double precision,
  start_place text CHECK (length(start_place) <= 300),
  end_place text CHECK (length(end_place) <= 300),
  gps_km numeric(10,2) CHECK (gps_km >= 0),
  max_speed_kmh numeric(6,1),
  avg_speed_kmh numeric(6,1),
  odometer_start numeric(12,1), odometer_end numeric(12,1),
  reported_km numeric(10,2) CHECK (reported_km >= 0),
  corrected_km numeric(10,2) CHECK (corrected_km >= 0),
  signal_gap boolean NOT NULL DEFAULT false,
  driver_employee_id uuid,
  project_id uuid,
  purpose text CHECK (length(purpose) <= 500),
  is_private boolean NOT NULL DEFAULT false,
  edited boolean NOT NULL DEFAULT false,
  distance_km numeric(10,2) GENERATED ALWAYS AS (round(coalesce(corrected_km, gps_km, odometer_end - odometer_start, reported_km, 0), 2)) STORED,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  UNIQUE (organization_id, id),
  CHECK (ended_at >= started_at),
  CHECK (odometer_end IS NULL OR odometer_start IS NULL OR odometer_end >= odometer_start),
  FOREIGN KEY (organization_id, vehicle_id) REFERENCES fleet.vehicles (organization_id, id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id),
  FOREIGN KEY (organization_id, driver_employee_id) REFERENCES workforce.employees (organization_id, id)
);
CREATE INDEX trips_vehicle_idx ON fleet.trips (vehicle_id, started_at DESC);
CREATE INDEX trips_org_idx ON fleet.trips (organization_id, started_at DESC);
CREATE INDEX trips_project_idx ON fleet.trips (project_id, started_at DESC) WHERE project_id IS NOT NULL;
CREATE UNIQUE INDEX trips_open_uq ON fleet.trips (vehicle_id) WHERE status = 'open';

CREATE TABLE fleet.trip_corrections (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  trip_id uuid NOT NULL REFERENCES fleet.trips (id) ON DELETE CASCADE,
  reason text NOT NULL CHECK (length(btrim(reason)) >= 3),
  changes jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id)
);
CREATE INDEX trip_corrections_idx ON fleet.trip_corrections (trip_id, created_at);

-- Denný súhrn prevádzky; ostáva aj po vymazaní polôh.
CREATE TABLE fleet.daily_stats (
  vehicle_id uuid NOT NULL REFERENCES fleet.vehicles (id) ON DELETE CASCADE,
  organization_id uuid NOT NULL,
  day date NOT NULL,
  km numeric(10,2) NOT NULL DEFAULT 0,
  drive_seconds integer NOT NULL DEFAULT 0,
  idle_seconds integer NOT NULL DEFAULT 0,
  engine_hours numeric(8,2),
  PRIMARY KEY (vehicle_id, day)
);

-- Práca stroja na stavbe (motohodiny). Nevytvára náklad – slúži na vyťaženie a rozdelenie nákladov.
CREATE TABLE fleet.work_logs (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  vehicle_id uuid NOT NULL,
  project_id uuid NOT NULL,
  work_date date NOT NULL CHECK (work_date BETWEEN DATE '2000-01-01' AND DATE '2100-12-31'),
  hours numeric(6,2) NOT NULL CHECK (hours > 0 AND hours <= 24),
  idle_hours numeric(6,2) NOT NULL DEFAULT 0 CHECK (idle_hours >= 0 AND idle_hours <= 24),
  operator_employee_id uuid,
  description text CHECK (length(description) <= 500),
  record_status core.record_status NOT NULL DEFAULT 'active',
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  CHECK (hours + idle_hours <= 24),
  FOREIGN KEY (organization_id, vehicle_id) REFERENCES fleet.vehicles (organization_id, id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id),
  FOREIGN KEY (organization_id, operator_employee_id) REFERENCES workforce.employees (organization_id, id)
);
CREATE INDEX work_logs_idx ON fleet.work_logs (vehicle_id, work_date DESC);
CREATE INDEX work_logs_project_idx ON fleet.work_logs (project_id, work_date DESC);

CREATE TABLE fleet.fuel_records (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  vehicle_id uuid NOT NULL,
  driver_employee_id uuid,
  project_id uuid,
  fueled_at timestamptz NOT NULL,
  station text CHECK (length(station) <= 200),
  fuel_type text NOT NULL,
  liters numeric(8,2) NOT NULL CHECK (liters > 0 AND liters <= 5000),
  price_per_liter numeric(10,4) NOT NULL CHECK (price_per_liter >= 0),
  total_net numeric(12,2) NOT NULL CHECK (total_net >= 0),
  odometer_km numeric(12,1) CHECK (odometer_km >= 0),
  engine_hours numeric(12,1) CHECK (engine_hours >= 0),
  full_tank boolean NOT NULL DEFAULT true,
  document_number text CHECK (length(document_number) <= 100),
  -- Doklad je už v prijatej faktúre: do nákladov stavby sa druhýkrát nezapíše.
  on_invoice boolean NOT NULL DEFAULT false,
  source text NOT NULL DEFAULT 'manual' CHECK (source IN ('manual', 'api')),
  client_id uuid,
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'cancelled')),
  cancel_reason text,
  note text CHECK (length(note) <= 1000),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  UNIQUE (organization_id, id),
  UNIQUE (organization_id, client_id),
  FOREIGN KEY (organization_id, vehicle_id) REFERENCES fleet.vehicles (organization_id, id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id),
  FOREIGN KEY (organization_id, driver_employee_id) REFERENCES workforce.employees (organization_id, id)
);
CREATE INDEX fuel_records_idx ON fleet.fuel_records (vehicle_id, fueled_at DESC);

-- Zmeny hladiny zistené zo senzora (nárast = tankovanie, pokles = na overenie).
CREATE TABLE fleet.fuel_events (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  vehicle_id uuid NOT NULL REFERENCES fleet.vehicles (id) ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('rise', 'drop')),
  started_at timestamptz NOT NULL,
  ended_at timestamptz NOT NULL,
  liters numeric(7,2) NOT NULL CHECK (liters > 0),
  level_after numeric(7,2) NOT NULL,
  fuel_record_id uuid REFERENCES fleet.fuel_records (id),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (vehicle_id, kind, started_at)
);

CREATE TABLE fleet.faults (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  vehicle_id uuid NOT NULL,
  title text NOT NULL CHECK (length(btrim(title)) BETWEEN 3 AND 200),
  description text CHECK (length(description) <= 2000),
  severity text NOT NULL DEFAULT 'medium' CHECK (severity IN ('low', 'medium', 'critical')),
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'in_service', 'resolved')),
  resolution text CHECK (length(resolution) <= 2000),
  resolved_at timestamptz,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  UNIQUE (organization_id, id),
  FOREIGN KEY (organization_id, vehicle_id) REFERENCES fleet.vehicles (organization_id, id)
);
CREATE INDEX faults_idx ON fleet.faults (vehicle_id, created_at DESC);

CREATE TABLE fleet.maintenance (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  vehicle_id uuid NOT NULL,
  kind text NOT NULL CHECK (kind IN ('service', 'oil', 'tires', 'repair', 'parts', 'stk', 'ek', 'inspection', 'revision', 'insurance', 'leasing', 'rental', 'other')),
  title text NOT NULL CHECK (length(btrim(title)) BETWEEN 2 AND 200),
  status text NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'done', 'cancelled')),
  due_date date, due_km numeric(12,1) CHECK (due_km >= 0), due_hours numeric(12,1) CHECK (due_hours >= 0),
  interval_months integer CHECK (interval_months BETWEEN 1 AND 120),
  interval_km integer CHECK (interval_km BETWEEN 1 AND 1000000),
  interval_hours integer CHECK (interval_hours BETWEEN 1 AND 100000),
  done_date date, done_km numeric(12,1), done_hours numeric(12,1),
  supplier_name text CHECK (length(supplier_name) <= 300),
  document_number text CHECK (length(document_number) <= 100),
  cost_net numeric(12,2) CHECK (cost_net >= 0),
  on_invoice boolean NOT NULL DEFAULT false,
  project_id uuid,
  fault_id uuid,
  previous_id uuid REFERENCES fleet.maintenance (id),
  note text CHECK (length(note) <= 2000),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  UNIQUE (organization_id, id),
  CHECK (status <> 'planned' OR due_date IS NOT NULL OR due_km IS NOT NULL OR due_hours IS NOT NULL),
  CHECK (status <> 'done' OR done_date IS NOT NULL),
  FOREIGN KEY (organization_id, vehicle_id) REFERENCES fleet.vehicles (organization_id, id),
  FOREIGN KEY (organization_id, fault_id) REFERENCES fleet.faults (organization_id, id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id)
);
CREATE INDEX maintenance_idx ON fleet.maintenance (vehicle_id, status, due_date);

CREATE TABLE fleet.costs (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  vehicle_id uuid NOT NULL,
  kind text NOT NULL CHECK (kind IN ('fuel', 'service', 'repair', 'tires', 'insurance', 'leasing', 'rental', 'toll', 'inspection', 'other')),
  cost_date date NOT NULL CHECK (cost_date BETWEEN DATE '2000-01-01' AND DATE '2100-12-31'),
  amount numeric(14,2) NOT NULL CHECK (amount > 0),
  currency char(3) NOT NULL,
  supplier_name text CHECK (length(supplier_name) <= 300),
  document_number text CHECK (length(document_number) <= 100),
  description text NOT NULL CHECK (length(btrim(description)) BETWEEN 1 AND 500),
  on_invoice boolean NOT NULL DEFAULT false,
  fuel_record_id uuid REFERENCES fleet.fuel_records (id),
  maintenance_id uuid REFERENCES fleet.maintenance (id),
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'cancelled')),
  cancel_reason text,
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  UNIQUE (organization_id, id),
  FOREIGN KEY (organization_id, vehicle_id) REFERENCES fleet.vehicles (organization_id, id)
);
CREATE INDEX costs_idx ON fleet.costs (vehicle_id, cost_date DESC);
CREATE UNIQUE INDEX costs_fuel_uq ON fleet.costs (fuel_record_id) WHERE fuel_record_id IS NOT NULL;
CREATE UNIQUE INDEX costs_maintenance_uq ON fleet.costs (maintenance_id) WHERE maintenance_id IS NOT NULL;

CREATE TABLE fleet.cost_allocations (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  cost_id uuid NOT NULL,
  project_id uuid NOT NULL,
  amount numeric(14,2) NOT NULL CHECK (amount > 0),
  budget_code text CHECK (budget_code ~ '^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$'),
  cost_entry_id uuid REFERENCES controlling.cost_entries (id),
  record_status core.record_status NOT NULL DEFAULT 'active',
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, cost_id) REFERENCES fleet.costs (organization_id, id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id)
);
CREATE UNIQUE INDEX cost_allocations_uq ON fleet.cost_allocations (cost_id, project_id) WHERE record_status = 'active';
CREATE INDEX cost_allocations_project_idx ON fleet.cost_allocations (project_id) WHERE record_status = 'active';
ALTER TABLE controlling.cost_entries ADD COLUMN fleet_allocation_id uuid;

CREATE TABLE fleet.alerts (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  vehicle_id uuid NOT NULL REFERENCES fleet.vehicles (id) ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('km_mismatch', 'high_consumption', 'fuel_drop', 'refuel_mismatch', 'refuel_unusual', 'refuel_unrecorded', 'device_offline')),
  message text NOT NULL,
  trip_id uuid REFERENCES fleet.trips (id) ON DELETE CASCADE,
  fuel_record_id uuid REFERENCES fleet.fuel_records (id) ON DELETE CASCADE,
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved')),
  resolution text CHECK (length(resolution) <= 1000),
  dedup_key text NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now(),
  resolved_at timestamptz,
  resolved_by uuid REFERENCES core.users (id)
);
CREATE INDEX alerts_idx ON fleet.alerts (organization_id, status, created_at DESC);

CREATE TABLE fleet.files (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL,
  vehicle_id uuid NOT NULL,
  kind text NOT NULL CHECK (kind IN ('photo', 'document', 'receipt', 'fault')),
  fuel_record_id uuid REFERENCES fleet.fuel_records (id),
  fault_id uuid REFERENCES fleet.faults (id),
  maintenance_id uuid REFERENCES fleet.maintenance (id),
  title text CHECK (length(title) <= 200),
  storage_key text NOT NULL UNIQUE CHECK (storage_key ~ '^org/[0-9a-f-]{36}/fleet/[0-9a-f-]{36}/[0-9a-f-]{36}$'),
  file_name text NOT NULL CHECK (length(file_name) BETWEEN 1 AND 255),
  mime_type text NOT NULL CHECK (mime_type IN ('application/pdf', 'image/jpeg', 'image/png', 'image/webp', 'image/heic')),
  size_bytes bigint NOT NULL CHECK (size_bytes > 0 AND size_bytes <= 26214400),
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'ready', 'failed')),
  record_status core.record_status NOT NULL DEFAULT 'active',
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, vehicle_id) REFERENCES fleet.vehicles (organization_id, id)
);
CREATE INDEX files_vehicle_idx ON fleet.files (vehicle_id, created_at DESC);

-- Potvrdenie, že vodič bol informovaný o GPS sledovaní (verzia oznámenia).
CREATE TABLE fleet.notice_acks (
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES core.users (id) ON DELETE CASCADE,
  notice_version integer NOT NULL,
  acknowledged_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, user_id, notice_version)
);

-- ---------------------------------------------------------------------
-- Spoločné triggre. Automatické zápisy z GPS (app.fleet_ingest) nezvyšujú verziu a nezapĺňajú audit.
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fleet.flow_on() RETURNS boolean LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT coalesce(current_setting('app.fleet_flow', true), '') = 'on'
$$;
CREATE OR REPLACE FUNCTION fleet.ingesting() RETURNS boolean LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT coalesce(current_setting('app.fleet_ingest', true), '') = 'on'
$$;
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['settings', 'vehicles', 'gateways', 'devices', 'trips', 'work_logs', 'fuel_records', 'faults', 'maintenance', 'costs'] LOOP
    EXECUTE format('CREATE TRIGGER stamp_creator BEFORE INSERT ON fleet.%I FOR EACH ROW EXECUTE FUNCTION core.stamp_creator()', t);
    EXECUTE format('CREATE TRIGGER touch_row BEFORE UPDATE ON fleet.%I FOR EACH ROW WHEN (NOT fleet.ingesting()) EXECUTE FUNCTION core.touch_row()', t);
    EXECUTE format('CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON fleet.%I FOR EACH ROW WHEN (NOT fleet.ingesting()) EXECUTE FUNCTION core.audit_row()', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['assignments', 'cost_allocations', 'files', 'alerts'] LOOP
    EXECUTE format('CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON fleet.%I FOR EACH ROW WHEN (NOT fleet.ingesting()) EXECUTE FUNCTION core.audit_row()', t);
  END LOOP;
END $$;

CREATE OR REPLACE FUNCTION fleet.guard_vehicle() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    NEW.currency := coalesce((SELECT s.default_currency FROM core.organization_settings s WHERE s.organization_id = NEW.organization_id), 'EUR');
    IF NEW.project_id IS NOT NULL OR NEW.driver_employee_id IS NOT NULL THEN
      RAISE EXCEPTION 'Stavbu a vodiča prideľte cez pridelenie vozidla.' USING ERRCODE = 'P0422';
    END IF;
  ELSE
    IF NEW.organization_id <> OLD.organization_id OR NEW.currency <> OLD.currency THEN
      RAISE EXCEPTION 'Firmu ani menu vozidla nie je možné zmeniť.' USING ERRCODE = 'P0422';
    END IF;
    IF NOT fleet.flow_on() AND (NEW.project_id, NEW.driver_employee_id) IS DISTINCT FROM (OLD.project_id, OLD.driver_employee_id) THEN
      RAISE EXCEPTION 'Stavbu a vodiča meňte cez pridelenie vozidla (vedie sa história).' USING ERRCODE = 'P0403';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_vehicle BEFORE INSERT OR UPDATE ON fleet.vehicles FOR EACH ROW EXECUTE FUNCTION fleet.guard_vehicle();

CREATE OR REPLACE FUNCTION controlling.guard_fleet_cost() RETURNS trigger LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF fleet.flow_on() THEN RETURN NEW; END IF;
  IF (TG_OP = 'INSERT' AND (NEW.source = 'fleet' OR NEW.fleet_allocation_id IS NOT NULL))
     OR (TG_OP = 'UPDATE' AND (OLD.source = 'fleet' OR NEW.source = 'fleet' OR NEW.fleet_allocation_id IS DISTINCT FROM OLD.fleet_allocation_id)) THEN
    RAISE EXCEPTION 'Náklady vozidiel sa menia iba v module Vozový park.' USING ERRCODE = 'P0409';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_fleet_cost BEFORE INSERT OR UPDATE ON controlling.cost_entries FOR EACH ROW EXECUTE FUNCTION controlling.guard_fleet_cost();

-- ---------------------------------------------------------------------
-- Prístupové funkcie
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fleet.is_own(p_vehicle uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (SELECT 1 FROM fleet.vehicles v WHERE v.id = p_vehicle AND v.is_active AND core.has_permission(v.organization_id, 'fleet.own')
                 AND (workforce.is_own_employee(v.driver_employee_id) OR workforce.is_own_employee(v.responsible_employee_id)))
$$;
CREATE OR REPLACE FUNCTION fleet.can_read(p_vehicle uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (SELECT 1 FROM fleet.vehicles v WHERE v.id = p_vehicle AND (
    core.has_permission(v.organization_id, 'fleet.read.all')
    OR (v.project_id IS NOT NULL AND core.has_project_permission(v.project_id, 'fleet.read'))))
    OR fleet.is_own(p_vehicle)
$$;
CREATE OR REPLACE FUNCTION fleet.can_locate(p_vehicle uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (SELECT 1 FROM fleet.vehicles v WHERE v.id = p_vehicle AND (
    core.has_permission(v.organization_id, 'fleet.location.read.all')
    OR (v.project_id IS NOT NULL AND core.has_project_permission(v.project_id, 'fleet.location.read'))
    OR (core.has_permission(v.organization_id, 'fleet.own') AND workforce.is_own_employee(v.driver_employee_id))))
$$;
CREATE OR REPLACE FUNCTION fleet.can_cost(p_vehicle uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (SELECT 1 FROM fleet.vehicles v WHERE v.id = p_vehicle AND core.has_permission(v.organization_id, 'fleet.costs.read.all'))
$$;
CREATE OR REPLACE FUNCTION fleet._need(p_org uuid, p_code text) RETURNS void LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF auth.uid() IS NULL THEN RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401'; END IF;
  IF NOT core.has_permission(p_org, p_code) THEN
    RAISE EXCEPTION 'Na túto operáciu vozového parku nemáte oprávnenie.' USING ERRCODE = 'P0403';
  END IF;
END $$;
-- Vozidlo viditeľné pre prihláseného používateľa, inak 404.
CREATE OR REPLACE FUNCTION fleet._vehicle(p_vehicle uuid) RETURNS fleet.vehicles LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE v fleet.vehicles;
BEGIN
  IF auth.uid() IS NULL THEN RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401'; END IF;
  SELECT * INTO v FROM fleet.vehicles WHERE id = p_vehicle;
  IF v.id IS NULL OR NOT fleet.can_read(p_vehicle) THEN
    RAISE EXCEPTION 'Vozidlo neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
  RETURN v;
END $$;
CREATE OR REPLACE FUNCTION fleet._project_ok(p_org uuid, p_project uuid) RETURNS void LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF p_project IS NOT NULL AND NOT EXISTS (SELECT 1 FROM projects.projects p WHERE p.id = p_project AND p.organization_id = p_org
       AND p.record_status = 'active' AND core.has_project_permission(p.id, 'project.read')) THEN
    RAISE EXCEPTION 'Stavba neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404';
  END IF;
END $$;
CREATE OR REPLACE FUNCTION fleet._settings(p_org uuid) RETURNS fleet.settings LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE s fleet.settings;
BEGIN
  SELECT * INTO s FROM fleet.settings WHERE organization_id = p_org;
  IF s.organization_id IS NULL THEN
    INSERT INTO fleet.settings (organization_id) VALUES (p_org) ON CONFLICT DO NOTHING;
    SELECT * INTO s FROM fleet.settings WHERE organization_id = p_org;
  END IF;
  RETURN s;
END $$;
CREATE OR REPLACE FUNCTION fleet.get_settings(p_org uuid) RETURNS fleet.settings LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF NOT core.is_member(p_org) THEN RAISE EXCEPTION 'Nie ste členom tejto firmy.' USING ERRCODE = 'P0403'; END IF;
  RETURN fleet._settings(p_org);
END $$;
CREATE OR REPLACE FUNCTION fleet.log_view(p_org uuid, p_table text, p_record text, p_details jsonb) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = '' AS $$
  INSERT INTO core.audit_logs (organization_id, table_schema, table_name, record_id, action, new_values, actor_user_id, request_id, client_ip, user_agent)
  VALUES (p_org, 'fleet', p_table, p_record, 'VIEW', p_details, auth.uid(), nullif(current_setting('app.request_id', true), ''),
          nullif(current_setting('app.client_ip', true), ''), nullif(current_setting('app.user_agent', true), ''))
$$;
CREATE OR REPLACE FUNCTION fleet._alert(p_vehicle uuid, p_kind text, p_message text, p_dedup text, p_trip uuid DEFAULT NULL, p_fuel uuid DEFAULT NULL)
RETURNS void LANGUAGE sql SET search_path = '' AS $$
  INSERT INTO fleet.alerts (organization_id, vehicle_id, kind, message, trip_id, fuel_record_id, dedup_key)
  SELECT v.organization_id, v.id, p_kind, p_message, p_trip, p_fuel, p_kind || ':' || p_dedup FROM fleet.vehicles v WHERE v.id = p_vehicle
  ON CONFLICT (dedup_key) DO NOTHING
$$;
CREATE OR REPLACE FUNCTION fleet.resolve_alert(p_id uuid, p_note text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE a fleet.alerts;
BEGIN
  SELECT * INTO a FROM fleet.alerts WHERE id = p_id FOR UPDATE;
  IF a.id IS NULL OR NOT core.has_permission(a.organization_id, 'fleet.read.all') THEN
    RAISE EXCEPTION 'Upozornenie neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404'; END IF;
  PERFORM fleet._need(a.organization_id, 'fleet.manage');
  IF length(btrim(coalesce(p_note, ''))) < 3 THEN RAISE EXCEPTION 'Uveďte výsledok preverenia.' USING ERRCODE = 'P0422'; END IF;
  UPDATE fleet.alerts SET status = 'resolved', resolution = btrim(p_note), resolved_at = now(), resolved_by = auth.uid() WHERE id = p_id;
END $$;

-- ---------------------------------------------------------------------
-- Pridelenie vozidla (stavba + vodič) s históriou
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fleet.assign(p_vehicle uuid, p_project uuid, p_driver uuid, p_note text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v fleet.vehicles; v_id uuid; v_user uuid; s fleet.settings;
BEGIN
  v := fleet._vehicle(p_vehicle);
  PERFORM fleet._need(v.organization_id, 'fleet.manage');
  SELECT * INTO v FROM fleet.vehicles WHERE id = p_vehicle FOR UPDATE;
  IF NOT v.is_active THEN RAISE EXCEPTION 'Vyradené vozidlo nie je možné prideliť.' USING ERRCODE = 'P0409'; END IF;
  PERFORM fleet._project_ok(v.organization_id, p_project);
  IF p_driver IS NOT NULL AND NOT EXISTS (SELECT 1 FROM workforce.employees e WHERE e.id = p_driver AND e.organization_id = v.organization_id AND e.is_active) THEN
    RAISE EXCEPTION 'Vodič neexistuje alebo nie je aktívny zamestnanec.' USING ERRCODE = 'P0404';
  END IF;
  IF (v.project_id, v.driver_employee_id) IS NOT DISTINCT FROM (p_project, p_driver) THEN
    RAISE EXCEPTION 'Vozidlo je už takto pridelené.' USING ERRCODE = 'P0409';
  END IF;
  UPDATE fleet.assignments SET valid_to = clock_timestamp() WHERE vehicle_id = p_vehicle AND valid_to IS NULL;
  IF p_project IS NOT NULL OR p_driver IS NOT NULL THEN
    INSERT INTO fleet.assignments (organization_id, vehicle_id, project_id, driver_employee_id, valid_from, note, created_by)
    VALUES (v.organization_id, p_vehicle, p_project, p_driver, clock_timestamp(), nullif(btrim(p_note), ''), auth.uid()) RETURNING id INTO v_id;
  END IF;
  PERFORM set_config('app.fleet_flow', 'on', true);
  UPDATE fleet.vehicles SET project_id = p_project, driver_employee_id = p_driver WHERE id = p_vehicle;
  PERFORM set_config('app.fleet_flow', '', true);
  -- Vodič vozidla s GPS dostane informáciu o sledovaní.
  s := fleet._settings(v.organization_id);
  IF p_driver IS NOT NULL AND p_driver IS DISTINCT FROM v.driver_employee_id THEN
    SELECT e.user_id INTO v_user FROM workforce.employees e WHERE e.id = p_driver;
    IF v_user IS NOT NULL THEN
      PERFORM core.inbox_add(v.organization_id, v_user, 'fleet_assigned', 'Pridelené vozidlo ' || v.name,
        CASE WHEN s.tracking_enabled AND v.tracking_enabled AND EXISTS (SELECT 1 FROM fleet.devices d WHERE d.vehicle_id = v.id AND d.is_active)
             THEN 'Vozidlo má GPS zariadenie. Prečítajte si a potvrďte informáciu o spracúvaní polohy.' ELSE 'Pozrite si svoje vozidlo.' END,
        '/fleet/my', 'fleet_assigned:' || coalesce(v_id::text, p_vehicle::text));
    END IF;
  END IF;
  RETURN v_id;
END $$;

CREATE OR REPLACE FUNCTION fleet.ack_notice(p_org uuid) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  PERFORM fleet._need(p_org, 'fleet.own');
  INSERT INTO fleet.notice_acks (organization_id, user_id, notice_version)
  VALUES (p_org, auth.uid(), (fleet._settings(p_org)).notice_version) ON CONFLICT DO NOTHING;
END $$;

-- Zmena textu oznámenia = nová verzia, vodiči ju potvrdzujú znova.
CREATE OR REPLACE FUNCTION fleet.bump_notice() RETURNS trigger LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF (NEW.purpose, NEW.legal_basis, NEW.retention_days, NEW.trip_location_days, NEW.work_days, NEW.work_from, NEW.work_to)
     IS DISTINCT FROM (OLD.purpose, OLD.legal_basis, OLD.retention_days, OLD.trip_location_days, OLD.work_days, OLD.work_from, OLD.work_to) THEN
    NEW.notice_version := OLD.notice_version + 1;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER bump_notice BEFORE UPDATE ON fleet.settings FOR EACH ROW EXECUTE FUNCTION fleet.bump_notice();

-- ---------------------------------------------------------------------
-- Tokeny zariadení a brán: v databáze iba SHA-256, token sa ukáže raz.
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fleet._new_token(OUT token text, OUT hash text, OUT hint text) LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  token := 'gps_' || encode(extensions.gen_random_bytes(32), 'hex');
  hash := encode(extensions.digest(token, 'sha256'), 'hex');
  hint := right(token, 4);
END $$;
CREATE OR REPLACE FUNCTION fleet.create_gateway(p_org uuid, p_name text, p_kind text) RETURNS TABLE (id uuid, token text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE t record; v_id uuid;
BEGIN
  PERFORM fleet._need(p_org, 'fleet.manage');
  SELECT * INTO t FROM fleet._new_token();
  INSERT INTO fleet.gateways (organization_id, name, kind, token_hash, token_hint) VALUES (p_org, btrim(p_name), p_kind, t.hash, t.hint)
  RETURNING gateways.id INTO v_id;
  RETURN QUERY SELECT v_id, t.token;
END $$;
CREATE OR REPLACE FUNCTION fleet.rotate_device_token(p_device uuid) RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE d fleet.devices; t record;
BEGIN
  SELECT * INTO d FROM fleet.devices WHERE id = p_device;
  IF d.id IS NULL OR NOT core.is_member(d.organization_id) THEN RAISE EXCEPTION 'Zariadenie neexistuje.' USING ERRCODE = 'P0404'; END IF;
  PERFORM fleet._need(d.organization_id, 'fleet.manage');
  SELECT * INTO t FROM fleet._new_token();
  UPDATE fleet.devices SET token_hash = t.hash, token_hint = t.hint WHERE id = p_device;
  RETURN t.token;
END $$;

-- ---------------------------------------------------------------------
-- Vzdialenosť, jazdy, denné súhrny
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fleet.distance_km(lat1 double precision, lng1 double precision, lat2 double precision, lng2 double precision)
RETURNS double precision LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
  SELECT 2 * 6371.0088 * asin(least(1, sqrt(sin(radians(lat2 - lat1) / 2) ^ 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(radians(lng2 - lng1) / 2) ^ 2)))
$$;

-- Uloží jeden zistený úsek: existujúcu prekrývajúcu sa jazdu aktualizuje (úpravy človeka ostanú), inak vloží novú.
CREATE OR REPLACE FUNCTION fleet._save_trip(p_v fleet.vehicles, p_seg jsonb, p_open boolean, p_seen uuid[]) RETURNS uuid
LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE v_id uuid; a fleet.assignments; v_s timestamptz := (p_seg ->> 's')::timestamptz; v_e timestamptz := (p_seg ->> 'e')::timestamptz;
  v_km numeric := round((p_seg ->> 'km')::numeric, 2); v_avg numeric; t fleet.trips; st fleet.settings; v_os numeric; v_oe numeric;
BEGIN
  v_avg := CASE WHEN v_e > v_s THEN round(v_km / (extract(epoch FROM v_e - v_s) / 3600)::numeric, 1) ELSE 0 END;
  v_os := round((p_seg ->> 'os')::numeric, 1); v_oe := round((p_seg ->> 'oe')::numeric, 1);
  IF v_oe < v_os THEN v_os := NULL; v_oe := NULL; END IF;
  SELECT x.id INTO v_id FROM fleet.trips x WHERE x.vehicle_id = p_v.id AND x.source = 'gps' AND x.status <> 'cancelled'
    AND NOT x.id = ANY (p_seen) AND x.started_at <= v_e AND x.ended_at >= v_s ORDER BY x.started_at LIMIT 1;
  IF v_id IS NULL THEN
    SELECT * INTO a FROM fleet.assignments x WHERE x.vehicle_id = p_v.id AND x.valid_from <= v_s AND (x.valid_to IS NULL OR x.valid_to > v_s)
      ORDER BY x.valid_from DESC LIMIT 1;
    INSERT INTO fleet.trips (organization_id, vehicle_id, status, started_at, ended_at, start_lat, start_lng, end_lat, end_lng, gps_km, max_speed_kmh,
                             avg_speed_kmh, odometer_start, odometer_end, signal_gap, driver_employee_id, project_id)
    VALUES (p_v.organization_id, p_v.id, CASE WHEN p_open THEN 'open' ELSE 'closed' END, v_s, v_e, (p_seg ->> 'slat')::float8, (p_seg ->> 'slng')::float8,
            (p_seg ->> 'elat')::float8, (p_seg ->> 'elng')::float8, v_km, round((p_seg ->> 'max')::numeric, 1), v_avg, v_os, v_oe,
            coalesce((p_seg ->> 'gap')::boolean, false), a.driver_employee_id, a.project_id)
    RETURNING id INTO v_id;
  ELSE
    UPDATE fleet.trips SET status = CASE WHEN p_open THEN 'open' ELSE 'closed' END, started_at = v_s, ended_at = v_e,
      start_lat = (p_seg ->> 'slat')::float8, start_lng = (p_seg ->> 'slng')::float8, end_lat = (p_seg ->> 'elat')::float8, end_lng = (p_seg ->> 'elng')::float8,
      gps_km = v_km, max_speed_kmh = round((p_seg ->> 'max')::numeric, 1), avg_speed_kmh = v_avg, odometer_start = v_os, odometer_end = v_oe,
      signal_gap = coalesce((p_seg ->> 'gap')::boolean, false) WHERE id = v_id;
  END IF;
  IF NOT p_open THEN
    SELECT * INTO t FROM fleet.trips WHERE id = v_id;
    PERFORM fleet._check_km(t);
  END IF;
  RETURN v_id;
END $$;

-- Porovnanie km z GPS, tachometra a hlásenia vodiča; výrazný rozdiel = upozornenie na overenie údajov.
CREATE OR REPLACE FUNCTION fleet._check_km(t fleet.trips) RETURNS void LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE st fleet.settings; v_min numeric; v_max numeric; v_odo numeric := t.odometer_end - t.odometer_start; v_name text;
BEGIN
  st := fleet._settings(t.organization_id);
  SELECT min(x), max(x) INTO v_min, v_max FROM unnest(ARRAY[t.gps_km, v_odo, t.reported_km]) x WHERE x IS NOT NULL;
  IF v_max IS NULL OR v_max - v_min < 1 OR (v_max - v_min) * 100 <= v_max * st.km_tolerance_pct THEN RETURN; END IF;
  SELECT code || ' ' || name INTO v_name FROM fleet.vehicles WHERE id = t.vehicle_id;
  PERFORM fleet._alert(t.vehicle_id, 'km_mismatch', format('%s: rozdiel kilometrov jazdy (GPS %s, tachometer %s, hlásené %s km). Overte údaje.', v_name,
    coalesce(t.gps_km::text, '—'), coalesce(v_odo::text, '—'), coalesce(t.reported_km::text, '—')), t.id::text || ':' || coalesce(t.reported_km::text, ''), t.id);
END $$;

-- Uzavrie otvorenú jazdu, po ktorej už neprišiel údaj (vypnuté zariadenie, strata signálu).
CREATE OR REPLACE FUNCTION fleet._close_stale(p_vehicle uuid, p_before timestamptz) RETURNS void LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE t fleet.trips;
BEGIN
  FOR t IN UPDATE fleet.trips SET status = 'closed' WHERE vehicle_id = p_vehicle AND status = 'open' AND ended_at < p_before RETURNING * LOOP
    PERFORM fleet._check_km(t);
  END LOOP;
END $$;

-- Prepočíta jazdy od zadaného času. Jazda = súvislý pohyb; končí státím dlhším ako trip_gap_minutes alebo výpadkom signálu.
CREATE OR REPLACE FUNCTION fleet.detect_trips(p_vehicle uuid, p_from timestamptz) RETURNS integer
LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE
  v fleet.vehicles; st fleet.settings; p fleet.gps_positions; prev fleet.gps_positions; v_from timestamptz := p_from; v_x timestamptz; seg jsonb; v_gap interval; v_off interval;
  seen uuid[] := '{}'; n integer := 0; d double precision; v_drive boolean; v_last_drive timestamptz; v_to timestamptz; has_prev boolean := false;
BEGIN
  SELECT * INTO v FROM fleet.vehicles WHERE id = p_vehicle;
  st := fleet._settings(v.organization_id);
  v_gap := make_interval(mins => st.trip_gap_minutes); v_off := make_interval(mins => st.offline_minutes);
  PERFORM fleet._close_stale(p_vehicle, p_from - v_off);
  -- Začiatok posunieme na začiatok jazdy, do ktorej údaj môže patriť.
  LOOP
    SELECT min(started_at) INTO v_x FROM fleet.trips WHERE vehicle_id = p_vehicle AND source = 'gps' AND status <> 'cancelled'
      AND started_at < v_from AND ended_at >= v_from - v_off;
    EXIT WHEN v_x IS NULL OR v_x >= v_from;
    v_from := v_x;
  END LOOP;
  SELECT max(recorded_at) INTO v_x FROM fleet.gps_positions WHERE vehicle_id = p_vehicle AND recorded_at < v_from;
  IF v_x >= v_from - v_gap THEN v_from := v_x; END IF;
  FOR p IN SELECT * FROM fleet.gps_positions WHERE vehicle_id = p_vehicle AND recorded_at >= v_from ORDER BY recorded_at LOOP
    d := CASE WHEN has_prev THEN fleet.distance_km(prev.lat, prev.lng, p.lat, p.lng) ELSE 0 END;
    v_drive := p.speed_kmh > 3 OR (p.moving IS TRUE AND p.speed_kmh > 0) OR (has_prev AND d > 0.1 AND p.recorded_at - prev.recorded_at <= v_off);
    -- Dlhšie státie alebo výpadok signálu: jazda skončila pri poslednom pohybe. Zriedkavé body počas súvislej jazdy ju nedelia.
    IF seg IS NOT NULL AND (p.recorded_at - prev.recorded_at > v_off
         OR (p.recorded_at - v_last_drive >= v_gap AND NOT (v_drive AND prev.recorded_at = v_last_drive))) THEN
      IF (seg ->> 'km')::numeric >= st.min_trip_km THEN
        -- Výpadok uprostred jazdy (posledný bod bol ešte v pohybe) sa označí.
        seen := seen || fleet._save_trip(v, CASE WHEN p.recorded_at - prev.recorded_at > v_off AND prev.speed_kmh > 3 THEN seg || '{"gap": true}' ELSE seg END, false, seen);
        n := n + 1;
      END IF;
      seg := NULL;
    END IF;
    IF v_drive THEN
      IF seg IS NULL THEN
        IF has_prev AND p.recorded_at - prev.recorded_at <= v_gap THEN
          seg := jsonb_build_object('s', prev.recorded_at, 'slat', prev.lat, 'slng', prev.lng, 'km', 0, 'max', 0, 'os', prev.odometer_km);
        ELSE
          seg := jsonb_build_object('s', p.recorded_at, 'slat', p.lat, 'slng', p.lng, 'km', 0, 'max', 0, 'os', p.odometer_km);
          d := 0;
        END IF;
      END IF;
      v_last_drive := p.recorded_at;
    END IF;
    IF seg IS NOT NULL THEN
      seg := seg || jsonb_build_object('km', (seg ->> 'km')::float8 + CASE WHEN d >= 0.015 THEN d ELSE 0 END,
                                       'max', greatest((seg ->> 'max')::float8, p.speed_kmh));
      IF v_drive OR NOT seg ? 'e' OR (d < 0.1 AND prev.recorded_at = v_last_drive) THEN
        seg := seg || jsonb_build_object('e', p.recorded_at, 'elat', p.lat, 'elng', p.lng, 'oe', coalesce(p.odometer_km, (seg ->> 'oe')::numeric));
      END IF;
    END IF;
    prev := p; has_prev := true;
  END LOOP;
  IF seg IS NOT NULL AND (seg ->> 'km')::numeric >= st.min_trip_km THEN
    seen := seen || fleet._save_trip(v, seg, now() - prev.recorded_at < v_off, seen);
    n := n + 1;
  END IF;
  -- Úseky, ktoré po prepočte zanikli a nikto ich neupravil.
  SELECT max(recorded_at) INTO v_to FROM fleet.gps_positions WHERE vehicle_id = p_vehicle;
  DELETE FROM fleet.trips t WHERE t.vehicle_id = p_vehicle AND t.source = 'gps' AND NOT t.edited AND NOT t.id = ANY (seen)
    AND t.started_at >= v_from AND t.started_at <= v_to;
  RETURN n;
END $$;

CREATE OR REPLACE FUNCTION fleet._daily(p_vehicle uuid, p_day date, p_tz text) RETURNS void LANGUAGE sql SET search_path = '' AS $$
  INSERT INTO fleet.daily_stats (vehicle_id, organization_id, day, km, drive_seconds, idle_seconds, engine_hours)
  SELECT p_vehicle, v.organization_id, p_day, coalesce(round(sum(x.d) FILTER (WHERE x.d >= 0.015)::numeric, 2), 0),
         coalesce(sum(x.sec) FILTER (WHERE x.drive), 0)::int, coalesce(sum(x.sec) FILTER (WHERE NOT x.drive AND x.ign), 0)::int,
         nullif(greatest(max(x.engine_hours) - min(x.engine_hours), 0), 0)
  FROM fleet.vehicles v, (
    SELECT p.engine_hours, coalesce(lag(p.ignition) OVER w, false) AS ign, p.speed_kmh > 3 AS drive,
           CASE WHEN p.recorded_at - lag(p.recorded_at) OVER w <= interval '30 minutes' THEN extract(epoch FROM p.recorded_at - lag(p.recorded_at) OVER w) ELSE 0 END AS sec,
           fleet.distance_km(lag(p.lat) OVER w, lag(p.lng) OVER w, p.lat, p.lng) AS d
    FROM fleet.gps_positions p WHERE p.vehicle_id = p_vehicle
      AND p.recorded_at >= p_day::timestamp AT TIME ZONE p_tz AND p.recorded_at < (p_day + 1)::timestamp AT TIME ZONE p_tz
    WINDOW w AS (ORDER BY p.recorded_at)) x
  WHERE v.id = p_vehicle GROUP BY v.organization_id
  ON CONFLICT (vehicle_id, day) DO UPDATE SET km = EXCLUDED.km, drive_seconds = EXCLUDED.drive_seconds, idle_seconds = EXCLUDED.idle_seconds,
    engine_hours = EXCLUDED.engine_hours
$$;

-- ---------------------------------------------------------------------
-- Palivo zo senzora
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fleet._fuel_reading(v fleet.vehicles, st fleet.settings, p_at timestamptz, p_liters numeric, p_source text, p_odo numeric)
RETURNS void LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE l fleet.fuel_readings; v_diff numeric; e fleet.fuel_events; r fleet.fuel_records;
BEGIN
  IF p_liters < 0 OR p_liters > coalesce(v.tank_liters * 1.1, 5000) THEN RETURN; END IF;
  SELECT * INTO l FROM fleet.fuel_readings WHERE vehicle_id = v.id AND recorded_at < p_at ORDER BY recorded_at DESC LIMIT 1;
  INSERT INTO fleet.fuel_readings (organization_id, vehicle_id, recorded_at, liters, source, odometer_km)
  VALUES (v.organization_id, v.id, p_at, p_liters, p_source, p_odo) ON CONFLICT DO NOTHING;
  IF NOT FOUND OR l.id IS NULL OR p_at - l.recorded_at > interval '12 hours'
     OR EXISTS (SELECT 1 FROM fleet.fuel_readings WHERE vehicle_id = v.id AND recorded_at > p_at) THEN RETURN; END IF;
  v_diff := p_liters - l.liters;
  IF v_diff >= greatest(5, coalesce(v.tank_liters, 0) * 0.05) THEN
    SELECT * INTO e FROM fleet.fuel_events WHERE vehicle_id = v.id AND kind = 'rise' AND ended_at >= p_at - interval '20 minutes' ORDER BY ended_at DESC LIMIT 1;
    IF e.id IS NOT NULL THEN
      UPDATE fleet.fuel_events SET ended_at = p_at, liters = liters + v_diff, level_after = p_liters WHERE id = e.id;
    ELSE
      INSERT INTO fleet.fuel_events (organization_id, vehicle_id, kind, started_at, ended_at, liters, level_after)
      VALUES (v.organization_id, v.id, 'rise', l.recorded_at, p_at, v_diff, p_liters) RETURNING * INTO e;
    END IF;
    SELECT * INTO r FROM fleet.fuel_records f WHERE f.vehicle_id = v.id AND f.status = 'active' AND f.fueled_at BETWEEN e.started_at - interval '3 hours' AND p_at + interval '3 hours'
      AND NOT EXISTS (SELECT 1 FROM fleet.fuel_events x WHERE x.fuel_record_id = f.id) ORDER BY abs(extract(epoch FROM f.fueled_at - p_at)) LIMIT 1;
    IF r.id IS NOT NULL THEN UPDATE fleet.fuel_events SET fuel_record_id = r.id WHERE id = e.id; END IF;
  ELSIF v_diff <= -st.fuel_drop_liters AND (p_odo IS NULL OR l.odometer_km IS NULL OR
        -v_diff > (p_odo - l.odometer_km) * coalesce(v.avg_consumption_km, 30) / 100 * 2 + extract(epoch FROM p_at - l.recorded_at) / 3600 * coalesce(v.avg_consumption_hour, 5) + st.fuel_drop_liters) THEN
    INSERT INTO fleet.fuel_events (organization_id, vehicle_id, kind, started_at, ended_at, liters, level_after)
    VALUES (v.organization_id, v.id, 'drop', l.recorded_at, p_at, -v_diff, p_liters) ON CONFLICT DO NOTHING;
    PERFORM fleet._alert(v.id, 'fuel_drop', format('%s %s: hladina paliva klesla o %s l za krátky čas. Môže ísť o chybu senzora, únik alebo odber – overte.', v.code, v.name, -v_diff),
      v.id || ':' || p_at);
  END IF;
END $$;

-- ---------------------------------------------------------------------
-- Príjem GPS údajov
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fleet._store(p_device uuid, p_points jsonb, p_csv boolean) RETURNS jsonb
LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE
  d fleet.devices; v fleet.vehicles; st fleet.settings; x jsonb; v_at timestamptz; v_lat float8; v_lng float8; v_speed float8; v_reason text;
  n_ok integer := 0; n_dup integer := 0; n_bad integer := 0; n_sup integer := 0; v_min timestamptz; v_local timestamp; v_days date[] := '{}'; v_day date;
  v_fuel numeric; v_odo numeric; v_eh numeric; v_head float8; v_last timestamptz; v_ign boolean; v_mov boolean;
BEGIN
  SELECT * INTO d FROM fleet.devices WHERE id = p_device FOR UPDATE;
  st := fleet._settings(d.organization_id);
  IF d.vehicle_id IS NOT NULL THEN SELECT * INTO v FROM fleet.vehicles WHERE id = d.vehicle_id; END IF;
  PERFORM set_config('app.fleet_ingest', 'on', true);
  FOR x IN SELECT value FROM jsonb_array_elements(p_points) ORDER BY value ->> 'recorded_at' LOOP
    v_reason := NULL; v_at := NULL;
    BEGIN
      v_at := (x ->> 'recorded_at')::timestamptz; v_lat := (x ->> 'lat')::float8; v_lng := (x ->> 'lng')::float8;
      v_speed := coalesce((x ->> 'speed_kmh')::float8, 0); v_head := (x ->> 'heading')::float8; v_fuel := (x ->> 'fuel_liters')::numeric;
      v_odo := (x ->> 'odometer_km')::numeric; v_eh := (x ->> 'engine_hours')::numeric; v_ign := (x ->> 'ignition')::boolean; v_mov := (x ->> 'moving')::boolean;
      IF v_fuel IS NULL AND x ->> 'fuel_pct' IS NOT NULL AND v.tank_liters IS NOT NULL AND (x ->> 'fuel_pct')::numeric BETWEEN 0 AND 100 THEN
        v_fuel := round(v.tank_liters * (x ->> 'fuel_pct')::numeric / 100, 2);
      END IF;
    EXCEPTION WHEN data_exception OR invalid_datetime_format OR datetime_field_overflow THEN
      v_reason := 'neplatný formát údajov';
    END;
    IF v_reason IS NULL THEN
      v_reason := CASE
        WHEN NOT d.is_active THEN 'zariadenie je vypnuté'
        WHEN v.id IS NULL THEN 'zariadenie nie je priradené k vozidlu'
        WHEN NOT v.is_active THEN 'vozidlo je vyradené'
        WHEN v_at IS NULL THEN 'chýba čas'
        WHEN v_at > now() + interval '5 minutes' THEN 'čas je v budúcnosti'
        WHEN v_at < now() - make_interval(days => st.retention_days) THEN 'údaj je starší ako doba uchovávania'
        WHEN v_lat IS NULL OR v_lng IS NULL OR NOT (v_lat BETWEEN -90 AND 90 AND v_lng BETWEEN -180 AND 180) THEN 'neplatné súradnice'
        WHEN v_lat = 0 AND v_lng = 0 THEN 'zariadenie nemá GPS signál (0, 0)'
        WHEN NOT (v_speed BETWEEN 0 AND 300) THEN 'neplatná rýchlosť'
        WHEN v_odo < 0 OR v_odo >= 100000000 OR v_eh < 0 OR v_eh >= 1000000 THEN 'neplatný stav tachometra alebo motohodín'
      END;
    END IF;
    IF v_reason IS NOT NULL THEN
      n_bad := n_bad + 1;
      INSERT INTO fleet.gps_rejections (organization_id, device_id, external_id, reason, recorded_at) VALUES (d.organization_id, d.id, d.external_id, v_reason, v_at);
      CONTINUE;
    END IF;
    -- Minimalizácia: bez zapnutého sledovania alebo mimo prevádzkového času sa poloha vôbec neuloží.
    v_local := v_at AT TIME ZONE st.timezone;
    IF NOT st.tracking_enabled OR NOT v.tracking_enabled OR (NOT v.track_outside_hours AND NOT (
         extract(isodow FROM v_local)::smallint = ANY (st.work_days) AND v_local::time >= st.work_from AND v_local::time < st.work_to)) THEN
      n_sup := n_sup + 1;
      INSERT INTO fleet.vehicle_status (vehicle_id, organization_id, suppressed_at) VALUES (v.id, v.organization_id, v_at)
      ON CONFLICT (vehicle_id) DO UPDATE SET suppressed_at = greatest(fleet.vehicle_status.suppressed_at, EXCLUDED.suppressed_at);
      CONTINUE;
    END IF;
    IF NOT coalesce(v_head BETWEEN 0 AND 360, true) THEN v_head := NULL; END IF;
    -- Skok, ktorý by znamenal rýchlosť nad 300 km/h, je chyba GPS.
    IF EXISTS (SELECT 1 FROM (SELECT * FROM fleet.gps_positions q WHERE q.vehicle_id = v.id AND q.recorded_at < v_at AND q.recorded_at > v_at - interval '10 minutes'
                              ORDER BY q.recorded_at DESC LIMIT 1) q
               WHERE fleet.distance_km(q.lat, q.lng, v_lat, v_lng) > 0.5 + 300 * extract(epoch FROM v_at - q.recorded_at) / 3600) THEN
      n_bad := n_bad + 1;
      INSERT INTO fleet.gps_rejections (organization_id, device_id, external_id, reason, recorded_at) VALUES (d.organization_id, d.id, d.external_id, 'nereálny skok polohy', v_at);
      CONTINUE;
    END IF;
    INSERT INTO fleet.gps_positions (organization_id, vehicle_id, device_id, recorded_at, lat, lng, speed_kmh, heading, ignition, moving, odometer_km, engine_hours, fuel_liters)
    VALUES (d.organization_id, v.id, d.id, v_at, v_lat, v_lng, v_speed, v_head, v_ign, v_mov, v_odo, v_eh, CASE WHEN v_fuel BETWEEN 0 AND 5000 THEN v_fuel END)
    ON CONFLICT (device_id, recorded_at) DO NOTHING;
    IF NOT FOUND THEN n_dup := n_dup + 1; CONTINUE; END IF;
    n_ok := n_ok + 1;
    v_min := least(v_min, v_at); v_last := greatest(v_last, v_at);
    IF NOT v_local::date = ANY (v_days) THEN v_days := v_days || v_local::date; END IF;
    IF v_fuel IS NOT NULL THEN PERFORM fleet._fuel_reading(v, st, v_at, v_fuel, d.fuel_source, v_odo); END IF;
    INSERT INTO fleet.vehicle_status AS s (vehicle_id, organization_id, recorded_at, lat, lng, speed_kmh, heading, ignition, moving, fuel_liters, fuel_at)
    VALUES (v.id, v.organization_id, v_at, v_lat, v_lng, v_speed, v_head, v_ign, v_mov, v_fuel, CASE WHEN v_fuel IS NOT NULL THEN v_at END)
    ON CONFLICT (vehicle_id) DO UPDATE SET recorded_at = EXCLUDED.recorded_at, lat = EXCLUDED.lat, lng = EXCLUDED.lng, speed_kmh = EXCLUDED.speed_kmh,
      heading = EXCLUDED.heading, ignition = coalesce(EXCLUDED.ignition, s.ignition), moving = EXCLUDED.moving,
      fuel_liters = coalesce(EXCLUDED.fuel_liters, s.fuel_liters), fuel_at = coalesce(EXCLUDED.fuel_at, s.fuel_at)
      WHERE s.recorded_at IS NULL OR s.recorded_at < EXCLUDED.recorded_at;
    -- Tachometer iba rastie; nižšia hodnota (výmena zariadenia) stav vozidla neprepíše.
    IF v_odo > v.odometer_km OR v_eh > v.engine_hours THEN
      UPDATE fleet.vehicles SET odometer_km = greatest(odometer_km, round(v_odo, 1)), engine_hours = greatest(engine_hours, round(v_eh, 1)) WHERE id = v.id
      RETURNING * INTO v;
    END IF;
  END LOOP;
  UPDATE fleet.devices SET last_seen_at = CASE WHEN p_csv THEN last_seen_at ELSE now() END, last_recorded_at = greatest(last_recorded_at, v_last),
    accepted_count = accepted_count + n_ok, duplicate_count = duplicate_count + n_dup, rejected_count = rejected_count + n_bad,
    suppressed_count = suppressed_count + n_sup, offline_alerted_at = CASE WHEN n_ok > 0 THEN NULL ELSE offline_alerted_at END WHERE id = d.id;
  IF n_ok > 0 THEN
    PERFORM fleet.detect_trips(v.id, v_min);
    FOREACH v_day IN ARRAY v_days LOOP PERFORM fleet._daily(v.id, v_day, st.timezone); END LOOP;
  END IF;
  PERFORM set_config('app.fleet_ingest', '', true);
  RETURN jsonb_build_object('accepted', n_ok, 'duplicates', n_dup, 'rejected', n_bad, 'suppressed', n_sup);
END $$;

-- Verejný vstup (rola anon): overí token (iba hash), každý bod je idempotentný podľa zariadenia a času.
CREATE OR REPLACE FUNCTION fleet.ingest(p_token_hash text, p_messages jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE d fleet.devices; g fleet.gateways; m record; v_dev uuid; r jsonb; tot jsonb := '{"accepted": 0, "duplicates": 0, "rejected": 0, "suppressed": 0, "unknown_devices": []}'; k text;
BEGIN
  IF p_token_hash IS NULL OR p_token_hash !~ '^[0-9a-f]{64}$' THEN RAISE EXCEPTION 'Neplatný token zariadenia.' USING ERRCODE = 'P0401'; END IF;
  SELECT * INTO d FROM fleet.devices WHERE token_hash = p_token_hash AND is_active;
  IF d.id IS NULL THEN
    SELECT * INTO g FROM fleet.gateways WHERE token_hash = p_token_hash AND is_active;
    IF g.id IS NULL THEN RAISE EXCEPTION 'Neplatný token zariadenia.' USING ERRCODE = 'P0401'; END IF;
    PERFORM set_config('app.fleet_ingest', 'on', true);
    UPDATE fleet.gateways SET last_seen_at = now() WHERE id = g.id;
    PERFORM set_config('app.fleet_ingest', '', true);
  END IF;
  IF jsonb_typeof(p_messages) <> 'array' OR jsonb_array_length(p_messages) NOT BETWEEN 1 AND 1000 THEN
    RAISE EXCEPTION 'Dávka musí obsahovať 1 až 1000 polôh.' USING ERRCODE = 'P0422';
  END IF;
  FOR m IN SELECT x.value ->> 'device_id' AS ext, jsonb_agg(x.value) AS pts FROM jsonb_array_elements(p_messages) x GROUP BY 1 ORDER BY 1 LOOP
    IF d.id IS NOT NULL THEN
      -- Token zariadenia nesmie posielať údaje za iné zariadenie.
      IF m.ext IS NOT NULL AND lower(m.ext) <> lower(d.external_id) THEN RAISE EXCEPTION 'Token nepatrí tomuto zariadeniu.' USING ERRCODE = 'P0403'; END IF;
      v_dev := d.id;
    ELSE
      SELECT id INTO v_dev FROM fleet.devices WHERE organization_id = g.organization_id AND lower(external_id) = lower(m.ext);
      IF v_dev IS NULL THEN
        INSERT INTO fleet.gps_rejections (organization_id, external_id, reason) VALUES (g.organization_id, left(m.ext, 64), 'neznáme zariadenie');
        tot := jsonb_set(jsonb_set(tot, '{unknown_devices}', (tot -> 'unknown_devices') || to_jsonb(coalesce(left(m.ext, 64), '—'))),
                         '{rejected}', to_jsonb((tot ->> 'rejected')::int + jsonb_array_length(m.pts)));
        CONTINUE;
      END IF;
    END IF;
    r := fleet._store(v_dev, m.pts, false);
    FOREACH k IN ARRAY ARRAY['accepted', 'duplicates', 'rejected', 'suppressed'] LOOP
      tot := jsonb_set(tot, ARRAY[k], to_jsonb((tot ->> k)::int + (r ->> k)::int));
    END LOOP;
  END LOOP;
  RETURN tot;
END $$;

CREATE OR REPLACE FUNCTION fleet.import_positions(p_device uuid, p_points jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE d fleet.devices;
BEGIN
  SELECT * INTO d FROM fleet.devices WHERE id = p_device;
  IF d.id IS NULL OR NOT core.is_member(d.organization_id) THEN RAISE EXCEPTION 'Zariadenie neexistuje.' USING ERRCODE = 'P0404'; END IF;
  PERFORM fleet._need(d.organization_id, 'fleet.manage');
  RETURN fleet._store(p_device, p_points, true);
END $$;

-- ---------------------------------------------------------------------
-- Čítanie polôh (vždy s auditom)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fleet.live(p_org uuid) RETURNS TABLE (vehicle_id uuid, state text, paused boolean, recorded_at timestamptz, lat float8, lng float8,
  speed_kmh real, heading real, ignition boolean, fuel_liters numeric)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE st fleet.settings;
BEGIN
  IF NOT core.is_member(p_org) THEN RAISE EXCEPTION 'Nie ste členom tejto firmy.' USING ERRCODE = 'P0403'; END IF;
  st := fleet._settings(p_org);
  -- Mapa sa obnovuje automaticky; do auditu stačí jeden záznam za 15 minút.
  IF NOT EXISTS (SELECT 1 FROM core.audit_logs a WHERE a.organization_id = p_org AND a.actor_user_id = auth.uid() AND a.table_schema = 'fleet'
                 AND a.table_name = 'live_map' AND a.created_at > now() - interval '15 minutes') THEN
    PERFORM fleet.log_view(p_org, 'live_map', NULL, '{"view": "živá mapa"}');
  END IF;
  RETURN QUERY SELECT v.id, CASE WHEN s.recorded_at IS NULL OR s.recorded_at < now() - make_interval(mins => st.offline_minutes) THEN 'offline'
                               WHEN s.speed_kmh > 3 THEN 'moving' WHEN s.ignition IS FALSE THEN 'off' ELSE 'idle' END,
      coalesce(s.suppressed_at > coalesce(s.recorded_at, '-infinity'), false), s.recorded_at, s.lat, s.lng, s.speed_kmh, s.heading, s.ignition, s.fuel_liters
    FROM fleet.vehicles v LEFT JOIN fleet.vehicle_status s ON s.vehicle_id = v.id
    WHERE v.organization_id = p_org AND v.is_active AND fleet.can_locate(v.id);
END $$;

CREATE OR REPLACE FUNCTION fleet.can_read_trip(p_org uuid, p_project uuid, p_driver uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT core.has_permission(p_org, 'fleet.location.read.all') OR (p_project IS NOT NULL AND core.has_project_permission(p_project, 'fleet.location.read'))
    OR (core.has_permission(p_org, 'fleet.own') AND workforce.is_own_employee(p_driver))
$$;

-- História polohy: celé vozidlo iba s prístupom k všetkým polohám; inak iba trasy jázd, ktoré používateľ smie vidieť.
CREATE OR REPLACE FUNCTION fleet.history(p_vehicle uuid, p_from timestamptz, p_to timestamptz, p_trip uuid DEFAULT NULL)
RETURNS TABLE (recorded_at timestamptz, lat float8, lng float8, speed_kmh real, heading real, ignition boolean, fuel_liters numeric)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v fleet.vehicles; t fleet.trips; v_all boolean;
BEGIN
  IF p_trip IS NOT NULL THEN
    SELECT * INTO t FROM fleet.trips WHERE id = p_trip;
    IF t.id IS NULL OR NOT fleet.can_read_trip(t.organization_id, t.project_id, t.driver_employee_id) THEN
      RAISE EXCEPTION 'Jazda neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404'; END IF;
    PERFORM fleet.log_view(t.organization_id, 'trip_route', t.id::text, jsonb_build_object('vehicle_id', t.vehicle_id));
    RETURN QUERY SELECT p.recorded_at, p.lat, p.lng, p.speed_kmh, p.heading, p.ignition, p.fuel_liters FROM fleet.gps_positions p
      WHERE p.vehicle_id = t.vehicle_id AND p.recorded_at BETWEEN t.started_at AND t.ended_at ORDER BY p.recorded_at LIMIT 20000;
    RETURN;
  END IF;
  v := fleet._vehicle(p_vehicle);
  IF p_from IS NULL OR p_to IS NULL OR p_to <= p_from OR p_to - p_from > interval '31 days' THEN
    RAISE EXCEPTION 'Zvoľte obdobie najviac 31 dní.' USING ERRCODE = 'P0422'; END IF;
  v_all := core.has_permission(v.organization_id, 'fleet.location.read.all');
  IF NOT v_all AND NOT fleet.can_locate(p_vehicle) THEN RAISE EXCEPTION 'Na polohu tohto vozidla nemáte oprávnenie.' USING ERRCODE = 'P0403'; END IF;
  PERFORM fleet.log_view(v.organization_id, 'gps_history', v.id::text, jsonb_build_object('from', p_from, 'to', p_to));
  RETURN QUERY SELECT p.recorded_at, p.lat, p.lng, p.speed_kmh, p.heading, p.ignition, p.fuel_liters FROM fleet.gps_positions p
    WHERE p.vehicle_id = p_vehicle AND p.recorded_at >= p_from AND p.recorded_at < p_to
      AND (v_all OR EXISTS (SELECT 1 FROM fleet.trips x WHERE x.vehicle_id = p_vehicle AND p.recorded_at BETWEEN x.started_at AND x.ended_at
                            AND fleet.can_read_trip(x.organization_id, x.project_id, x.driver_employee_id)))
    ORDER BY p.recorded_at LIMIT 50000;
END $$;

-- ---------------------------------------------------------------------
-- Jazdy: ručný záznam a úprava s dôvodom
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fleet.create_trip(p_vehicle uuid, p jsonb) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v fleet.vehicles; t fleet.trips; v_mgr boolean; v_me uuid;
BEGIN
  v := fleet._vehicle(p_vehicle);
  v_mgr := core.has_permission(v.organization_id, 'fleet.manage');
  v_me := workforce.my_employee_id(v.organization_id);
  IF NOT v_mgr AND NOT fleet.is_own(p_vehicle) THEN RAISE EXCEPTION 'Jazdu môžete zapísať iba na svoje vozidlo.' USING ERRCODE = 'P0403'; END IF;
  PERFORM fleet._project_ok(v.organization_id, (p ->> 'project_id')::uuid);
  IF (p ->> 'ended_at')::timestamptz > now() + interval '5 minutes' OR (p ->> 'ended_at')::timestamptz <= (p ->> 'started_at')::timestamptz THEN
    RAISE EXCEPTION 'Čas jazdy je neplatný.' USING ERRCODE = 'P0422'; END IF;
  IF (p ->> 'odometer_end')::numeric < (p ->> 'odometer_start')::numeric THEN RAISE EXCEPTION 'Konečný stav km je nižší ako počiatočný.' USING ERRCODE = 'P0422'; END IF;
  IF EXISTS (SELECT 1 FROM fleet.trips x WHERE x.vehicle_id = p_vehicle AND x.status <> 'cancelled'
             AND x.started_at < (p ->> 'ended_at')::timestamptz AND x.ended_at > (p ->> 'started_at')::timestamptz) THEN
    RAISE EXCEPTION 'V tomto čase už má vozidlo zapísanú jazdu.' USING ERRCODE = 'P0409'; END IF;
  INSERT INTO fleet.trips (organization_id, vehicle_id, source, started_at, ended_at, start_place, end_place, odometer_start, odometer_end, reported_km,
                           driver_employee_id, project_id, purpose, is_private, edited, avg_speed_kmh)
  VALUES (v.organization_id, v.id, 'manual', (p ->> 'started_at')::timestamptz, (p ->> 'ended_at')::timestamptz, p ->> 'start_place', p ->> 'end_place',
          (p ->> 'odometer_start')::numeric, (p ->> 'odometer_end')::numeric, (p ->> 'reported_km')::numeric,
          CASE WHEN v_mgr THEN coalesce((p ->> 'driver_employee_id')::uuid, v.driver_employee_id) ELSE v_me END,
          coalesce((p ->> 'project_id')::uuid, CASE WHEN NOT coalesce((p ->> 'is_private')::boolean, false) THEN v.project_id END),
          p ->> 'purpose', coalesce((p ->> 'is_private')::boolean, false), true, NULL) RETURNING * INTO t;
  PERFORM fleet._check_km(t);
  IF t.odometer_end > v.odometer_km THEN UPDATE fleet.vehicles SET odometer_km = t.odometer_end WHERE id = v.id; END IF;
  RETURN t.id;
END $$;

CREATE OR REPLACE FUNCTION fleet.edit_trip(p_trip uuid, p_version integer, p jsonb, p_reason text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE t fleet.trips; n fleet.trips; v_mgr boolean; v_old jsonb; v_ch jsonb := '{}'; k text; v_need boolean := false;
BEGIN
  SELECT * INTO t FROM fleet.trips WHERE id = p_trip FOR UPDATE;
  IF t.id IS NULL OR NOT fleet.can_read_trip(t.organization_id, t.project_id, t.driver_employee_id) THEN
    RAISE EXCEPTION 'Jazda neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404'; END IF;
  v_mgr := core.has_permission(t.organization_id, 'fleet.manage');
  IF NOT v_mgr AND NOT (core.has_permission(t.organization_id, 'fleet.own') AND workforce.is_own_employee(t.driver_employee_id)) THEN
    RAISE EXCEPTION 'Túto jazdu nemôžete upraviť.' USING ERRCODE = 'P0403'; END IF;
  IF t.version <> p_version THEN RAISE EXCEPTION 'Jazdu medzitým zmenil iný používateľ. Načítajte ju znova.' USING ERRCODE = 'P0409'; END IF;
  v_old := to_jsonb(t);
  FOR k IN SELECT jsonb_object_keys(p) LOOP
    IF k NOT IN ('purpose', 'project_id', 'reported_km', 'is_private', 'start_place', 'end_place', 'corrected_km', 'driver_employee_id', 'status') THEN
      RAISE EXCEPTION 'Údaj % nie je možné upraviť.', k USING ERRCODE = 'P0422'; END IF;
    IF k IN ('corrected_km', 'driver_employee_id', 'status') AND NOT v_mgr THEN
      RAISE EXCEPTION 'Kilometre, vodiča a zrušenie jazdy upravuje iba správca vozového parku.' USING ERRCODE = 'P0403'; END IF;
    IF (p -> k) IS DISTINCT FROM (v_old -> k) THEN
      v_ch := v_ch || jsonb_build_object(k, jsonb_build_object('old', v_old -> k, 'new', p -> k));
      -- Prvé doplnenie prázdneho účelu, miesta alebo km vodičom je zápis, nie oprava.
      IF k IN ('corrected_km', 'status') OR (jsonb_typeof(v_old -> k) <> 'null' AND v_old -> k <> 'false') THEN v_need := true; END IF;
    END IF;
  END LOOP;
  IF v_ch = '{}' THEN RAISE EXCEPTION 'Neboli zadané žiadne zmeny.' USING ERRCODE = 'P0422'; END IF;
  IF v_need AND length(btrim(coalesce(p_reason, ''))) < 3 THEN RAISE EXCEPTION 'Pri oprave jazdy uveďte dôvod.' USING ERRCODE = 'P0422'; END IF;
  IF p ? 'status' AND p ->> 'status' NOT IN ('cancelled') THEN RAISE EXCEPTION 'Jazdu možno iba zrušiť.' USING ERRCODE = 'P0422'; END IF;
  PERFORM fleet._project_ok(t.organization_id, (p ->> 'project_id')::uuid);
  n := jsonb_populate_record(t, p);
  UPDATE fleet.trips SET purpose = nullif(btrim(n.purpose), ''), project_id = n.project_id, reported_km = n.reported_km, is_private = n.is_private,
    start_place = nullif(btrim(n.start_place), ''), end_place = nullif(btrim(n.end_place), ''), corrected_km = n.corrected_km,
    driver_employee_id = n.driver_employee_id, status = n.status, edited = true WHERE id = p_trip RETURNING * INTO t;
  INSERT INTO fleet.trip_corrections (organization_id, trip_id, reason, changes, created_by)
  VALUES (t.organization_id, t.id, coalesce(nullif(btrim(p_reason), ''), 'Doplnenie údajov jazdy'), v_ch, auth.uid());
  IF t.status <> 'cancelled' THEN PERFORM fleet._check_km(t); END IF;
END $$;

-- ---------------------------------------------------------------------
-- Náklady vozidla a ich premietnutie do stavieb
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fleet._allocate(c fleet.costs, p_alloc jsonb) RETURNS void LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE a record; v fleet.vehicles; prj projects.projects; v_id uuid; v_entry uuid; v_sum numeric := 0;
BEGIN
  SELECT * INTO v FROM fleet.vehicles WHERE id = c.vehicle_id;
  PERFORM set_config('app.fleet_flow', 'on', true);
  UPDATE controlling.cost_entries e SET record_status = 'archived' FROM fleet.cost_allocations x
   WHERE x.cost_id = c.id AND x.record_status = 'active' AND e.id = x.cost_entry_id AND e.record_status = 'active';
  UPDATE fleet.cost_allocations SET record_status = 'archived' WHERE cost_id = c.id AND record_status = 'active';
  IF c.status = 'active' THEN
    FOR a IN SELECT * FROM jsonb_to_recordset(coalesce(p_alloc, '[]')) AS r (project_id uuid, amount numeric, budget_code text) LOOP
      SELECT * INTO prj FROM projects.projects p WHERE p.id = a.project_id AND p.organization_id = c.organization_id AND p.record_status = 'active';
      IF prj.id IS NULL THEN RAISE EXCEPTION 'Stavba neexistuje alebo k nej nemáte prístup.' USING ERRCODE = 'P0404'; END IF;
      IF prj.currency <> c.currency THEN RAISE EXCEPTION 'Stavba je v mene %, náklad vozidla v %.', prj.currency, c.currency USING ERRCODE = 'P0422'; END IF;
      IF a.amount IS NULL OR round(a.amount, 2) <= 0 THEN RAISE EXCEPTION 'Suma pre stavbu musí byť kladná.' USING ERRCODE = 'P0422'; END IF;
      v_sum := v_sum + round(a.amount, 2);
      IF v_sum > c.amount THEN RAISE EXCEPTION 'Rozdelené sumy (%) presahujú náklad (%).', v_sum, c.amount USING ERRCODE = 'P0422'; END IF;
      v_id := extensions.gen_random_uuid(); v_entry := NULL;
      -- Doklad, ktorý je už v prijatej faktúre, by sa v stavbe započítal dvakrát.
      IF NOT c.on_invoice THEN
        INSERT INTO controlling.cost_entries (organization_id, project_id, entry_date, budget_code, cost_type, amount, currency, supplier_name, document_number,
                                              description, source, fleet_allocation_id)
        VALUES (c.organization_id, a.project_id, c.cost_date, nullif(a.budget_code, ''), 'equipment', round(a.amount, 2), c.currency, c.supplier_name, c.document_number,
                left(format('%s %s: %s', v.code, v.name, c.description), 1000), 'fleet', v_id) RETURNING id INTO v_entry;
      END IF;
      INSERT INTO fleet.cost_allocations (id, organization_id, cost_id, project_id, amount, budget_code, cost_entry_id, created_by)
      VALUES (v_id, c.organization_id, c.id, a.project_id, round(a.amount, 2), nullif(a.budget_code, ''), v_entry, auth.uid());
    END LOOP;
  END IF;
  PERFORM set_config('app.fleet_flow', '', true);
END $$;

CREATE OR REPLACE FUNCTION fleet._add_cost(v fleet.vehicles, p_kind text, p_date date, p_amount numeric, p_supplier text, p_doc text, p_desc text, p_on_invoice boolean,
  p_project uuid, p_budget text, p_fuel uuid, p_maint uuid) RETURNS uuid LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE c fleet.costs;
BEGIN
  IF coalesce(p_amount, 0) <= 0 THEN RETURN NULL; END IF;
  INSERT INTO fleet.costs (organization_id, vehicle_id, kind, cost_date, amount, currency, supplier_name, document_number, description, on_invoice, fuel_record_id, maintenance_id)
  VALUES (v.organization_id, v.id, p_kind, p_date, round(p_amount, 2), v.currency, nullif(btrim(p_supplier), ''), nullif(btrim(p_doc), ''), btrim(p_desc), coalesce(p_on_invoice, false), p_fuel, p_maint)
  RETURNING * INTO c;
  IF p_project IS NOT NULL THEN
    PERFORM fleet._allocate(c, jsonb_build_array(jsonb_build_object('project_id', p_project, 'amount', c.amount, 'budget_code', p_budget)));
  END IF;
  RETURN c.id;
END $$;

CREATE OR REPLACE FUNCTION fleet.add_cost(p_vehicle uuid, p jsonb) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v fleet.vehicles;
BEGIN
  v := fleet._vehicle(p_vehicle);
  PERFORM fleet._need(v.organization_id, 'fleet.manage');
  PERFORM fleet._project_ok(v.organization_id, (p ->> 'project_id')::uuid);
  IF (p ->> 'cost_date')::date > current_date THEN RAISE EXCEPTION 'Dátum nákladu nemôže byť v budúcnosti.' USING ERRCODE = 'P0422'; END IF;
  RETURN fleet._add_cost(v, p ->> 'kind', (p ->> 'cost_date')::date, (p ->> 'amount')::numeric, p ->> 'supplier_name', p ->> 'document_number', p ->> 'description',
                         (p ->> 'on_invoice')::boolean, (p ->> 'project_id')::uuid, p ->> 'budget_code', NULL, NULL);
END $$;

CREATE OR REPLACE FUNCTION fleet.allocate_cost(p_cost uuid, p_version integer, p_alloc jsonb) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE c fleet.costs;
BEGIN
  SELECT * INTO c FROM fleet.costs WHERE id = p_cost FOR UPDATE;
  IF c.id IS NULL OR NOT fleet.can_cost(c.vehicle_id) THEN RAISE EXCEPTION 'Náklad neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404'; END IF;
  PERFORM fleet._need(c.organization_id, 'fleet.manage');
  IF c.version <> p_version THEN RAISE EXCEPTION 'Náklad medzitým zmenil iný používateľ.' USING ERRCODE = 'P0409'; END IF;
  IF c.status <> 'active' THEN RAISE EXCEPTION 'Zrušený náklad nie je možné rozdeliť.' USING ERRCODE = 'P0409'; END IF;
  PERFORM fleet._allocate(c, p_alloc);
  UPDATE fleet.costs SET status = status WHERE id = c.id;
END $$;

CREATE OR REPLACE FUNCTION fleet.cancel_cost(p_cost uuid, p_reason text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE c fleet.costs;
BEGIN
  SELECT * INTO c FROM fleet.costs WHERE id = p_cost FOR UPDATE;
  IF c.id IS NULL OR NOT fleet.can_cost(c.vehicle_id) THEN RAISE EXCEPTION 'Náklad neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404'; END IF;
  PERFORM fleet._need(c.organization_id, 'fleet.manage');
  IF length(btrim(coalesce(p_reason, ''))) < 3 THEN RAISE EXCEPTION 'Uveďte dôvod zrušenia.' USING ERRCODE = 'P0422'; END IF;
  IF c.status <> 'active' THEN RAISE EXCEPTION 'Náklad už bol zrušený.' USING ERRCODE = 'P0409'; END IF;
  UPDATE fleet.costs SET status = 'cancelled', cancel_reason = btrim(p_reason) WHERE id = c.id RETURNING * INTO c;
  PERFORM fleet._allocate(c, '[]');
  IF c.fuel_record_id IS NOT NULL THEN UPDATE fleet.fuel_records SET status = 'cancelled', cancel_reason = btrim(p_reason) WHERE id = c.fuel_record_id; END IF;
END $$;

-- ---------------------------------------------------------------------
-- Tankovanie
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fleet.add_fuel(p_vehicle uuid, p jsonb) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v fleet.vehicles; st fleet.settings; r fleet.fuel_records; o fleet.fuel_records; e fleet.fuel_events; v_mgr boolean; v_at timestamptz := (p ->> 'fueled_at')::timestamptz;
  v_l numeric := (p ->> 'liters')::numeric; v_price numeric; v_total numeric; v_prj uuid; v_sum numeric; v_cons numeric; g record; v_name text;
BEGIN
  v := fleet._vehicle(p_vehicle);
  v_mgr := core.has_permission(v.organization_id, 'fleet.manage');
  IF NOT v_mgr AND NOT fleet.is_own(p_vehicle) THEN RAISE EXCEPTION 'Tankovanie môžete zapísať iba na svoje vozidlo.' USING ERRCODE = 'P0403'; END IF;
  PERFORM 1 FROM fleet.vehicles WHERE id = v.id FOR UPDATE;
  IF p ->> 'client_id' IS NOT NULL THEN
    SELECT * INTO r FROM fleet.fuel_records WHERE organization_id = v.organization_id AND client_id = (p ->> 'client_id')::uuid;
    IF r.id IS NOT NULL THEN RETURN r.id; END IF;
  END IF;
  st := fleet._settings(v.organization_id);
  v_name := v.code || ' ' || v.name;
  IF v_at IS NULL OR v_at > now() + interval '5 minutes' THEN RAISE EXCEPTION 'Čas tankovania nemôže byť v budúcnosti.' USING ERRCODE = 'P0422'; END IF;
  IF v_l IS NULL OR v_l <= 0 THEN RAISE EXCEPTION 'Zadajte počet litrov.' USING ERRCODE = 'P0422'; END IF;
  v_price := (p ->> 'price_per_liter')::numeric; v_total := (p ->> 'total_net')::numeric;
  IF v_price IS NULL AND v_total IS NULL THEN RAISE EXCEPTION 'Zadajte cenu za liter alebo celkovú cenu.' USING ERRCODE = 'P0422'; END IF;
  v_total := coalesce(v_total, round(v_l * v_price, 2)); v_price := coalesce(v_price, round(v_total / v_l, 4));
  IF abs(v_total - v_l * v_price) > greatest(0.10, v_total * 0.02) THEN
    RAISE EXCEPTION 'Celková cena nesedí s litrami a cenou za liter (očakávané %).', round(v_l * v_price, 2) USING ERRCODE = 'P0422'; END IF;
  -- Stav km musí sedieť s predchádzajúcim a nasledujúcim tankovaním.
  SELECT * INTO o FROM fleet.fuel_records f WHERE f.vehicle_id = v.id AND f.status = 'active' AND f.fueled_at < v_at AND f.odometer_km > (p ->> 'odometer_km')::numeric
    ORDER BY f.fueled_at DESC LIMIT 1;
  IF o.id IS NOT NULL THEN RAISE EXCEPTION 'Stav km je nižší ako pri tankovaní % (% km).', to_char(o.fueled_at, 'DD.MM.YYYY'), o.odometer_km USING ERRCODE = 'P0422'; END IF;
  v_prj := (p ->> 'project_id')::uuid;
  IF NOT p ? 'project_id' THEN   -- stavba podľa pridelenia v čase tankovania; ak vtedy ešte nebolo zapísané, platí súčasné
    SELECT a.project_id INTO v_prj FROM fleet.assignments a WHERE a.vehicle_id = v.id AND a.valid_from <= v_at AND (a.valid_to IS NULL OR a.valid_to > v_at) LIMIT 1;
    IF NOT FOUND THEN v_prj := v.project_id; END IF;
  END IF;
  IF v_mgr OR p ->> 'project_id' IS NOT NULL THEN PERFORM fleet._project_ok(v.organization_id, v_prj); END IF;
  INSERT INTO fleet.fuel_records (organization_id, vehicle_id, driver_employee_id, project_id, fueled_at, station, fuel_type, liters, price_per_liter, total_net, odometer_km,
                                  engine_hours, full_tank, document_number, on_invoice, client_id, note)
  VALUES (v.organization_id, v.id, CASE WHEN v_mgr THEN coalesce((p ->> 'driver_employee_id')::uuid, v.driver_employee_id) ELSE workforce.my_employee_id(v.organization_id) END, v_prj, v_at,
          nullif(btrim(p ->> 'station'), ''), coalesce(p ->> 'fuel_type', v.fuel_type), v_l, v_price, v_total, (p ->> 'odometer_km')::numeric, (p ->> 'engine_hours')::numeric,
          coalesce((p ->> 'full_tank')::boolean, true), nullif(btrim(p ->> 'document_number'), ''), coalesce((p ->> 'on_invoice')::boolean, false), (p ->> 'client_id')::uuid, nullif(btrim(p ->> 'note'), ''))
  RETURNING * INTO r;
  PERFORM fleet._add_cost(v, 'fuel', (v_at AT TIME ZONE st.timezone)::date, v_total, r.station, r.document_number,
                          format('Palivo %s l', trim_scale(v_l)), r.on_invoice, v_prj, NULL, r.id, NULL);
  UPDATE fleet.vehicles SET odometer_km = greatest(odometer_km, r.odometer_km), engine_hours = greatest(engine_hours, r.engine_hours)
   WHERE id = v.id AND (r.odometer_km > odometer_km OR r.engine_hours > engine_hours);

  -- Kontroly: opisujú údaj, nie osobu.
  IF v.tank_liters IS NOT NULL AND v_l > v.tank_liters * 1.02 THEN
    PERFORM fleet._alert(v.id, 'refuel_unusual', format('%s: natankované %s l presahuje objem nádrže %s l. Overte doklad.', v_name, v_l, v.tank_liters), r.id::text, NULL, r.id);
  ELSIF EXISTS (SELECT 1 FROM fleet.fuel_records f WHERE f.vehicle_id = v.id AND f.id <> r.id AND f.status = 'active' AND abs(extract(epoch FROM f.fueled_at - v_at)) < 7200) THEN
    PERFORM fleet._alert(v.id, 'refuel_unusual', format('%s: dve tankovania do dvoch hodín. Overte, či nejde o dvojitý zápis.', v_name), r.id::text, NULL, r.id);
  END IF;
  SELECT * INTO e FROM fleet.fuel_events x WHERE x.vehicle_id = v.id AND x.kind = 'rise' AND x.fuel_record_id IS NULL
    AND v_at BETWEEN x.started_at - interval '3 hours' AND x.ended_at + interval '3 hours' ORDER BY abs(extract(epoch FROM x.ended_at - v_at)) LIMIT 1;
  IF e.id IS NOT NULL THEN
    UPDATE fleet.fuel_events SET fuel_record_id = r.id WHERE id = e.id;
    IF abs(e.liters - v_l) > greatest(5, v_l * 0.15) THEN
      PERFORM fleet._alert(v.id, 'refuel_mismatch', format('%s: doklad uvádza %s l, senzor zaznamenal nárast %s l. Overte doklad a kalibráciu senzora.', v_name, v_l, e.liters), r.id::text, NULL, r.id);
    END IF;
  ELSIF EXISTS (SELECT 1 FROM fleet.fuel_readings f WHERE f.vehicle_id = v.id AND f.recorded_at BETWEEN v_at - interval '3 hours' AND v_at)
    AND EXISTS (SELECT 1 FROM fleet.fuel_readings f WHERE f.vehicle_id = v.id AND f.recorded_at BETWEEN v_at + interval '10 minutes' AND v_at + interval '6 hours') THEN
    PERFORM fleet._alert(v.id, 'refuel_mismatch', format('%s: zapísané tankovanie %s l, ale senzor nezaznamenal nárast hladiny. Overte údaje.', v_name, v_l), r.id::text, NULL, r.id);
  END IF;
  SELECT q.speed_kmh INTO g FROM fleet.gps_positions q WHERE q.vehicle_id = v.id AND q.recorded_at BETWEEN v_at - interval '2 minutes' AND v_at + interval '2 minutes'
    ORDER BY abs(extract(epoch FROM q.recorded_at - v_at)) LIMIT 1;
  IF g.speed_kmh > 20 THEN
    PERFORM fleet._alert(v.id, 'refuel_mismatch', format('%s: v čase zapísaného tankovania bolo vozidlo podľa GPS v pohybe. Overte čas dokladu.', v_name), 'gps:' || r.id, NULL, r.id);
  END IF;
  SELECT f.liters_100km, f.liters_hour INTO g FROM fleet.fuel_consumption(v.id) f WHERE f.fuel_record_id = r.id;
  IF g.liters_100km > v.avg_consumption_km * (1 + st.consumption_tolerance_pct / 100) THEN
    PERFORM fleet._alert(v.id, 'high_consumption', format('%s: spotreba %s l/100 km je vyššia ako bežná %s l/100 km.', v_name, g.liters_100km, v.avg_consumption_km), r.id::text, NULL, r.id);
  ELSIF g.liters_hour > v.avg_consumption_hour * (1 + st.consumption_tolerance_pct / 100) THEN
    PERFORM fleet._alert(v.id, 'high_consumption', format('%s: spotreba %s l/mth je vyššia ako bežná %s l/mth.', v_name, g.liters_hour, v.avg_consumption_hour), r.id::text, NULL, r.id);
  END IF;
  RETURN r.id;
END $$;

-- Spotreba metódou plná–plná: litre od predchádzajúcej plnej nádrže (bez nej) po túto (vrátane) / prejdené km.
CREATE OR REPLACE FUNCTION fleet.fuel_consumption(p_vehicle uuid) RETURNS TABLE (fuel_record_id uuid, km numeric, hours numeric, liters numeric, liters_100km numeric, liters_hour numeric)
LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT f.id, f.odometer_km - p.odometer_km, f.engine_hours - p.engine_hours, x.l,
    CASE WHEN f.odometer_km > p.odometer_km THEN round(x.l / (f.odometer_km - p.odometer_km) * 100, 2) END,
    CASE WHEN f.engine_hours > p.engine_hours THEN round(x.l / (f.engine_hours - p.engine_hours), 2) END
  FROM fleet.fuel_records f
  JOIN LATERAL (SELECT * FROM fleet.fuel_records q WHERE q.vehicle_id = f.vehicle_id AND q.status = 'active' AND q.full_tank AND q.fueled_at < f.fueled_at
                  AND (q.odometer_km IS NOT NULL OR q.engine_hours IS NOT NULL) ORDER BY q.fueled_at DESC LIMIT 1) p ON true
  JOIN LATERAL (SELECT sum(q.liters) AS l FROM fleet.fuel_records q WHERE q.vehicle_id = f.vehicle_id AND q.status = 'active' AND q.fueled_at > p.fueled_at AND q.fueled_at <= f.fueled_at) x ON true
  WHERE f.vehicle_id = p_vehicle AND f.status = 'active' AND f.full_tank
$$;

-- ---------------------------------------------------------------------
-- Servis a poruchy
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fleet.complete_maintenance(p_id uuid, p_version integer, p jsonb) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE m fleet.maintenance; v fleet.vehicles; v_next uuid; v_km numeric; v_h numeric; v_date date := (p ->> 'done_date')::date;
BEGIN
  SELECT * INTO m FROM fleet.maintenance WHERE id = p_id FOR UPDATE;
  IF m.id IS NULL OR NOT fleet.can_read(m.vehicle_id) THEN RAISE EXCEPTION 'Servisný záznam neexistuje alebo k nemu nemáte prístup.' USING ERRCODE = 'P0404'; END IF;
  PERFORM fleet._need(m.organization_id, 'fleet.manage');
  IF m.version <> p_version THEN RAISE EXCEPTION 'Záznam medzitým zmenil iný používateľ.' USING ERRCODE = 'P0409'; END IF;
  IF m.status <> 'planned' THEN RAISE EXCEPTION 'Tento servis je už uzavretý.' USING ERRCODE = 'P0409'; END IF;
  IF v_date IS NULL OR v_date > current_date THEN RAISE EXCEPTION 'Dátum vykonania nemôže byť v budúcnosti.' USING ERRCODE = 'P0422'; END IF;
  PERFORM fleet._project_ok(m.organization_id, (p ->> 'project_id')::uuid);
  SELECT * INTO v FROM fleet.vehicles WHERE id = m.vehicle_id;
  v_km := coalesce((p ->> 'done_km')::numeric, v.odometer_km); v_h := coalesce((p ->> 'done_hours')::numeric, v.engine_hours);
  UPDATE fleet.maintenance SET status = 'done', done_date = v_date, done_km = v_km, done_hours = v_h, cost_net = (p ->> 'cost_net')::numeric, supplier_name = nullif(btrim(p ->> 'supplier_name'), ''),
    document_number = nullif(btrim(p ->> 'document_number'), ''), project_id = (p ->> 'project_id')::uuid, on_invoice = coalesce((p ->> 'on_invoice')::boolean, false),
    note = coalesce(nullif(btrim(p ->> 'note'), ''), note) WHERE id = m.id RETURNING * INTO m;
  PERFORM fleet._add_cost(v, CASE m.kind WHEN 'oil' THEN 'service' WHEN 'service' THEN 'service' WHEN 'parts' THEN 'repair' WHEN 'repair' THEN 'repair' WHEN 'tires' THEN 'tires'
      WHEN 'insurance' THEN 'insurance' WHEN 'leasing' THEN 'leasing' WHEN 'rental' THEN 'rental' WHEN 'other' THEN 'other' ELSE 'inspection' END,
    v_date, m.cost_net, m.supplier_name, m.document_number, m.title, m.on_invoice, m.project_id, p ->> 'budget_code', NULL, m.id);
  IF m.fault_id IS NOT NULL THEN
    UPDATE fleet.faults SET status = 'resolved', resolved_at = now(), resolution = coalesce(resolution, m.title) WHERE id = m.fault_id AND status <> 'resolved';
  END IF;
  -- Opakovaný servis naplánuje ďalší termín.
  IF coalesce(m.interval_months, m.interval_km, m.interval_hours) IS NOT NULL THEN
    INSERT INTO fleet.maintenance (organization_id, vehicle_id, kind, title, due_date, due_km, due_hours, interval_months, interval_km, interval_hours, previous_id)
    VALUES (m.organization_id, m.vehicle_id, m.kind, m.title, (v_date + make_interval(months => m.interval_months))::date, v_km + m.interval_km, v_h + m.interval_hours,
            m.interval_months, m.interval_km, m.interval_hours, m.id) RETURNING id INTO v_next;
  END IF;
  RETURN v_next;
END $$;

CREATE OR REPLACE FUNCTION fleet.due_state(p_status text, p_date date, p_km numeric, p_hours numeric, p_odo numeric, p_eh numeric, p_days integer, p_wkm integer, p_wh integer)
RETURNS text LANGUAGE sql STABLE SET search_path = '' AS $$
  SELECT CASE WHEN p_status <> 'planned' THEN p_status
    WHEN p_date < current_date OR p_km <= p_odo OR p_hours <= p_eh THEN 'overdue'
    WHEN p_date <= current_date + p_days OR p_km <= p_odo + p_wkm OR p_hours <= p_eh + p_wh THEN 'soon'
    ELSE 'ok' END
$$;

CREATE OR REPLACE FUNCTION fleet._notify(p_org uuid, p_perm text, p_kind text, p_title text, p_body text, p_link text, p_dedup text, p_except uuid DEFAULT NULL)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE u uuid; v_prev text; v_ok boolean; n integer := 0;
BEGIN
  FOR u IN SELECT * FROM core._members(p_org, p_except) LOOP
    v_prev := core._act_as(u); v_ok := core.has_permission(p_org, p_perm); PERFORM core._act_restore(v_prev);
    IF v_ok THEN PERFORM core.inbox_add(p_org, u, p_kind, p_title, p_body, p_link, p_dedup || ':' || u); n := n + 1; END IF;
  END LOOP;
  RETURN n;
END $$;

CREATE OR REPLACE FUNCTION fleet.report_fault(p_vehicle uuid, p_title text, p_description text, p_severity text) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v fleet.vehicles; v_id uuid;
BEGIN
  v := fleet._vehicle(p_vehicle);
  INSERT INTO fleet.faults (organization_id, vehicle_id, title, description, severity) VALUES (v.organization_id, v.id, btrim(p_title), nullif(btrim(p_description), ''), p_severity) RETURNING id INTO v_id;
  IF p_severity = 'critical' THEN UPDATE fleet.vehicles SET tech_state = 'broken' WHERE id = v.id;
  ELSIF v.tech_state = 'ok' THEN UPDATE fleet.vehicles SET tech_state = 'needs_service' WHERE id = v.id; END IF;
  PERFORM fleet._notify(v.organization_id, 'fleet.manage', 'fleet_fault', 'Porucha: ' || v.code || ' ' || v.name, btrim(p_title), '/fleet/' || v.id || '?tab=service', 'fleet_fault:' || v_id, auth.uid());
  RETURN v_id;
END $$;

-- ---------------------------------------------------------------------
-- Súbory
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fleet.begin_upload(p_vehicle uuid, p_kind text, p_ref uuid, p_title text, p_file_name text, p_mime text, p_size bigint)
RETURNS TABLE (file_id uuid, storage_key text) LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v fleet.vehicles; v_id uuid := extensions.gen_random_uuid(); v_key text; v_mgr boolean;
BEGIN
  v := fleet._vehicle(p_vehicle);
  v_mgr := core.has_permission(v.organization_id, 'fleet.manage');
  IF NOT v_mgr AND NOT (p_kind = 'receipt' AND EXISTS (SELECT 1 FROM fleet.fuel_records f WHERE f.id = p_ref AND f.vehicle_id = v.id AND f.created_by = auth.uid()))
     AND NOT (p_kind = 'fault' AND EXISTS (SELECT 1 FROM fleet.faults f WHERE f.id = p_ref AND f.vehicle_id = v.id AND f.created_by = auth.uid())) THEN
    RAISE EXCEPTION 'Na nahratie tohto súboru nemáte oprávnenie.' USING ERRCODE = 'P0403'; END IF;
  IF p_kind = 'receipt' AND NOT EXISTS (SELECT 1 FROM fleet.fuel_records f WHERE f.id = p_ref AND f.vehicle_id = v.id)
     OR p_kind = 'fault' AND NOT EXISTS (SELECT 1 FROM fleet.faults f WHERE f.id = p_ref AND f.vehicle_id = v.id) THEN
    RAISE EXCEPTION 'Záznam, ku ktorému súbor patrí, neexistuje.' USING ERRCODE = 'P0404'; END IF;
  v_key := format('org/%s/fleet/%s/%s', v.organization_id, v.id, v_id);
  INSERT INTO fleet.files (id, organization_id, vehicle_id, kind, fuel_record_id, fault_id, title, storage_key, file_name, mime_type, size_bytes, created_by)
  VALUES (v_id, v.organization_id, v.id, p_kind, CASE WHEN p_kind = 'receipt' THEN p_ref END, CASE WHEN p_kind = 'fault' THEN p_ref END, nullif(btrim(p_title), ''), v_key, btrim(p_file_name), lower(p_mime), p_size, auth.uid());
  RETURN QUERY SELECT v_id, v_key;
END $$;
CREATE OR REPLACE FUNCTION fleet.finish_upload(p_file uuid, p_ok boolean) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  UPDATE fleet.files SET status = CASE WHEN p_ok THEN 'ready' ELSE 'failed' END WHERE id = p_file AND created_by = auth.uid() AND status = 'pending';
  IF NOT FOUND THEN RAISE EXCEPTION 'Nahrávanie neexistuje alebo už bolo ukončené.' USING ERRCODE = 'P0409'; END IF;
END $$;
CREATE OR REPLACE FUNCTION fleet.archive_file(p_file uuid) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE f fleet.files;
BEGIN
  SELECT * INTO f FROM fleet.files WHERE id = p_file;
  IF f.id IS NULL OR NOT fleet.can_read(f.vehicle_id) THEN RAISE EXCEPTION 'Súbor neexistuje.' USING ERRCODE = 'P0404'; END IF;
  PERFORM fleet._need(f.organization_id, 'fleet.manage');
  UPDATE fleet.files SET record_status = 'archived' WHERE id = p_file;
END $$;

-- ---------------------------------------------------------------------
-- Plánovaná úloha: servis, výpadky GPS, nezapísané tankovania, lehoty uchovávania
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fleet.run_daily() RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE o record; r record; v_lines text; n_notice integer := 0; n_off integer := 0; n_pos integer; n integer; v_new integer;
BEGIN
  FOR o IN SELECT s.* FROM fleet.settings s LOOP
    v_lines := '';
    FOR r IN SELECT v.code, v.name, m.title, m.due_date, m.due_km, m.due_hours, fleet.due_state(m.status, m.due_date, m.due_km, m.due_hours, v.odometer_km, v.engine_hours, s.warn_days, s.warn_km, s.warn_hours) AS st, v.odometer_km, v.engine_hours
             FROM fleet.maintenance m JOIN fleet.vehicles v ON v.id = m.vehicle_id JOIN fleet.settings s ON s.organization_id = m.organization_id
             WHERE m.organization_id = o.organization_id AND m.status = 'planned' AND v.is_active ORDER BY m.due_date NULLS LAST LOOP
      IF r.st IN ('overdue', 'soon') THEN
        v_lines := v_lines || '• ' || r.code || ' ' || r.name || ' – ' || r.title || CASE WHEN r.st = 'overdue' THEN ' (po termíne)' ELSE '' END
          || coalesce(', termín ' || to_char(r.due_date, 'DD.MM.YYYY'), '') || coalesce(', pri ' || trim_scale(r.due_km) || ' km', '') || coalesce(', pri ' || trim_scale(r.due_hours) || ' mth', '') || E'\n';
      END IF;
    END LOOP;
    -- Rovnaký zoznam sa neposiela dvakrát (kľúč podľa obsahu).
    IF v_lines <> '' THEN n_notice := n_notice + fleet._notify(o.organization_id, 'fleet.manage', 'fleet_maintenance', 'Blížiace sa a zmeškané servisy', v_lines, '/fleet/service', 'fleet_maint:' || o.organization_id || ':' || md5(v_lines)); END IF;
    IF o.tracking_enabled THEN
      FOR r IN SELECT d.id, v.id AS vid, v.code, v.name, d.last_seen_at FROM fleet.devices d JOIN fleet.vehicles v ON v.id = d.vehicle_id
               WHERE d.organization_id = o.organization_id AND d.is_active AND v.is_active AND d.last_seen_at < now() - interval '24 hours' AND d.offline_alerted_at IS NULL LOOP
        PERFORM fleet._alert(r.vid, 'device_offline', format('%s %s: GPS zariadenie neposiela údaje od %s.', r.code, r.name, to_char(r.last_seen_at AT TIME ZONE o.timezone, 'DD.MM.YYYY HH24:MI')), r.id || ':' || r.last_seen_at);
        PERFORM set_config('app.fleet_ingest', 'on', true);
        UPDATE fleet.devices SET offline_alerted_at = now() WHERE id = r.id;
        PERFORM set_config('app.fleet_ingest', '', true);
        n_off := n_off + 1;
      END LOOP;
    END IF;
    FOR r IN SELECT e.*, v.code, v.name FROM fleet.fuel_events e JOIN fleet.vehicles v ON v.id = e.vehicle_id
             WHERE e.organization_id = o.organization_id AND e.kind = 'rise' AND e.fuel_record_id IS NULL AND e.ended_at < now() - interval '24 hours' AND e.ended_at > now() - interval '30 days' LOOP
      PERFORM fleet._alert(r.vehicle_id, 'refuel_unrecorded', format('%s %s: senzor zaznamenal tankovanie %s l (%s), v evidencii chýba doklad.', r.code, r.name, r.liters, to_char(r.ended_at AT TIME ZONE o.timezone, 'DD.MM.YYYY HH24:MI')), r.id::text);
    END LOOP;
    SELECT count(*) INTO v_new FROM fleet.alerts a WHERE a.organization_id = o.organization_id AND a.status = 'open' AND a.created_at > now() - interval '26 hours';
    IF v_new > 0 THEN PERFORM fleet._notify(o.organization_id, 'fleet.manage', 'fleet_alerts', 'Vozový park: ' || v_new || ' údajov na preverenie', 'Pozrite si odchýlky kilometrov, paliva a výpadky GPS.', '/fleet/alerts', 'fleet_alerts:' || o.organization_id || ':' || current_date); END IF;
  END LOOP;
  -- Jazdy, ktorým po vypnutí zariadenia nikto neposlal koniec.
  PERFORM set_config('app.fleet_ingest', 'on', true);
  PERFORM fleet._close_stale(t.vehicle_id, now() - make_interval(mins => s.offline_minutes)) FROM fleet.trips t JOIN fleet.settings s ON s.organization_id = t.organization_id WHERE t.status = 'open';
  DELETE FROM fleet.gps_positions p USING fleet.settings s WHERE s.organization_id = p.organization_id AND p.recorded_at < now() - make_interval(days => s.retention_days);
  GET DIAGNOSTICS n_pos = ROW_COUNT;
  DELETE FROM fleet.gps_rejections WHERE received_at < now() - interval '90 days';
  DELETE FROM fleet.fuel_readings f USING fleet.settings s WHERE s.organization_id = f.organization_id AND f.recorded_at < now() - make_interval(days => s.retention_days);
  UPDATE fleet.vehicle_status v SET lat = NULL, lng = NULL FROM fleet.settings s WHERE s.organization_id = v.organization_id AND v.lat IS NOT NULL AND v.recorded_at < now() - make_interval(days => s.retention_days);
  UPDATE fleet.trips t SET start_lat = NULL, start_lng = NULL, end_lat = NULL, end_lng = NULL FROM fleet.settings s
   WHERE s.organization_id = t.organization_id AND t.start_lat IS NOT NULL AND t.ended_at < now() - make_interval(days => s.trip_location_days);
  GET DIAGNOSTICS n = ROW_COUNT;
  PERFORM set_config('app.fleet_ingest', '', true);
  RETURN jsonb_build_object('maintenance_notices', n_notice, 'offline', n_off, 'positions_deleted', n_pos, 'trips_anonymized', n);
END $$;

-- Údaje vozového parku o prihlásenom používateľovi (export osobných údajov, GDPR čl. 15 a 20).
CREATE OR REPLACE FUNCTION fleet.export_my_data() RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT jsonb_build_object(
    'trips', (SELECT coalesce(jsonb_agg(jsonb_build_object('vehicle', v.name, 'start', t.started_at, 'end', t.ended_at, 'km', t.distance_km, 'purpose', t.purpose,
        'start_lat', t.start_lat, 'start_lng', t.start_lng, 'end_lat', t.end_lat, 'end_lng', t.end_lng) ORDER BY t.started_at DESC), '[]')
      FROM fleet.trips t JOIN fleet.vehicles v ON v.id = t.vehicle_id JOIN workforce.employees e ON e.id = t.driver_employee_id WHERE e.user_id = auth.uid()),
    'refuelings', (SELECT coalesce(jsonb_agg(jsonb_build_object('vehicle', v.name, 'at', f.fueled_at, 'liters', f.liters, 'station', f.station) ORDER BY f.fueled_at DESC), '[]')
      FROM fleet.fuel_records f JOIN fleet.vehicles v ON v.id = f.vehicle_id JOIN workforce.employees e ON e.id = f.driver_employee_id WHERE e.user_id = auth.uid()),
    'gps_notice_confirmations', (SELECT coalesce(jsonb_agg(jsonb_build_object('version', a.notice_version, 'at', a.acknowledged_at)), '[]') FROM fleet.notice_acks a WHERE a.user_id = auth.uid()))
$$;

-- ---------------------------------------------------------------------
-- RLS a práva
-- ---------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
  FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'fleet' LOOP
    EXECUTE format('ALTER TABLE fleet.%I ENABLE ROW LEVEL SECURITY', t);
  END LOOP;
END $$;
CREATE POLICY settings_select ON fleet.settings FOR SELECT USING (core.is_member(organization_id));
CREATE POLICY settings_update ON fleet.settings FOR UPDATE USING (core.has_permission(organization_id, 'fleet.settings.manage')) WITH CHECK (core.has_permission(organization_id, 'fleet.settings.manage'));
CREATE POLICY vehicles_select ON fleet.vehicles FOR SELECT USING (core.has_permission(organization_id, 'fleet.read.all')
  OR (project_id IS NOT NULL AND core.has_project_permission(project_id, 'fleet.read'))
  OR (core.has_permission(organization_id, 'fleet.own') AND (workforce.is_own_employee(driver_employee_id) OR workforce.is_own_employee(responsible_employee_id))));
CREATE POLICY vehicles_insert ON fleet.vehicles FOR INSERT WITH CHECK (core.has_permission(organization_id, 'fleet.manage'));
CREATE POLICY vehicles_update ON fleet.vehicles FOR UPDATE USING (core.has_permission(organization_id, 'fleet.manage')) WITH CHECK (core.has_permission(organization_id, 'fleet.manage'));
CREATE POLICY assignments_select ON fleet.assignments FOR SELECT USING (core.has_permission(organization_id, 'fleet.read.all') OR (project_id IS NOT NULL AND core.has_project_permission(project_id, 'fleet.read')));
CREATE POLICY gateways_all ON fleet.gateways FOR ALL USING (core.has_permission(organization_id, 'fleet.manage')) WITH CHECK (core.has_permission(organization_id, 'fleet.manage'));
CREATE POLICY devices_all ON fleet.devices FOR ALL USING (core.has_permission(organization_id, 'fleet.manage')) WITH CHECK (core.has_permission(organization_id, 'fleet.manage'));
CREATE POLICY rejections_select ON fleet.gps_rejections FOR SELECT USING (core.has_permission(organization_id, 'fleet.manage'));
CREATE POLICY trips_select ON fleet.trips FOR SELECT USING (fleet.can_read_trip(organization_id, project_id, driver_employee_id));
CREATE POLICY corrections_select ON fleet.trip_corrections FOR SELECT USING (EXISTS (SELECT 1 FROM fleet.trips t WHERE t.id = trip_id));
CREATE POLICY daily_select ON fleet.daily_stats FOR SELECT USING (core.has_permission(organization_id, 'fleet.read.all'));
CREATE POLICY work_select ON fleet.work_logs FOR SELECT USING (core.has_permission(organization_id, 'fleet.read.all') OR core.has_project_permission(project_id, 'fleet.read') OR created_by = auth.uid());
CREATE POLICY work_insert ON fleet.work_logs FOR INSERT WITH CHECK (core.has_permission(organization_id, 'fleet.manage')
  OR (fleet.can_read(vehicle_id) AND (core.has_project_permission(project_id, 'fleet.read') OR (fleet.is_own(vehicle_id) AND core.has_project_permission(project_id, 'project.read')))));
CREATE POLICY work_update ON fleet.work_logs FOR UPDATE USING (core.has_permission(organization_id, 'fleet.manage') OR created_by = auth.uid()) WITH CHECK (core.has_permission(organization_id, 'fleet.manage') OR created_by = auth.uid());
CREATE POLICY fuel_select ON fleet.fuel_records FOR SELECT USING (core.has_permission(organization_id, 'fleet.read.all')
  OR (project_id IS NOT NULL AND core.has_project_permission(project_id, 'fleet.costs.read')) OR (core.has_permission(organization_id, 'fleet.own') AND (created_by = auth.uid() OR workforce.is_own_employee(driver_employee_id))));
CREATE POLICY readings_select ON fleet.fuel_readings FOR SELECT USING (core.has_permission(organization_id, 'fleet.location.read.all'));
CREATE POLICY events_select ON fleet.fuel_events FOR SELECT USING (core.has_permission(organization_id, 'fleet.read.all'));
CREATE POLICY faults_select ON fleet.faults FOR SELECT USING (fleet.can_read(vehicle_id));
CREATE POLICY faults_update ON fleet.faults FOR UPDATE USING (core.has_permission(organization_id, 'fleet.manage')) WITH CHECK (core.has_permission(organization_id, 'fleet.manage'));
CREATE POLICY maintenance_select ON fleet.maintenance FOR SELECT USING (fleet.can_read(vehicle_id));
CREATE POLICY maintenance_insert ON fleet.maintenance FOR INSERT WITH CHECK (core.has_permission(organization_id, 'fleet.manage'));
CREATE POLICY maintenance_update ON fleet.maintenance FOR UPDATE USING (core.has_permission(organization_id, 'fleet.manage')) WITH CHECK (core.has_permission(organization_id, 'fleet.manage'));
CREATE POLICY allocations_select ON fleet.cost_allocations FOR SELECT USING (core.has_permission(organization_id, 'fleet.costs.read.all') OR core.has_project_permission(project_id, 'fleet.costs.read'));
CREATE POLICY costs_select ON fleet.costs FOR SELECT USING (core.has_permission(organization_id, 'fleet.costs.read.all')
  OR EXISTS (SELECT 1 FROM fleet.cost_allocations a WHERE a.cost_id = costs.id AND a.record_status = 'active' AND core.has_project_permission(a.project_id, 'fleet.costs.read')));
CREATE POLICY alerts_select ON fleet.alerts FOR SELECT USING (core.has_permission(organization_id, 'fleet.read.all'));
CREATE POLICY files_select ON fleet.files FOR SELECT USING (created_by = auth.uid() OR core.has_permission(organization_id, 'fleet.read.all') OR (kind IN ('photo', 'fault') AND fleet.can_read(vehicle_id)));
CREATE POLICY acks_select ON fleet.notice_acks FOR SELECT USING (user_id = auth.uid() OR core.has_permission(organization_id, 'fleet.manage'));

REVOKE ALL ON ALL TABLES IN SCHEMA fleet FROM PUBLIC, anon, authenticated;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA fleet FROM PUBLIC, anon, authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA fleet FROM PUBLIC, anon, authenticated;
GRANT USAGE ON SCHEMA fleet TO authenticated, anon, service_role;
GRANT SELECT ON fleet.settings, fleet.assignments, fleet.gps_rejections, fleet.trips, fleet.trip_corrections, fleet.daily_stats, fleet.work_logs, fleet.fuel_records, fleet.fuel_readings,
  fleet.fuel_events, fleet.faults, fleet.maintenance, fleet.costs, fleet.cost_allocations, fleet.alerts, fleet.files, fleet.notice_acks TO authenticated;
-- Obstarávacia cena iba cez fleet.purchase_price(); hash tokenu nie je čitateľný vôbec.
GRANT SELECT (id, organization_id, code, name, category, manufacturer, model, year, plate, serial_number, vin, fuel_type, tank_liters, avg_consumption_km, avg_consumption_hour, odometer_km,
  engine_hours, ownership, responsible_employee_id, driver_employee_id, project_id, location_text, tech_state, purchase_date, currency, note, tracking_enabled, track_outside_hours, is_active,
  version, created_at, updated_at) ON fleet.vehicles TO authenticated;
GRANT SELECT (id, organization_id, name, kind, token_hint, is_active, last_seen_at, version, created_at) ON fleet.gateways TO authenticated;
GRANT UPDATE (name, is_active) ON fleet.gateways TO authenticated;
GRANT SELECT (id, organization_id, external_id, name, vehicle_id, fuel_source, token_hint, is_active, last_seen_at, last_recorded_at, accepted_count, duplicate_count, rejected_count,
  suppressed_count, version, created_at) ON fleet.devices TO authenticated;
GRANT INSERT (id, organization_id, external_id, name, vehicle_id, fuel_source) ON fleet.devices TO authenticated;
GRANT UPDATE (external_id, name, vehicle_id, fuel_source, is_active) ON fleet.devices TO authenticated;
GRANT UPDATE (tracking_enabled, purpose, legal_basis, workers_informed_on, work_days, work_from, work_to, retention_days, trip_location_days, offline_minutes, trip_gap_minutes, min_trip_km,
  km_tolerance_pct, consumption_tolerance_pct, fuel_drop_liters, warn_days, warn_km, warn_hours) ON fleet.settings TO authenticated;
GRANT INSERT (id, organization_id, code, name, category, manufacturer, model, year, plate, serial_number, vin, fuel_type, tank_liters, avg_consumption_km, avg_consumption_hour, odometer_km, engine_hours,
  ownership, responsible_employee_id, location_text, tech_state, purchase_price, purchase_date, note, tracking_enabled, track_outside_hours) ON fleet.vehicles TO authenticated;
GRANT UPDATE (code, name, category, manufacturer, model, year, plate, serial_number, vin, fuel_type, tank_liters, avg_consumption_km, avg_consumption_hour, odometer_km, engine_hours, ownership,
  responsible_employee_id, location_text, tech_state, purchase_price, purchase_date, note, tracking_enabled, track_outside_hours, is_active) ON fleet.vehicles TO authenticated;
GRANT INSERT (id, organization_id, vehicle_id, project_id, work_date, hours, idle_hours, operator_employee_id, description) ON fleet.work_logs TO authenticated;
GRANT UPDATE (hours, idle_hours, description, record_status) ON fleet.work_logs TO authenticated;
GRANT UPDATE (status, resolution, resolved_at) ON fleet.faults TO authenticated;
GRANT INSERT (id, organization_id, vehicle_id, kind, title, due_date, due_km, due_hours, interval_months, interval_km, interval_hours, fault_id, note) ON fleet.maintenance TO authenticated;
GRANT UPDATE (title, status, due_date, due_km, due_hours, interval_months, interval_km, interval_hours, note) ON fleet.maintenance TO authenticated;

CREATE OR REPLACE FUNCTION fleet.purchase_price(p_vehicle uuid) RETURNS numeric LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT v.purchase_price FROM fleet.vehicles v WHERE v.id = p_vehicle AND fleet.can_cost(p_vehicle)
$$;
-- Dokončený servis smie zapísať iba complete_maintenance (vytvára náklad).
CREATE OR REPLACE FUNCTION fleet.guard_maintenance() RETURNS trigger LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
  IF current_user = 'authenticated' AND (OLD.status <> 'planned' OR NEW.status = 'done') THEN
    RAISE EXCEPTION 'Uzavretý servis nie je možné meniť; vykonanie zapíšte cez Dokončiť servis.' USING ERRCODE = 'P0409'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_maintenance BEFORE UPDATE ON fleet.maintenance FOR EACH ROW EXECUTE FUNCTION fleet.guard_maintenance();

GRANT EXECUTE ON FUNCTION fleet.flow_on() , fleet.ingesting(), fleet.due_state(text, date, numeric, numeric, numeric, numeric, integer, integer, integer), fleet.is_own(uuid), fleet.can_read(uuid), fleet.can_locate(uuid), fleet.can_cost(uuid), fleet.can_read_trip(uuid, uuid, uuid), fleet.get_settings(uuid),
  fleet.resolve_alert(uuid, text), fleet.assign(uuid, uuid, uuid, text), fleet.ack_notice(uuid), fleet.create_gateway(uuid, text, text), fleet.rotate_device_token(uuid),
  fleet.import_positions(uuid, jsonb), fleet.live(uuid), fleet.history(uuid, timestamptz, timestamptz, uuid), fleet.create_trip(uuid, jsonb), fleet.edit_trip(uuid, integer, jsonb, text),
  fleet.add_cost(uuid, jsonb), fleet.allocate_cost(uuid, integer, jsonb), fleet.cancel_cost(uuid, text), fleet.add_fuel(uuid, jsonb), fleet.fuel_consumption(uuid),
  fleet.complete_maintenance(uuid, integer, jsonb), fleet.report_fault(uuid, text, text, text), fleet.begin_upload(uuid, text, uuid, text, text, text, bigint),
  fleet.finish_upload(uuid, boolean), fleet.archive_file(uuid), fleet.export_my_data(), fleet.purchase_price(uuid), fleet.distance_km(float8, float8, float8, float8) TO authenticated;
GRANT EXECUTE ON FUNCTION fleet.flow_on(), fleet.ingesting() TO service_role;
GRANT EXECUTE ON FUNCTION fleet.ingest(text, jsonb) TO anon, service_role;
GRANT EXECUTE ON FUNCTION fleet.run_daily() TO service_role;

INSERT INTO core.schema_version (version) VALUES ('20261219003300') ON CONFLICT DO NOTHING;
