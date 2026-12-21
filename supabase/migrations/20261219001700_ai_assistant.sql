-- =====================================================================
-- AI vrstva (MVP 4 – prvá časť)
--  * nastavenie AI pre firmu: poskytovateľ a model sa dajú kedykoľvek prepnúť (skúšobný režim, OpenAI, Mistral,
--    Google Gemini, Groq, OpenRouter, lokálna Ollama); API kľúče sú iba v premenných prostredia servera, nikdy v DB
--  * odoslanie údajov externému poskytovateľovi vyžaduje výslovný súhlas správcu (allow_external)
--  * konverzácie s AI asistentom a agentmi – každý vidí iba svoje
--  * audit každého behu (kto, agent, poskytovateľ, model, použité nástroje, výsledok) – nemenný
-- AI nemá priamy prístup do databázy: údaje jej odovzdávajú kontrolované nástroje API, ktoré bežia
-- s oprávneniami a RLS prihláseného používateľa.
-- =====================================================================
CREATE SCHEMA IF NOT EXISTS ai;
GRANT USAGE ON SCHEMA ai TO authenticated, service_role;

INSERT INTO core.permissions (code, module, description, is_sensitive) VALUES
  ('ai.use',             'ai', 'Používať AI asistenta a agentov (iba nad údajmi, ktoré používateľ smie vidieť)', false),
  ('ai.settings.manage', 'ai', 'Meniť poskytovateľa AI, model, limity a vidieť audit AI behov', true);

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, p.code FROM core.roles r CROSS JOIN core.permissions p
WHERE r.code = 'owner' AND r.organization_id IS NULL
ON CONFLICT DO NOTHING;

INSERT INTO core.role_permissions (role_id, permission_code)
SELECT r.id, 'ai.use' FROM core.roles r
WHERE r.organization_id IS NULL
  AND r.code IN ('project_manager', 'site_manager', 'foreman', 'warehouse', 'accountant', 'hr', 'employee')
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- Nastavenie
-- ---------------------------------------------------------------------
CREATE TABLE ai.settings (
  id uuid NOT NULL UNIQUE DEFAULT extensions.gen_random_uuid(),
  organization_id uuid PRIMARY KEY REFERENCES core.organizations (id) ON DELETE CASCADE,
  provider text NOT NULL DEFAULT 'mock'
    CHECK (provider IN ('mock', 'openai', 'mistral', 'gemini', 'groq', 'openrouter', 'ollama')),
  model text CHECK (model IS NULL OR model ~ '^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,99}$'),
  enabled boolean NOT NULL DEFAULT true,
  allow_external boolean NOT NULL DEFAULT false,
  monthly_limit integer NOT NULL DEFAULT 2000 CHECK (monthly_limit BETWEEN 0 AND 1000000),
  user_hourly_limit integer NOT NULL DEFAULT 30 CHECK (user_hourly_limit BETWEEN 1 AND 10000),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  -- Externý poskytovateľ len so súhlasom; lokálna Ollama a skúšobný režim údaje mimo server neposielajú.
  CONSTRAINT external_needs_consent CHECK (provider IN ('mock', 'ollama') OR allow_external)
);
CREATE TRIGGER stamp_creator BEFORE INSERT ON ai.settings FOR EACH ROW EXECUTE FUNCTION core.stamp_creator();
CREATE TRIGGER touch_row BEFORE UPDATE ON ai.settings FOR EACH ROW EXECUTE FUNCTION core.touch_row();
CREATE TRIGGER audit_row AFTER INSERT OR UPDATE OR DELETE ON ai.settings FOR EACH ROW EXECUTE FUNCTION core.audit_row();
ALTER TABLE ai.settings ENABLE ROW LEVEL SECURITY;
CREATE POLICY settings_select ON ai.settings FOR SELECT USING (core.is_member(organization_id));
CREATE POLICY settings_insert ON ai.settings FOR INSERT WITH CHECK (core.has_permission(organization_id, 'ai.settings.manage'));
CREATE POLICY settings_update ON ai.settings FOR UPDATE
  USING (core.has_permission(organization_id, 'ai.settings.manage'))
  WITH CHECK (core.has_permission(organization_id, 'ai.settings.manage'));
GRANT SELECT, INSERT ON ai.settings TO authenticated;
GRANT UPDATE (provider, model, enabled, allow_external, monthly_limit, user_hourly_limit) ON ai.settings TO authenticated;

