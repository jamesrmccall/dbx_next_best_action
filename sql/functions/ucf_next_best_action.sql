CREATE OR REPLACE FUNCTION ucf_next_best_action(p_hcp_id STRING)
RETURNS STRING
RETURN (
  WITH rx_base AS (
    SELECT
      r.*,
      max(r.month) OVER (PARTITION BY r.hcp_id) AS max_month
    FROM hcp_monthly_rx r
    WHERE r.hcp_id = p_hcp_id
  ),
  rx_window AS (
    SELECT *
    FROM rx_base
    WHERE month BETWEEN add_months(max_month, -2) AND max_month
  ),
  rx_summary AS (
    SELECT sum(trx_count) AS trx_last_3m
    FROM rx_window
  ),
  interaction_base AS (
    SELECT
      i.*,
      max(i.month) OVER (PARTITION BY i.hcp_id) AS max_month
    FROM hcp_monthly_interactions i
    WHERE i.hcp_id = p_hcp_id
  ),
  interaction_window AS (
    SELECT *
    FROM interaction_base
    WHERE month BETWEEN add_months(max_month, -2) AND max_month
  ),
  interaction_summary AS (
    SELECT
      sum(emails_sent) AS emails_last_3m,
      sum(calls_made) AS calls_last_3m,
      sum(visits) AS visits_last_3m,
      max(last_interaction_sentiment) AS last_sentiment
    FROM interaction_window
  ),
  intent_base AS (
    SELECT
      s.*,
      max(s.month) OVER (PARTITION BY s.hcp_id) AS max_month
    FROM hcp_intent_signals s
    WHERE s.hcp_id = p_hcp_id
  ),
  intent_window AS (
    SELECT *
    FROM intent_base
    WHERE month BETWEEN add_months(max_month, -2) AND max_month
  ),
  intent_summary AS (
    SELECT
      sum(site_visits) AS site_visits_last_3m,
      sum(content_downloads) AS content_downloads_last_3m,
      sum(webinar_signups) AS webinar_signups_last_3m,
      sum(form_fills) AS form_fills_last_3m
    FROM intent_window
  )
  SELECT to_json(named_struct(
    'hcp_id', p_hcp_id,
    'action', CASE
      WHEN coalesce(rx_summary.trx_last_3m, 0) = 0 THEN 'Email'
      WHEN coalesce(intent_summary.form_fills_last_3m, 0) > 0 THEN 'Call'
      WHEN coalesce(intent_summary.webinar_signups_last_3m, 0) > 1 THEN 'Visit'
      WHEN coalesce(interaction_summary.emails_last_3m, 0) < 2 THEN 'Email'
      WHEN coalesce(interaction_summary.calls_last_3m, 0) < 1 THEN 'Call'
      ELSE 'Deprioritize'
    END,
    'confidence', CASE
      WHEN coalesce(intent_summary.form_fills_last_3m, 0) > 0 THEN 0.85
      WHEN coalesce(intent_summary.webinar_signups_last_3m, 0) > 1 THEN 0.75
      WHEN coalesce(interaction_summary.emails_last_3m, 0) < 2 THEN 0.65
      ELSE 0.55
    END,
    'rationale', CASE
      WHEN coalesce(intent_summary.form_fills_last_3m, 0) > 0 THEN 'Recent intent signal indicates immediate interest.'
      WHEN coalesce(intent_summary.webinar_signups_last_3m, 0) > 1 THEN 'High engagement suggests a live visit.'
      WHEN coalesce(interaction_summary.emails_last_3m, 0) < 2 THEN 'Low recent email activity; an email nudge is appropriate.'
      WHEN coalesce(interaction_summary.calls_last_3m, 0) < 1 THEN 'No recent calls; a call can re-engage.'
      ELSE 'Current engagement levels are stable; deprioritize this cycle.'
    END
  ))
  FROM rx_summary
  CROSS JOIN interaction_summary
  CROSS JOIN intent_summary
);
