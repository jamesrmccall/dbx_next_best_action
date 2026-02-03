-- Gold tables for simplified UC functions

CREATE OR REPLACE TABLE hcp_rx_agg_3m AS
WITH rx_base AS (
  SELECT
    r.*,
    max(r.month) OVER (PARTITION BY r.hcp_id) AS max_month
  FROM hcp_monthly_rx r
),
rx_window AS (
  SELECT *
  FROM rx_base
  WHERE month BETWEEN add_months(max_month, -2) AND max_month
),
rx_trend AS (
  SELECT
    hcp_id,
    max_month,
    sum(trx_count) AS trx_last_3m,
    sum(nrx_count) AS nrx_last_3m,
    avg(market_share_pct) AS avg_share_last_3m,
    sum(CASE WHEN month = add_months(max_month, -2) THEN trx_count ELSE 0 END) AS trx_m3,
    sum(CASE WHEN month = max_month THEN trx_count ELSE 0 END) AS trx_m1
  FROM rx_window
  GROUP BY hcp_id, max_month
)
SELECT
  hcp_id,
  trx_last_3m,
  nrx_last_3m,
  avg_share_last_3m,
  trx_m3,
  trx_m1,
  CASE WHEN trx_m3 = 0 THEN 0.0 ELSE (trx_m1 - trx_m3) / trx_m3 END AS trx_growth_pct
FROM rx_trend;

CREATE OR REPLACE TABLE hcp_interaction_agg_3m AS
WITH base AS (
  SELECT
    i.*,
    max(i.month) OVER (PARTITION BY i.hcp_id) AS max_month
  FROM hcp_monthly_interactions i
),
windowed AS (
  SELECT *
  FROM base
  WHERE month BETWEEN add_months(max_month, -2) AND max_month
)
SELECT
  hcp_id,
  sum(emails_sent) AS emails_last_3m,
  sum(calls_made) AS calls_last_3m,
  sum(visits) AS visits_last_3m,
  sum(info_requests) AS info_requests_last_3m,
  max_by(last_interaction_sentiment, month) AS last_sentiment
FROM windowed
GROUP BY hcp_id;

CREATE OR REPLACE TABLE hcp_intent_agg_3m AS
WITH base AS (
  SELECT
    s.*,
    max(s.month) OVER (PARTITION BY s.hcp_id) AS max_month
  FROM hcp_intent_signals s
),
windowed AS (
  SELECT *
  FROM base
  WHERE month BETWEEN add_months(max_month, -2) AND max_month
)
SELECT
  hcp_id,
  sum(site_visits) AS site_visits_last_3m,
  sum(content_downloads) AS content_downloads_last_3m,
  sum(webinar_signups) AS webinar_signups_last_3m,
  sum(form_fills) AS form_fills_last_3m
FROM windowed
GROUP BY hcp_id;

CREATE OR REPLACE TABLE hcp_signals_gold AS
SELECT
  p.hcp_id,
  coalesce(rx.trx_last_3m, 0) AS trx_last_3m,
  coalesce(rx.nrx_last_3m, 0) AS nrx_last_3m,
  coalesce(rx.avg_share_last_3m, 0.0) AS avg_share_last_3m,
  coalesce(rx.trx_m3, 0) AS trx_m3,
  coalesce(rx.trx_m1, 0) AS trx_m1,
  coalesce(rx.trx_growth_pct, 0.0) AS trx_growth_pct,
  coalesce(i.emails_last_3m, 0) AS emails_last_3m,
  coalesce(i.calls_last_3m, 0) AS calls_last_3m,
  coalesce(i.visits_last_3m, 0) AS visits_last_3m,
  coalesce(i.info_requests_last_3m, 0) AS info_requests_last_3m,
  coalesce(i.last_sentiment, 'neutral') AS last_sentiment,
  coalesce(s.site_visits_last_3m, 0) AS site_visits_last_3m,
  coalesce(s.content_downloads_last_3m, 0) AS content_downloads_last_3m,
  coalesce(s.webinar_signups_last_3m, 0) AS webinar_signups_last_3m,
  coalesce(s.form_fills_last_3m, 0) AS form_fills_last_3m