-- ---------------------------------------------------------------------
-- Konverzácie a správy
-- ---------------------------------------------------------------------
CREATE TABLE ai.conversations (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  user_id uuid NOT NULL DEFAULT auth.uid() REFERENCES core.users (id),
  project_id uuid,
  agent text NOT NULL CHECK (agent ~ '^[a-z_]{2,40}$'),
  title text NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 200),
  record_status text NOT NULL DEFAULT 'active' CHECK (record_status IN ('active', 'archived')),
  version integer NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES core.users (id),
  updated_by uuid REFERENCES core.users (id),
  FOREIGN KEY (organization_id, project_id) REFERENCES projects.projects (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX conversations_user_idx ON ai.conversations (organization_id, user_id, updated_at DESC);
CREATE TRIGGER stamp_creator BEFORE INSERT ON ai.conversations FOR EACH ROW EXECUTE FUNCTION core.stamp_creator();
CREATE TRIGGER touch_row BEFORE UPDATE ON ai.conversations FOR EACH ROW EXECUTE FUNCTION core.touch_row();
ALTER TABLE ai.conversations ENABLE ROW LEVEL SECURITY;
CREATE POLICY conversations_select ON ai.conversations FOR SELECT USING (user_id = auth.uid() AND core.is_member(organization_id));
CREATE POLICY conversations_insert ON ai.conversations FOR INSERT WITH CHECK (
  user_id = auth.uid() AND core.has_permission(organization_id, 'ai.use')
  AND (project_id IS NULL OR EXISTS (SELECT 1 FROM projects.projects p WHERE p.id = project_id)));
CREATE POLICY conversations_update ON ai.conversations FOR UPDATE
  USING (user_id = auth.uid() AND core.is_member(organization_id)) WITH CHECK (user_id = auth.uid());
GRANT SELECT, INSERT ON ai.conversations TO authenticated;
GRANT UPDATE (title, record_status, updated_at) ON ai.conversations TO authenticated;

CREATE TABLE ai.messages (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  conversation_id uuid NOT NULL REFERENCES ai.conversations (id) ON DELETE CASCADE,
  role text NOT NULL CHECK (role IN ('user', 'assistant')),
  content text NOT NULL CHECK (length(content) BETWEEN 1 AND 20000),
  sources jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(sources) = 'array'),
  provider text,
  model text,
  created_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL DEFAULT auth.uid() REFERENCES core.users (id)
);
CREATE INDEX messages_conversation_idx ON ai.messages (conversation_id, created_at);
ALTER TABLE ai.messages ENABLE ROW LEVEL SECURITY;
CREATE POLICY messages_select ON ai.messages FOR SELECT USING (
  EXISTS (SELECT 1 FROM ai.conversations c WHERE c.id = messages.conversation_id AND c.user_id = auth.uid()));
CREATE POLICY messages_insert ON ai.messages FOR INSERT WITH CHECK (
  created_by = auth.uid() AND EXISTS (SELECT 1 FROM ai.conversations c WHERE c.id = messages.conversation_id AND c.user_id = auth.uid()
            AND c.organization_id = messages.organization_id AND c.record_status = 'active'));
GRANT SELECT, INSERT ON ai.messages TO authenticated;   -- správy sa nedajú meniť ani mazať

-- ---------------------------------------------------------------------
-- Audit behov
-- ---------------------------------------------------------------------
CREATE TABLE ai.runs (
  id uuid PRIMARY KEY DEFAULT extensions.gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES core.organizations (id) ON DELETE CASCADE,
  user_id uuid NOT NULL DEFAULT auth.uid() REFERENCES core.users (id),
  conversation_id uuid REFERENCES ai.conversations (id) ON DELETE SET NULL,
  agent text NOT NULL,
  provider text NOT NULL,
  model text,
  tools text[] NOT NULL DEFAULT '{}',
  status text NOT NULL CHECK (status IN ('ok', 'error', 'limited', 'disabled', 'test')),
  error text CHECK (error IS NULL OR length(error) <= 1000),
  prompt_tokens integer,
  completion_tokens integer,
  duration_ms integer,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX runs_org_idx ON ai.runs (organization_id, created_at DESC);
CREATE INDEX runs_user_idx ON ai.runs (user_id, created_at DESC);
ALTER TABLE ai.runs ENABLE ROW LEVEL SECURITY;
CREATE POLICY runs_select ON ai.runs FOR SELECT USING (
  user_id = auth.uid() OR core.has_permission(organization_id, 'ai.settings.manage'));
CREATE POLICY runs_insert ON ai.runs FOR INSERT WITH CHECK (user_id = auth.uid() AND core.is_member(organization_id));
GRANT SELECT, INSERT ON ai.runs TO authenticated;       -- audit je nemenný

-- Spotreba pre limity: mesačne za firmu (všetky behy, aj tie, ktoré používateľ nevidí) a za hodinu za používateľa.
CREATE OR REPLACE FUNCTION ai.usage(p_org uuid)
RETURNS TABLE (month_runs integer, user_hour_runs integer)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT (SELECT count(*)::int FROM ai.runs r WHERE r.organization_id = p_org AND r.status = 'ok'
            AND r.created_at >= date_trunc('month', now())),
         (SELECT count(*)::int FROM ai.runs r WHERE r.organization_id = p_org AND r.user_id = auth.uid()
            AND r.status IN ('ok', 'error') AND r.created_at >= now() - interval '1 hour')
  WHERE core.is_member(p_org)
$$;
REVOKE ALL ON FUNCTION ai.usage(uuid) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION ai.usage(uuid) TO authenticated;
