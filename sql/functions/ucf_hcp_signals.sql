CREATE OR REPLACE FUNCTION ucf_hcp_signals(p_hcp_id STRING)
RETURNS STRING
RETURN (
  WITH max_month AS (
    SELECT max(month) AS max_month
    FROM hcp_monthly_rx
    WHERE hcp_id = p_hcp_id
  ),
  rx_window AS (
    SELECT r.*
    FROM hcp_monthly_rx r
    JOIN max_month m ON r.month BETWEEN add_months(m.max_month, -2) AND m.max_month
    WHERE r.hcp_id = p_hcp_id
  ),
  rx_summary AS (
    SELECT
      sum(trx_count) AS trx_last_3m,
      sum(nrx_count) AS nrx_last_3m,
      avg(market_share_pct) AS avg_share_last_3m
    FROM rx_window
  ),
  rx_trend AS (
    SELECT
      sum(CASE WHEN month = add_months((SELECT max_month FROM max_month), -2) THEN trx_count ELSE 0 END) AS trx_m3,
      sum(CASE WHEN month = (SELECT max_month FROM max_month) THEN trx_count ELSE 0 END) AS trx_m1
    FROM rx_window
  ),
  interaction_summary AS (
    SELECT
      sum(emails_sent) AS emails_last_3m,
      sum(calls_made) AS calls_last_3m,
      sum(visits) AS visits_last_3m,
      sum(info_requests) AS info_requests_last_3m,
      max(last_interaction_sentiment) AS last_sentiment
    FROM hcp_monthly_interactions
    WHERE hcp_id = p_hcp_id
      AND month BETWEEN add_months((SELECT max_month FROM max_month), -2)
      AND (SELECT max_month FROM max_month)
  ),
  intent_summary AS (
    SELECT
      sum(site_visits) AS site_visits_last_3m,
      sum(content_downloads) AS content_downloads_last_3m,
      sum(webinar_signups) AS webinar_signups_last_3m,
      sum(form_fills) AS form_fills_last_3m
    FROM hcp_intent_signals
    WHERE hcp_id = p_hcp_id
      AND month BETWEEN add_months((SELECT max_month FROM max_month), -2)
      AND (SELECT max_month FROM max_month)
  )
  SELECT to_json(named_struct(
    'hcp_id', p_hcp_id,
    'trx_last_3m', coalesce(rx_summary.trx_last_3m, 0),
    'nrx_last_3m', coalesce(rx_summary.nrx_last_3m, 0),
    'avg_share_last_3m', coalesce(rx_summary.avg_share_last_3m, 0.0),
    'trx_growth_pct', CASE
      WHEN coalesce(rx_trend.trx_m3, 0) = 0 THEN 0.0
      ELSE (rx_trend.trx_m1 - rx_trend.trx_m3) / rx_trend.trx_m3
    END,
    'emails_last_3m', coalesce(interaction_summary.emails_last_3m, 0),
    'calls_last_3m', coalesce(interaction_summary.calls_last_3m, 0),
    'visits_last_3m', coalesce(interaction_summary.visits_last_3m, 0),
    'info_requests_last_3m', coalesce(interaction_summary.info_requests_last_3m, 0),
    'last_sentiment', coalesce(interaction_summary.last_sentiment, 'neutral'),
    'site_visits_last_3m', coalesce(intent_summary.site_visits_last_3m, 0),
    'content_downloads_last_3m', coalesce(intent_summary.content_downloads_last_3m, 0),
    'webinar_signups_last_3m', coalesce(intent_summary.webinar_signups_last_3m, 0),
    'form_fills_last_3m', coalesce(intent_summary.form_fills_last_3m, 0)
  ))
  FROM rx_summary
  CROSS JOIN rx_trend
  CROSS JOIN interaction_summary
  CROSS JOIN intent_summary
);
