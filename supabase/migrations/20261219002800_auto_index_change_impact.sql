-- =====================================================================
-- Etapa 29: automatické čítanie textu dokumentov na pozadí a dopad schválených zmenových listov
-- na ekonomiku (rozpočet, controlling) a termín (harmonogram).
--  * plánovaná úloha (service_role) smie iba dve výslovne povolené funkcie: zoznam čakajúcich verzií a uloženie textu,
--  * firma môže automatické čítanie vypnúť; OCR cez AI (platené) sa na pozadí nikdy nespúšťa,
--  * zmenový list môže mať pri riadku odhad vlastného nákladu (unit_cost); bez neho sa náklad zmeny nedomýšľa,
--    controlling iba upozorní, koľko riadkov schválených zmien nemá odhad nákladu,
--  * do ekonomiky a termínu sa započítajú iba SCHVÁLENÉ zmenové listy.
-- =====================================================================

-- ------------------------------------------------------------ A. čítanie textu na pozadí
ALTER TABLE core.organization_settings ADD COLUMN auto_index_documents boolean NOT NULL DEFAULT true;
GRANT UPDATE (auto_index_documents) ON core.organization_settings TO authenticated;

-- Pokusy o prečítanie (ochrana pred donekonečna opakovaným pádom na jednom súbore).
CREATE TABLE documents.index_attempts (
  version_id uuid PRIMARY KEY REFERENCES documents.document_versions (id) ON DELETE CASCADE,
  attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  last_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE documents.index_attempts ENABLE ROW LEVEL SECURITY;   -- bez politík: priamo ju nevidí nikto

CREATE OR REPLACE FUNCTION documents.pending_text_index(p_limit integer)
RETURNS TABLE (version_id uuid, document_id uuid, organization_id uuid, title text, storage_key text, file_name text,
               mime_type text, size_bytes bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT v.id, d.id, d.organization_id, d.title, v.storage_key, v.file_name, v.mime_type, v.size_bytes
  FROM documents.documents d
  JOIN documents.document_versions v ON v.document_id = d.id AND v.version_no = d.current_version_no AND v.status = 'ready'
  JOIN core.organization_settings s ON s.organization_id = d.organization_id AND s.auto_index_documents
  LEFT JOIN documents.index_attempts a ON a.version_id = v.id
  WHERE d.record_status = 'active'
    AND NOT EXISTS (SELECT 1 FROM documents.text_index t WHERE t.version_id = v.id)
    AND (a.version_id IS NULL OR (a.attempts < 3 AND a.last_at < now() - interval '15 minutes'))
  ORDER BY v.created_at
  LIMIT least(greatest(p_limit, 1), 100)
$$;

CREATE OR REPLACE FUNCTION documents.mark_index_attempt(p_version uuid) RETURNS integer
LANGUAGE sql SECURITY DEFINER SET search_path = '' AS $$
  INSERT INTO documents.index_attempts (version_id, attempts, last_at) VALUES (p_version, 1, now())
  ON CONFLICT (version_id) DO UPDATE SET attempts = documents.index_attempts.attempts + 1, last_at = now()
  RETURNING attempts
$$;

-- Uloženie textu z plánovanej úlohy. Údaje (firma, stavba, dokument) doplnia spúšťače z verzie ako pri používateľovi.
CREATE OR REPLACE FUNCTION documents.store_text_index(
  p_version uuid, p_format text, p_status text, p_message text, p_ocr_engine text, p_ocr_provider text, p_ocr_pages integer,
  p_ocr_confidence numeric, p_drawing jsonb, p_chunks jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF jsonb_typeof(coalesce(p_chunks, '[]'::jsonb)) <> 'array' OR jsonb_array_length(coalesce(p_chunks, '[]'::jsonb)) > 5000 THEN
    RAISE EXCEPTION 'Neplatné časti textu.' USING ERRCODE = 'P0422';
  END IF;
  DELETE FROM documents.text_index WHERE version_id = p_version;
  INSERT INTO documents.text_index (version_id, format, status, parts, chars, message, ocr_engine, ocr_provider, ocr_pages,
                                    ocr_confidence, drawing)
  VALUES (p_version, p_format, p_status, jsonb_array_length(coalesce(p_chunks, '[]'::jsonb)),
          coalesce((SELECT sum(length(c->>'content')) FROM jsonb_array_elements(coalesce(p_chunks, '[]'::jsonb)) c), 0),
          p_message, p_ocr_engine, p_ocr_provider, p_ocr_pages, p_ocr_confidence, p_drawing);
  INSERT INTO documents.text_chunks (version_id, chunk_no, location, page, content, norm)
  SELECT p_version, (c->>'chunk_no')::int, c->>'location', (c->>'page')::int, c->>'content', c->>'norm'
  FROM jsonb_array_elements(coalesce(p_chunks, '[]'::jsonb)) c;
  DELETE FROM documents.index_attempts WHERE version_id = p_version;
END $$;

REVOKE ALL ON FUNCTION documents.pending_text_index(integer), documents.mark_index_attempt(uuid),
  documents.store_text_index(uuid, text, text, text, text, text, integer, numeric, jsonb, jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION documents.pending_text_index(integer), documents.mark_index_attempt(uuid),
  documents.store_text_index(uuid, text, text, text, text, text, integer, numeric, jsonb, jsonb) TO service_role;
GRANT USAGE ON SCHEMA documents TO service_role;

-- ------------------------------------------------------------ B. zmenové listy: odhad nákladu
ALTER TABLE changes.change_order_lines
  ADD COLUMN unit_cost numeric(14,4) CHECK (unit_cost IS NULL OR unit_cost >= 0),
  ADD COLUMN cost_amount numeric(14,2) GENERATED ALWAYS AS (round(quantity * unit_cost, 2)) STORED;
GRANT INSERT (unit_cost), UPDATE (unit_cost) ON changes.change_order_lines TO authenticated;

-- Súhrn zmien stavby: pribudol odhadovaný náklad schválených zmien a počet ich riadkov bez odhadu.
DROP FUNCTION changes.project_summary(uuid);
CREATE FUNCTION changes.project_summary(p_project uuid)
RETURNS TABLE (contract_value numeric, approved_net numeric, pending_net numeric, approved_count integer, pending_count integer,
               draft_count integer, approved_days integer, current_value numeric, original_end date, revised_end date, currency text,
               approved_cost numeric, approved_lines_without_cost integer)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT CASE WHEN core.has_project_permission(p.id, 'controlling.read') THEN p.contract_value END,
         coalesce(sum(c.total_net) FILTER (WHERE c.status = 'approved'), 0),
         coalesce(sum(c.total_net) FILTER (WHERE c.status = 'submitted'), 0),
         (count(*) FILTER (WHERE c.status = 'approved'))::int,
         (count(*) FILTER (WHERE c.status = 'submitted'))::int,
         (count(*) FILTER (WHERE c.status = 'draft'))::int,
         coalesce(sum(c.days_extension) FILTER (WHERE c.status = 'approved'), 0)::int,
         CASE WHEN core.has_project_permission(p.id, 'controlling.read') AND p.contract_value IS NOT NULL
              THEN p.contract_value + coalesce(sum(c.total_net) FILTER (WHERE c.status = 'approved'), 0) END,
         p.end_date,
         p.end_date + coalesce(sum(c.days_extension) FILTER (WHERE c.status = 'approved'), 0)::int,
         p.currency::text,
         CASE WHEN core.has_project_permission(p.id, 'controlling.read') THEN
           (SELECT coalesce(sum(l.cost_amount), 0) FROM changes.change_order_lines l JOIN changes.change_orders x ON x.id = l.change_order_id
            WHERE x.project_id = p.id AND x.status = 'approved') END,
         (SELECT count(*) FROM changes.change_order_lines l JOIN changes.change_orders x ON x.id = l.change_order_id
          WHERE x.project_id = p.id AND x.status = 'approved' AND l.unit_cost IS NULL)::int
  FROM projects.projects p
  LEFT JOIN changes.change_orders c ON c.project_id = p.id
  WHERE p.id = p_project AND core.has_project_permission(p.id, 'change.read')
  GROUP BY p.id
$$;
GRANT EXECUTE ON FUNCTION changes.project_summary(uuid) TO authenticated;

-- Termín stavby po schválených zmenách – pre harmonogram a predikciu (bez ďalších údajov o zmenách).
CREATE OR REPLACE FUNCTION changes.revised_deadline(p_project uuid)
RETURNS TABLE (contract_end date, extension_days integer, revised_end date, approved_count integer)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT p.end_date,
         coalesce(sum(c.days_extension), 0)::int,
         p.end_date + coalesce(sum(c.days_extension), 0)::int,
         count(c.id)::int
  FROM projects.projects p
  LEFT JOIN changes.change_orders c ON c.project_id = p.id AND c.status = 'approved'
  WHERE p.id = p_project
    AND (core.has_project_permission(p.id, 'schedule.read') OR core.has_project_permission(p.id, 'schedule.manage')
         OR core.has_project_permission(p.id, 'change.read') OR core.has_project_permission(p.id, 'controlling.read'))
  GROUP BY p.id
$$;
GRANT EXECUTE ON FUNCTION changes.revised_deadline(uuid) TO authenticated;

-- ------------------------------------------------------------ C. controlling so schválenými zmenami
CREATE OR REPLACE FUNCTION controlling.project_indicators(p_project uuid)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  v_project projects.projects;
  v_budget budgets.budgets;
  v_planned numeric(18,2) := 0;
  v_price numeric(18,2) := 0;
  v_actual numeric(18,2) := 0;
  v_eac numeric(18,2) := 0;
  v_unbudgeted numeric(18,2) := 0;
  v_by_type jsonb;
  v_items jsonb;
  v_margin numeric(18,2);
  v_forecast_margin numeric(18,2);
  v_ch_price numeric(18,2) := 0;
  v_ch_cost numeric(18,2) := 0;
  v_ch_cost_nocode numeric(18,2) := 0;
  v_ch_count integer := 0;
  v_ch_days integer := 0;
  v_ch_missing integer := 0;
  v_ch_pending numeric(18,2) := 0;
  v_rev_contract numeric(18,2);
  v_rev_planned numeric(18,2);
  v_rev_margin numeric(18,2);
BEGIN
  SELECT * INTO v_project FROM projects.projects WHERE id = p_project AND record_status = 'active';
  IF v_project.id IS NULL OR NOT core.has_project_permission(p_project, 'controlling.read') THEN
    RAISE EXCEPTION 'Ekonomiku tohto projektu nemáte oprávnenie zobraziť.' USING ERRCODE = 'P0403';
  END IF;
  SELECT * INTO v_budget FROM budgets.budgets WHERE project_id = p_project AND status = 'approved';

  SELECT coalesce(sum(total_cost), 0), coalesce(sum(total_price), 0) INTO v_planned, v_price
  FROM budgets.budget_items WHERE budget_id = v_budget.id;

  SELECT coalesce(sum(amount), 0) INTO v_actual
  FROM controlling.cost_entries WHERE project_id = p_project AND record_status = 'active';

  -- Schválené zmenové listy.
  SELECT count(*)::int, coalesce(sum(total_net), 0), coalesce(sum(days_extension), 0)::int
  INTO v_ch_count, v_ch_price, v_ch_days
  FROM changes.change_orders WHERE project_id = p_project AND status = 'approved';
  SELECT coalesce(sum(total_net), 0) INTO v_ch_pending FROM changes.change_orders WHERE project_id = p_project AND status = 'submitted';
  SELECT coalesce(sum(l.cost_amount), 0), coalesce(sum(l.cost_amount) FILTER (WHERE l.budget_code IS NULL), 0),
         (count(*) FILTER (WHERE l.unit_cost IS NULL))::int
  INTO v_ch_cost, v_ch_cost_nocode, v_ch_missing
  FROM changes.change_order_lines l JOIN changes.change_orders c ON c.id = l.change_order_id
  WHERE c.project_id = p_project AND c.status = 'approved';

  -- Porovnanie po kódoch položiek (plán = rozpočet + odhadovaný náklad schválených zmien s rovnakým kódom).
  WITH plan AS (
    SELECT code, min(name) AS name, sum(total_cost) AS planned
    FROM budgets.budget_items WHERE budget_id = v_budget.id GROUP BY code
  ), chg AS (
    SELECT l.budget_code AS code, min(l.description) AS name, sum(coalesce(l.cost_amount, 0)) AS change_cost,
           sum(l.net_amount) AS change_price
    FROM changes.change_order_lines l JOIN changes.change_orders c ON c.id = l.change_order_id
    WHERE c.project_id = p_project AND c.status = 'approved' AND l.budget_code IS NOT NULL
    GROUP BY l.budget_code
  ), act AS (
    SELECT budget_code AS code, sum(amount) AS actual
    FROM controlling.cost_entries
    WHERE project_id = p_project AND record_status = 'active' AND budget_code IS NOT NULL
    GROUP BY budget_code
  ), joined AS (
    SELECT coalesce(plan.code, chg.code, act.code) AS code, coalesce(plan.name, chg.name) AS name,
           coalesce(plan.planned, 0)::numeric(18,2) AS planned,
           coalesce(chg.change_cost, 0)::numeric(18,2) AS change_cost,
           coalesce(chg.change_price, 0)::numeric(18,2) AS change_price,
           coalesce(act.actual, 0)::numeric(18,2) AS actual,
           plan.code IS NOT NULL AS in_budget, chg.code IS NOT NULL AS in_change
    FROM plan FULL JOIN chg ON chg.code = plan.code FULL JOIN act ON act.code = coalesce(plan.code, chg.code)
  )
  SELECT
    coalesce(sum(CASE WHEN in_budget OR in_change THEN greatest(planned + change_cost, actual) ELSE actual END), 0),
    coalesce(sum(CASE WHEN in_budget OR in_change THEN 0 ELSE actual END), 0),
    coalesce(jsonb_agg(jsonb_build_object(
      'code', code, 'name', name, 'in_budget', in_budget, 'planned_cost', planned, 'actual_cost', actual,
      'variance', actual - planned,
      'consumption_pct', CASE WHEN planned > 0 THEN round(actual / planned * 100, 2) END,
      'change_cost', change_cost, 'change_price', change_price, 'revised_planned_cost', planned + change_cost,
      'revised_variance', actual - (planned + change_cost)
    ) ORDER BY code), '[]'::jsonb)
  INTO v_eac, v_unbudgeted, v_items
  FROM joined;

  -- Náklady bez kódu idú do prognózy celou sumou; rovnako odhadovaný náklad schválených zmien bez kódu.
  v_eac := v_eac + coalesce((SELECT sum(amount) FROM controlling.cost_entries
                             WHERE project_id = p_project AND record_status = 'active' AND budget_code IS NULL), 0)
                 + v_ch_cost_nocode;
  v_unbudgeted := v_unbudgeted + coalesce((SELECT sum(amount) FROM controlling.cost_entries
                             WHERE project_id = p_project AND record_status = 'active' AND budget_code IS NULL), 0);

  SELECT coalesce(jsonb_object_agg(t::text, jsonb_build_object(
           'planned_cost', coalesce(pl.planned, 0)::numeric(18,2),
           'actual_cost', coalesce(ac.actual, 0)::numeric(18,2))), '{}'::jsonb)
  INTO v_by_type
  FROM unnest(enum_range(NULL::budgets.cost_type)) AS t
  LEFT JOIN (SELECT cost_type, sum(total_cost) AS planned FROM budgets.budget_items
             WHERE budget_id = v_budget.id GROUP BY cost_type) pl ON pl.cost_type = t
  LEFT JOIN (SELECT cost_type, sum(amount) AS actual FROM controlling.cost_entries
             WHERE project_id = p_project AND record_status = 'active' GROUP BY cost_type) ac ON ac.cost_type = t;

  v_margin := CASE WHEN v_project.contract_value IS NOT NULL AND v_budget.id IS NOT NULL
                   THEN v_project.contract_value - v_planned END;
  v_rev_contract := CASE WHEN v_project.contract_value IS NOT NULL THEN v_project.contract_value + v_ch_price END;
  v_rev_planned := CASE WHEN v_budget.id IS NOT NULL OR v_ch_count > 0 THEN v_planned + v_ch_cost END;
  v_rev_margin := CASE WHEN v_rev_contract IS NOT NULL AND v_rev_planned IS NOT NULL THEN v_rev_contract - v_rev_planned END;
  -- Prognóza marže: ak sú schválené zmeny, počíta sa s upravenou zmluvnou cenou (inak by viacpráce vyzerali ako strata).
  v_forecast_margin := CASE WHEN v_rev_contract IS NOT NULL THEN v_rev_contract - v_eac END;

  RETURN jsonb_build_object(
    'project_id', v_project.id,
    'currency', v_project.currency,
    'contract_value', v_project.contract_value,
    'approved_budget_id', v_budget.id,
    'approved_budget_version', v_budget.version_no,
    'budget_price_total', CASE WHEN v_budget.id IS NOT NULL THEN v_price END,
    'contract_vs_budget_price', CASE WHEN v_budget.id IS NOT NULL AND v_project.contract_value IS NOT NULL
                                     THEN v_project.contract_value - v_price END,
    'planned_cost', CASE WHEN v_budget.id IS NOT NULL THEN v_planned END,
    'planned_margin', v_margin,
    'planned_margin_pct', CASE WHEN v_margin IS NOT NULL AND v_project.contract_value > 0
                               THEN round(v_margin / v_project.contract_value * 100, 2) END,
    'actual_cost', v_actual,
    'cost_variance', CASE WHEN v_budget.id IS NOT NULL THEN v_actual - v_planned END,
    'budget_consumption_pct', CASE WHEN v_planned > 0 THEN round(v_actual / v_planned * 100, 2) END,
    'unbudgeted_cost', v_unbudgeted,
    'forecast_cost', v_eac,
    'forecast_margin', v_forecast_margin,
    'forecast_margin_pct', CASE WHEN v_forecast_margin IS NOT NULL AND v_rev_contract > 0
                                THEN round(v_forecast_margin / v_rev_contract * 100, 2) END,
    'changes', jsonb_build_object(
      'approved_count', v_ch_count, 'approved_price', v_ch_price, 'approved_cost', v_ch_cost,
      'lines_without_cost', v_ch_missing, 'pending_price', v_ch_pending, 'extension_days', v_ch_days),
    'revised_contract_value', v_rev_contract,
    'revised_planned_cost', v_rev_planned,
    'revised_planned_margin', v_rev_margin,
    'revised_planned_margin_pct', CASE WHEN v_rev_margin IS NOT NULL AND v_rev_contract > 0
                                       THEN round(v_rev_margin / v_rev_contract * 100, 2) END,
    'revised_consumption_pct', CASE WHEN v_rev_planned > 0 THEN round(v_actual / v_rev_planned * 100, 2) END,
    'by_cost_type', v_by_type,
    'items', v_items
  );
END $$;
