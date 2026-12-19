-- =====================================================================
-- Etapa 4: firemný dashboard – súhrnná ekonomika projektov a mesačné náklady.
-- Rovnaké definície ako controlling.project_indicators (overené testom zhody).
-- Zahrnuté sú iba projekty, ktorých ekonomiku smie používateľ vidieť
-- (controlling.read.all alebo .assigned + pridelenie). Súčet marží za firmu
-- sa vracia iba s oprávnením controlling.margin.read.
-- =====================================================================

CREATE OR REPLACE FUNCTION controlling.company_overview(
  p_org uuid, p_statuses projects.project_status[] DEFAULT NULL, p_month_to date DEFAULT NULL)
RETURNS jsonb LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
  v_rows jsonb;
  v_totals jsonb;
  v_monthly jsonb;
  v_margin_ok boolean;
  v_to date := date_trunc('month', coalesce(p_month_to, current_date))::date;
  v_from date := (date_trunc('month', coalesce(p_month_to, current_date)) - interval '11 months')::date;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Neprihlásený používateľ.' USING ERRCODE = 'P0401';
  END IF;
  IF NOT core.is_member(p_org) THEN
    RAISE EXCEPTION 'Nie ste členom organizácie.' USING ERRCODE = 'P0403';
  END IF;
  v_margin_ok := core.has_permission(p_org, 'controlling.margin.read');

  CREATE TEMP TABLE IF NOT EXISTS pg_temp.overview_rows (
    project_id uuid, project_number text, name text, status projects.project_status, currency char(3),
    contract_value numeric(18,2), has_budget boolean, planned_cost numeric(18,2), actual_cost numeric(18,2),
    forecast_cost numeric(18,2), unbudgeted_cost numeric(18,2)
  ) ON COMMIT DROP;
  TRUNCATE pg_temp.overview_rows;

  INSERT INTO pg_temp.overview_rows
  WITH proj AS (
    SELECT p.id, p.project_number, p.name, p.status, p.currency, p.contract_value
    FROM projects.projects p
    WHERE p.organization_id = p_org AND p.record_status = 'active'
      AND (p_statuses IS NULL OR p.status = ANY (p_statuses))
      AND core.has_project_permission(p.id, 'controlling.read')
  ), appr AS (
    SELECT b.project_id, b.id AS budget_id FROM budgets.budgets b JOIN proj ON proj.id = b.project_id
    WHERE b.status = 'approved'
  ), plan AS (
    SELECT i.project_id, i.code, sum(i.total_cost) AS planned
    FROM budgets.budget_items i JOIN appr ON appr.budget_id = i.budget_id GROUP BY i.project_id, i.code
  ), act AS (
    SELECT c.project_id, c.budget_code AS code, sum(c.amount) AS actual
    FROM controlling.cost_entries c JOIN proj ON proj.id = c.project_id
    WHERE c.record_status = 'active' GROUP BY c.project_id, c.budget_code
  ), joined AS (
    -- Náklady bez kódu (code IS NULL) sa s plánom nespárujú a idú do prognózy celou sumou.
    SELECT coalesce(plan.project_id, act.project_id) AS project_id, coalesce(plan.planned, 0) AS planned,
           coalesce(act.actual, 0) AS actual, plan.code IS NOT NULL AS in_budget
    FROM plan FULL JOIN act ON act.project_id = plan.project_id AND act.code = plan.code
  ), per AS (
    SELECT project_id, sum(planned) AS planned, sum(actual) AS actual,
           sum(CASE WHEN in_budget THEN greatest(planned, actual) ELSE actual END) AS eac,
           sum(CASE WHEN in_budget THEN 0 ELSE actual END) AS unbudgeted
    FROM joined GROUP BY project_id
  )
  SELECT proj.id, proj.project_number, proj.name, proj.status, proj.currency, proj.contract_value,
         appr.budget_id IS NOT NULL,
         CASE WHEN appr.budget_id IS NOT NULL THEN coalesce(per.planned, 0) END,
         coalesce(per.actual, 0), coalesce(per.eac, 0), coalesce(per.unbudgeted, 0)
  FROM proj LEFT JOIN appr ON appr.project_id = proj.id LEFT JOIN per ON per.project_id = proj.id;

  SELECT coalesce(jsonb_agg(jsonb_build_object(
    'project_id', r.project_id, 'project_number', r.project_number, 'name', r.name, 'status', r.status,
    'currency', r.currency, 'contract_value', r.contract_value, 'has_budget', r.has_budget,
    'planned_cost', r.planned_cost, 'actual_cost', r.actual_cost, 'forecast_cost', r.forecast_cost,
    'unbudgeted_cost', r.unbudgeted_cost,
    'budget_consumption_pct', CASE WHEN r.planned_cost > 0 THEN round(r.actual_cost / r.planned_cost * 100, 2) END,
    'forecast_margin', CASE WHEN r.contract_value IS NOT NULL THEN r.contract_value - r.forecast_cost END,
    'forecast_margin_pct', CASE WHEN r.contract_value > 0
                                THEN round((r.contract_value - r.forecast_cost) / r.contract_value * 100, 2) END
  ) ORDER BY r.project_number), '[]'::jsonb)
  INTO v_rows FROM pg_temp.overview_rows r;

  -- Súčty iba v jednej mene; projekty v inej mene sa vykážu zvlášť (žiadny skrytý prepočet kurzu).
  SELECT coalesce(jsonb_agg(jsonb_build_object(
    'currency', t.currency, 'project_count', t.n,
    'contract_value', t.contract_value, 'planned_cost', t.planned_cost, 'actual_cost', t.actual_cost,
    'forecast_cost', t.forecast_cost, 'unbudgeted_cost', t.unbudgeted_cost,
    'over_budget_count', t.over_budget, 'negative_forecast_count', t.negative_margin,
    'forecast_margin', CASE WHEN v_margin_ok THEN t.forecast_margin END,
    'forecast_margin_pct', CASE WHEN v_margin_ok AND t.contract_with_margin > 0
                                THEN round(t.forecast_margin / t.contract_with_margin * 100, 2) END
  ) ORDER BY t.currency), '[]'::jsonb)
  INTO v_totals
  FROM (
    SELECT currency, count(*) AS n,
           sum(contract_value) AS contract_value,
           sum(planned_cost) AS planned_cost,
           sum(actual_cost) AS actual_cost,
           sum(forecast_cost) AS forecast_cost,
           sum(unbudgeted_cost) AS unbudgeted_cost,
           count(*) FILTER (WHERE planned_cost IS NOT NULL AND actual_cost > planned_cost) AS over_budget,
           count(*) FILTER (WHERE contract_value IS NOT NULL AND contract_value - forecast_cost < 0) AS negative_margin,
           sum(contract_value - forecast_cost) FILTER (WHERE contract_value IS NOT NULL) AS forecast_margin,
           sum(contract_value) FILTER (WHERE contract_value IS NOT NULL) AS contract_with_margin
    FROM pg_temp.overview_rows GROUP BY currency
  ) t;

  -- Mesačné skutočné náklady za 12 mesiacov (vrátane mesiacov bez nákladov).
  SELECT coalesce(jsonb_agg(jsonb_build_object('month', to_char(m.month, 'YYYY-MM'), 'currency', m.currency,
                                               'amount', m.amount) ORDER BY m.currency, m.month), '[]'::jsonb)
  INTO v_monthly
  FROM (
    SELECT g.month::date AS month, cur.currency, coalesce(sum(c.amount), 0)::numeric(18,2) AS amount
    FROM generate_series(v_from, v_to, interval '1 month') AS g(month)
    CROSS JOIN (SELECT DISTINCT currency FROM pg_temp.overview_rows) cur
    LEFT JOIN pg_temp.overview_rows r ON r.currency = cur.currency
    LEFT JOIN controlling.cost_entries c ON c.project_id = r.project_id AND c.record_status = 'active'
         AND c.entry_date >= g.month AND c.entry_date < g.month + interval '1 month'
    GROUP BY g.month, cur.currency
  ) m;

  RETURN jsonb_build_object('margin_visible', v_margin_ok, 'totals', v_totals, 'projects', v_rows,
                            'monthly_costs', v_monthly, 'month_from', to_char(v_from, 'YYYY-MM'),
                            'month_to', to_char(v_to, 'YYYY-MM'));
END $$;

REVOKE ALL ON FUNCTION controlling.company_overview(uuid, projects.project_status[], date) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION controlling.company_overview(uuid, projects.project_status[], date) TO authenticated;