FROM hcp_profile p
LEFT JOIN hcp_rx_agg_3m rx ON p.hcp_id = rx.hcp_id
LEFT JOIN hcp_interaction_agg_3m i ON p.hcp_id = i.hcp_id
LEFT JOIN hcp_intent_agg_3m s ON p.hcp_id = s.hcp_id;

CREATE OR REPLACE TABLE hcp_segment_gold AS
SELECT
  hcp_id,
  CASE
    WHEN trx_last_3m < 5 THEN 'New'
    WHEN trx_m3 = 0 AND trx_m1 > 0 THEN 'Growth'
    WHEN trx_m3 = 0 THEN 'Stable'
    WHEN (trx_m1 - trx_m3) / trx_m3 >= 0.2 THEN 'Growth'
    WHEN (trx_m1 - trx_m3) / trx_m3 <= -0.2 THEN 'At-Risk'
    ELSE 'Stable'
  END AS segment
FROM hcp_signals_gold;

CREATE OR REPLACE TABLE hcp_nba_gold AS
SELECT
  hcp_id,
  CASE
    WHEN trx_last_3m = 0 THEN 'Email'
    WHEN form_fills_last_3m > 0 THEN 'Call'
    WHEN webinar_signups_last_3m > 1 THEN 'Visit'
    WHEN emails_last_3m < 2 THEN 'Email'
    WHEN calls_last_3m < 1 THEN 'Call'
    ELSE 'Deprioritize'
  END AS action,
  CASE
    WHEN form_fills_last_3m > 0 THEN 0.85
    WHEN webinar_signups_last_3m > 1 THEN 0.75
    WHEN emails_last_3m < 2 THEN 0.65
    ELSE 0.55
  END AS confidence,
  CASE
    WHEN form_fills_last_3m > 0 THEN 'Recent intent signal indicates immediate interest.'
    WHEN webinar_signups_last_3m > 1 THEN 'High engagement suggests a live visit.'
    WHEN emails_last_3m < 2 THEN 'Low recent email activity; an email nudge is appropriate.'
    WHEN calls_last_3m < 1 THEN 'No recent calls; a call can re-engage.'
    ELSE 'Current engagement levels are stable; deprioritize this cycle.'
  END AS rationale
FROM hcp_signals_gold;

CREATE OR REPLACE TABLE hcp_email_personalization_gold AS
WITH rx_base AS (
  SELECT
    r.*,
    max(r.month) OVER (PARTITION BY r.hcp_id) AS max_month
  FROM hcp_monthly_rx r
),
rx_window AS (
  SELECT *
  FROM rx_base
  WHERE month BETWEEN add_months(max_month, -2) AND max_month
),
brand_rank AS (
  SELECT
    hcp_id,
    brand,
    sum(trx_count) AS trx,
    row_number() OVER (PARTITION BY hcp_id ORDER BY sum(trx_count) DESC) AS rn
  FROM rx_window
  GROUP BY hcp_id, brand
),
top_brand AS (
  SELECT hcp_id, brand
  FROM brand_rank
  WHERE rn = 1
),
event_rank AS (
  SELECT
    hcp_id,
    event_name,
    event_type,
    event_date,
    row_number() OVER (PARTITION BY hcp_id ORDER BY event_date DESC) AS rn
  FROM hcp_events
),
last_event AS (
  SELECT hcp_id, event_name, event_type, event_date
  FROM event_rank
  WHERE rn = 1
)
SELECT
  p.hcp_id,
  p.first_name,
  p.last_name,
  p.specialty,
  p.institution,
  concat(p.city, ', ', p.state) AS location,
  top_brand.brand AS top_brand,
  last_event.event_name AS last_event,
  last_event.event_type AS last_event_type,
  cast(last_event.event_date as string) AS last_event_date
FROM hcp_profile p
LEFT JOIN top_brand ON p.hcp_id = top_brand.hcp_id
LEFT JOIN last_event ON p.hcp_id = last_event.hcp_id;
